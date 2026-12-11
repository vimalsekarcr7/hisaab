"""Synthesise gold utterances with Sarvam TTS (bulbul:v3, two speakers) and derive a noisy
telephone-band variant with ffmpeg. Writes eval/audio/<lang>/<id>__<speaker>[__noisy].wav and
eval/audio/manifest.json (sha256 per file). Audio is git-ignored; the manifest is committed.

Usage: python eval/make_audio.py [--dry]
"""
import base64
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from common import AUDIO_DIR, COUNTER, RateLimiter, sha256_bytes
import scoring
from app.config import settings

SPEAKERS = {"shubh": "male", "priya": "female"}   # bulbul:v3 speakers (listed by an invalid-speaker error)
NOISY_SPEAKER = "shubh"                            # noisy/telephone variant for one speaker (budget)
LIMIT = RateLimiter(per_min=90)


def tts(text: str, lang: str, speaker: str) -> bytes:
    payload = {"text": text, "language_code": lang, "model": settings.tts_model, "speaker": speaker}
    for attempt in range(4):
        LIMIT.wait()
        COUNTER.add("sarvam_tts")
        try:
            r = httpx.post("https://api.sarvam.ai/text-to-speech", timeout=60,
                           headers={"api-subscription-key": settings.sarvam_api_key,
                                    "Content-Type": "application/json"}, json=payload)
        except httpx.HTTPError:
            time.sleep(2 + attempt * 3)
            continue
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(5 + attempt * 5)
            continue
        r.raise_for_status()
        return base64.b64decode(r.json()["audios"][0])
    raise RuntimeError("TTS failed after retries")


def degrade(src, dst):
    """Telephone band (8 kHz, 300-3400 Hz) plus pink noise at roughly 10-15 dB SNR."""
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
                    "-f", "lavfi", "-i", "anoisesrc=color=pink:amplitude=0.03:sample_rate=16000",
                    "-filter_complex",
                    "[0:a]aresample=16000[a];[a][1:a]amix=inputs=2:duration=first:normalize=0,"
                    "highpass=f=300,lowpass=f=3400,aresample=8000,aresample=16000[o]",
                    "-map", "[o]", "-ac", "1", str(dst)], check=True, timeout=60)


def one(row, speaker):
    d = AUDIO_DIR / row["lang"]
    d.mkdir(parents=True, exist_ok=True)
    clean = d / f"{row['id']}__{speaker}.wav"
    if not clean.exists():
        clean.write_bytes(tts(row["text"], row["lang"], speaker))
    out = [("clean", speaker, clean)]
    if speaker == NOISY_SPEAKER:
        noisy = d / f"{row['id']}__{speaker}__noisy.wav"
        if not noisy.exists():
            degrade(clean, noisy)
        out.append(("noisy", speaker, noisy))
    return row, out


if __name__ == "__main__":
    rows = scoring.load_goldset()
    jobs = [(r, s) for r in rows for s in SPEAKERS]
    print(f"{len(rows)} utterances x {len(SPEAKERS)} speakers = {len(jobs)} TTS calls max")
    if "--dry" in sys.argv:
        sys.exit()
    manifest = []
    with ThreadPoolExecutor(4) as ex:
        for row, files in ex.map(lambda j: one(*j), jobs):
            for cond, spk, p in files:
                b = p.read_bytes()
                manifest.append({"id": row["id"], "lang": row["lang"], "speaker": spk, "gender": SPEAKERS[spk],
                                 "condition": cond, "file": str(p.relative_to(AUDIO_DIR)),
                                 "sha256": sha256_bytes(b), "bytes": len(b)})
    manifest.sort(key=lambda m: m["file"])
    (AUDIO_DIR / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    print("clips", len(manifest), "tts calls this run", COUNTER.n.get("sarvam_tts", 0))

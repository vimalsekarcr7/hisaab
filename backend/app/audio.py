"""Audio helpers: convert browser recordings to 16 kHz mono WAV with ffmpeg."""
import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

log = logging.getLogger("hisaab.audio")

MIME_BY_EXT = {".wav": "audio/wav", ".webm": "audio/webm", ".ogg": "audio/ogg",
               ".m4a": "audio/mp4", ".mp4": "audio/mp4", ".mp3": "audio/mpeg"}


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def to_wav16k(data: bytes, filename: str = "audio") -> tuple:
    """Return (bytes, filename, mime). Converts with ffmpeg when available;
    otherwise (or if conversion fails) passes the original through unchanged."""
    ext = Path(filename or "").suffix.lower() or ".webm"
    mime = MIME_BY_EXT.get(ext, "application/octet-stream")
    if not ffmpeg_available():
        return data, filename or f"audio{ext}", mime
    # temp files (not pipes): m4a/mp4 need a seekable input
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / f"in{ext}", Path(tmp) / "out.wav"
        src.write_bytes(data)
        try:
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
                            "-ac", "1", "-ar", "16000", "-f", "wav", str(dst)],
                           check=True, capture_output=True, timeout=60)
            return dst.read_bytes(), "audio.wav", "audio/wav"
        except (subprocess.SubprocessError, OSError) as exc:
            log.warning("ffmpeg conversion failed, passing audio through: %s", exc)
            return data, filename or f"audio{ext}", mime

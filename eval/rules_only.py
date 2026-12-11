"""Offline: score the rule parser on the gold text (no network). Usage: python eval/rules_only.py [-v]"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "backend"))
import scoring  # noqa: E402
from app import extractor  # noqa: E402

def write_results():
    """Offline results file (rule parser on the reference text) + manifest of the audio already synthesised."""
    import hashlib
    from datetime import date
    text = {}
    allsc = []
    for lang in scoring.LANGS:
        sc = [scoring.score(r["expect"], extractor.Draft(**extractor.rule_extract(r["text"], scoring.EVAL_TODAY)).model_dump())
              for r in scoring.load_goldset([lang])]
        text[lang] = scoring.aggregate(sc)
        allsc += sc
    text["ALL"] = scoring.aggregate(allsc)
    audio_dir = ROOT / "audio"
    man = []
    for p in sorted(audio_dir.glob("*/*.wav")):
        b = p.read_bytes()
        stem = p.stem.split("__")
        man.append({"id": stem[0], "lang": p.parent.name, "speaker": stem[1],
                    "condition": "noisy" if len(stem) > 2 else "clean", "file": str(p.relative_to(audio_dir)),
                    "sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b)})
    (audio_dir / "manifest.json").write_text(json.dumps(man, indent=1, ensure_ascii=False), encoding="utf-8")
    res = {"generated": date.today().isoformat(), "status": "partial",
           "status_note": "Speech-to-text and LLM stages were NOT run: the Sarvam account returned 402 (no credits) "
                          "before the first STT call. Only the offline rule-parser-on-reference-text results exist.",
           "setup": {"utterances": len(scoring.load_goldset()), "clips": len(man), "synthetic": True,
                     "eval_today": scoring.EVAL_TODAY.isoformat()},
           "rules_on_reference_text": text}
    (ROOT / "results").mkdir(exist_ok=True)
    out = ROOT / "results" / f"{date.today().isoformat()}.json"
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", out, "manifest clips", len(man))


if "--write" in sys.argv:
    write_results()
elif __name__ == "__main__":
    verbose = "-v" in sys.argv
    out = {}
    for lang in scoring.LANGS:
        rows = scoring.load_goldset([lang])
        sc = []
        for r in rows:
            d = extractor.rule_extract(r["text"], scoring.EVAL_TODAY)
            s = scoring.score(r["expect"], d)
            sc.append(s)
            if verbose and not s["all_core"]:
                print(lang, r["id"], r["text"][:70])
                print("   exp", {k: v for k, v in r["expect"].items() if v is not None})
                print("   got", {k: v for k, v in d.items() if v is not None and k != "notes"})
        out[lang] = scoring.aggregate(sc)
        print(lang, json.dumps(out[lang]))

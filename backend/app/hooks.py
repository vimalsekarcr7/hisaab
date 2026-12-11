"""Extension hooks. Feature modules append callables at import time
(e.g. at the top of their routes/<feature>.py). Core code runs them in order.

Signatures (conn is a db.Conn, worker/saved_entry/data are plain dicts):

  before_entry_save(conn, worker, data)            may mutate `data` or raise HTTPException
  after_entry_save(conn, worker, saved_entry)      runs in the SAME transaction as the insert;
                                                   raising rolls the save back
  after_transcribe(raw_audio, mime, worker_id, result)
                                                   may add keys to `result` (e.g. audio_id).
                                                   Errors are logged, never fail the request.
  complaint_sections(conn, worker, official_lang)  -> HTML fragment appended to the complaint
                                                   page. Errors are logged and skipped.
  summary_extras(conn, worker, summary)            may add keys to the summary dict.
                                                   Errors are logged and skipped.
"""
import logging
from typing import Callable, List

log = logging.getLogger("hisaab.hooks")

before_entry_save: List[Callable] = []
after_entry_save: List[Callable] = []
after_transcribe: List[Callable] = []
complaint_sections: List[Callable] = []
summary_extras: List[Callable] = []


def run_before_entry_save(conn, worker: dict, data: dict) -> None:
    for fn in list(before_entry_save):
        fn(conn, worker, data)


def run_after_entry_save(conn, worker: dict, saved: dict) -> None:
    for fn in list(after_entry_save):
        fn(conn, worker, saved)


def run_after_transcribe(raw_audio: bytes, mime: str, worker_id, result: dict) -> None:
    for fn in list(after_transcribe):
        try:
            fn(raw_audio, mime, worker_id, result)
        except Exception:
            log.exception("after_transcribe hook %r failed", fn)


def run_complaint_sections(conn, worker: dict, official_lang: str) -> str:
    parts = []
    for fn in list(complaint_sections):
        try:
            html = fn(conn, worker, official_lang)
            if html:
                parts.append(html)
        except Exception:
            log.exception("complaint_sections hook %r failed", fn)
    return "".join(parts)


def run_summary_extras(conn, worker: dict, summary: dict) -> None:
    for fn in list(summary_extras):
        try:
            fn(conn, worker, summary)
        except Exception:
            log.exception("summary_extras hook %r failed", fn)

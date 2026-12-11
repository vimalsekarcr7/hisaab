"""Shared helpers for the eval scripts: paths, rate limiter, sha256, tiny on-disk cache, call counter."""
import hashlib
import json
import pathlib
import sys
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "backend"))

AUDIO_DIR = ROOT / "audio"
CACHE_DIR = ROOT / "cache"
RESULTS_DIR = ROOT / "results"


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_text(s: str) -> str:
    return sha256_bytes(s.encode("utf-8"))


class RateLimiter:
    """At most `per_min` calls per rolling minute, shared by all threads."""

    def __init__(self, per_min: int = 100):
        self.gap = 60.0 / per_min
        self.lock = threading.Lock()
        self.next = 0.0

    def wait(self):
        with self.lock:
            now = time.monotonic()
            t = max(now, self.next)
            self.next = t + self.gap
        if t > now:
            time.sleep(t - now)


class Counter:
    def __init__(self):
        self.lock = threading.Lock()
        self.n = {}

    def add(self, key, k=1):
        with self.lock:
            self.n[key] = self.n.get(key, 0) + k


COUNTER = Counter()


def cache_get(kind: str, key: str):
    p = CACHE_DIR / kind / f"{key}.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return None


def cache_put(kind: str, key: str, value):
    d = CACHE_DIR / kind
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{key}.json").write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

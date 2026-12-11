"""One call: list bulbul:v3 speakers via the invalid-speaker error message."""
import httpx
from common import *  # noqa
from app.config import settings

r = httpx.post("https://api.sarvam.ai/text-to-speech", timeout=30,
               headers={"api-subscription-key": settings.sarvam_api_key, "Content-Type": "application/json"},
               json={"text": "नमस्ते", "language_code": "hi-IN", "model": settings.tts_model, "speaker": "zzz_invalid"})
print(r.status_code, r.text[:1500])

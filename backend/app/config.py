"""Environment configuration. Every variable is optional; values are read
lazily so tests (and docker) can change them without re-importing."""
import os
from pathlib import Path


def _get(name: str, default: str = "") -> str:
    val = os.environ.get(name)
    return default if val is None or val.strip() == "" else val.strip()


class Settings:
    @property
    def sarvam_api_key(self) -> str:
        return _get("SARVAM_API_KEY")

    @property
    def sarvam_key_set(self) -> bool:
        key = self.sarvam_api_key
        # ignore the placeholder from .env.example
        return bool(key) and not key.lower().startswith(("your", "changeme", "<"))

    # Models verified against docs.sarvam.ai (Nov 2026); all overridable.
    @property
    def stt_model(self) -> str:
        return _get("SARVAM_STT_MODEL", "saaras:v4")

    @property
    def tts_model(self) -> str:
        return _get("SARVAM_TTS_MODEL", "bulbul:v3")

    @property
    def tts_speaker(self) -> str:
        return _get("SARVAM_TTS_SPEAKER", "shubh")

    @property
    def llm_model(self) -> str:
        return _get("SARVAM_LLM_MODEL", "sarvam-105b")

    @property
    def agent_model(self) -> str:
        """Model for the voice agent's tool routing (falls back to llm_model)."""
        # sarvam-105b-conversations answers in ~0.3 s (105b with reasoning takes 3-10 s)
        return _get("SARVAM_AGENT_MODEL", "sarvam-105b-conversations")

    @property
    def agent_reasoning(self) -> str:
        return _get("SARVAM_AGENT_REASONING", "off")

    @property
    def llm_reasoning(self) -> str:
        # "low" keeps extraction quick; set to "none" to disable thinking
        return _get("SARVAM_LLM_REASONING", "low")

    @property
    def translate_model(self) -> str:
        return _get("SARVAM_TRANSLATE_MODEL", "sarvam-translate:v1")

    @property
    def keypad_threshold(self) -> float:
        """voice-accuracy: amounts at or above this (rupees) must be typed on the keypad before saving."""
        try:
            return float(_get("KEYPAD_THRESHOLD", "2000"))
        except ValueError:
            return 2000.0

    @property
    def database_path(self) -> str:
        explicit = os.environ.get("DATABASE_PATH", "").strip()
        if explicit:
            return explicit
        if Path("/app/data").is_dir():
            return "/app/data/hisaab.db"
        return "./data/hisaab.db"

    @property
    def database_url(self) -> str:
        """Postgres connection URL (postgres:// or postgresql://); empty -> use SQLite."""
        url = _get("DATABASE_URL")
        return url if url.lower().startswith(("postgres://", "postgresql://")) else ""

    @property
    def demo_seed(self) -> bool:
        return _get("DEMO_SEED", "true").lower() in ("1", "true", "yes", "on")

    @property
    def lang_detect(self) -> bool:  # langdetect: server default for channels without a device setting (WhatsApp)
        return _get("LANG_DETECT", "true").lower() in ("1", "true", "yes", "on")

    @property
    def frontend_dir(self) -> Path:
        explicit = os.environ.get("FRONTEND_DIR", "").strip()
        if explicit:
            return Path(explicit)
        if Path("/app/frontend").is_dir():
            return Path("/app/frontend")
        # backend/app/config.py -> repo root is parents[2]
        return Path(__file__).resolve().parents[2] / "frontend"


settings = Settings()

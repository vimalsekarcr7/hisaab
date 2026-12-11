"""hardening: public privacy policy, terms and data-deletion pages."""
import logging
import re
from pathlib import Path

import pytest

from app import legal

PAGES = ["/privacy.html", "/terms.html", "/data-deletion.html"]
KEYS = {
    "/privacy.html": ["Pilot version", "Sarvam AI", "Vercel", "Neon", "Singapore", "WhatsApp", "30 days", "18 or older",
                      "breach", "append-only", "access log", "consent", "Grievance", "गोपनीयता नीति", "हेल्पडेस्क"],
    "/terms.html": ["Terms of use", "18 or older", "Not legal advice", "उपयोग की शर्तें"],
    "/data-deletion.html": ["Delete my data", "STOP", "30 days", "helpdesk", "PIN", "मेरा डेटा मिटाएँ", "Safety"],
}


@pytest.fixture(autouse=True)
def _no_contact(monkeypatch):
    monkeypatch.delenv("PRIVACY_CONTACT_EMAIL", raising=False)
    monkeypatch.delenv("PRIVACY_CONTACT_NAME", raising=False)
    monkeypatch.setattr(legal, "_warned", False)


@pytest.mark.parametrize("path", PAGES)
def test_pages_served_with_key_sections(client, path):
    r = client.get(path)
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    for key in KEYS[path]:
        assert key in r.text, (path, key)
    assert "{{" not in r.text                      # every placeholder was filled
    for code in ("bn", "od", "ta", "te", "kn", "ml"):
        assert f'data-l="{code}"' in r.text        # a summary exists for every other worker language
    assert "/js/legal.js" in r.text and "/css/legal.css" in r.text


@pytest.mark.parametrize("path", PAGES)
def test_no_hardcoded_personal_email_and_fallback(client, path, caplog):
    with caplog.at_level(logging.WARNING, logger="hisaab"):
        r = client.get(path)
    assert not re.search(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}", re.sub(r"<!--.*?-->", "", r.text, flags=re.S))
    assert "mailto:" not in r.text
    assert "Contact the operator through the helpdesk" in r.text
    assert "हेल्पडेस्क के माध्यम से ऑपरेटर से संपर्क करें" in r.text
    assert any("PRIVACY_CONTACT" in m for m in caplog.messages)


def test_source_files_hardcode_no_email():
    front = Path(__file__).resolve().parents[2] / "frontend"
    for name in ("privacy.html", "terms.html", "data-deletion.html", "js/legal.js", "css/legal.css"):
        text = (front / name).read_text(encoding="utf-8")
        assert not re.search(r"[\w.+-]+@[\w-]+\.[\w-]+", text), name


def test_contact_rendered_from_env_and_escaped(client, monkeypatch):
    monkeypatch.setenv("PRIVACY_CONTACT_EMAIL", "privacy@example.org")
    monkeypatch.setenv("PRIVACY_CONTACT_NAME", "Asha <b>Rao</b>")
    r = client.get("/privacy.html")
    assert 'href="mailto:privacy@example.org"' in r.text and "Asha &lt;b&gt;Rao&lt;/b&gt;" in r.text
    assert "Contact the operator through the helpdesk" not in r.text
    monkeypatch.setenv("PRIVACY_CONTACT_EMAIL", 'x"><script>@a.b')   # not a plausible email: ignored
    assert "<script>@a.b" not in client.get("/terms.html").text


def test_service_worker_precaches_pages(client):
    sw = client.get("/sw.js").text
    for p in PAGES + ["/css/legal.css", "/js/legal.js", "/js/features/hardening.js"]:
        assert f"'{p}'" in sw
    import re as _re
    assert int(_re.search(r"const VERSION = 'v(\d+)'", sw).group(1)) >= 5


def test_pages_linked_from_the_app(client):
    front = Path(__file__).resolve().parents[2] / "frontend"
    assert "legalLinks(l)" in (front / "js/screens/setup.js").read_text(encoding="utf-8")
    assert "legalLinks(l, true)" in (front / "js/features/identity.js").read_text(encoding="utf-8")
    assert "/privacy.html" in (front / "js/casework/main.js").read_text(encoding="utf-8")
    wa = (front.parent / "backend/app/whatsapp.py").read_text(encoding="utf-8")
    assert "/privacy.html" in wa                   # the WhatsApp welcome message carries the policy link

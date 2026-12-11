"""Evidence logic: preserved original audio, photos, witness confirmations, custody log,
daily Merkle anchors, complaint annex and the BSA s.63(4) Part A draft.

Routes and hook registration live in routes/evidence.py; everything here is plain functions
over a db.Conn so it is easy to test.
"""
import hashlib
import hmac
import json
import logging
import os
import secrets
from datetime import date, datetime, timedelta, timezone
from html import escape
from typing import Optional

from fastapi import HTTPException

from . import __version__, evidence_text as txt

log = logging.getLogger("hisaab.evidence")

MAX_AUDIO_BYTES = 2 * 1024 * 1024    # Vercel request limit is 4.5 MB; 30 s of opus is ~0.3 MB
MAX_PHOTO_BYTES = 3 * 1024 * 1024
PHOTO_KINDS = ("site_board", "upi_receipt", "wage_slip", "attendance_register", "notice_board",
               "injury", "other", "measurement")  # rules: measurement = piece-rate counting photo
PHOTO_MIMES = ("image/jpeg", "image/png", "image/webp", "image/heic", "image/heif")
KIND_LABELS = {"site_board": "Site board", "upi_receipt": "UPI receipt", "wage_slip": "Wage slip",
               "attendance_register": "Attendance register", "notice_board": "Notice board",
               "injury": "Injury", "other": "Other", "measurement": "Measurement"}  # rules:
CUSTODY_ACTIONS = ("received", "viewed", "exported", "withdrawn")
WITNESS_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # no 0/O/1/I
WITNESS_TTL_DAYS = 14
IST = timezone(timedelta(hours=5, minutes=30))

PUBLIC_COLS = ("id, worker_id, kind, subkind, mime, size, sha256, client_sha256, hash_match, "
               "caption, entry_id, engagement_id, received_at, received_at_ist, withdrawn, "
               "withdrawn_at")


# ------------------------------------------------------------------ basics

def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso_utc(dt: Optional[datetime] = None) -> str:
    return (dt or now_utc()).isoformat()


def iso_ist(dt: Optional[datetime] = None) -> str:
    return (dt or now_utc()).astimezone(IST).isoformat()


def _clean_hash(h) -> Optional[str]:
    h = (h or "").strip().lower()
    return h if len(h) == 64 and all(c in "0123456789abcdef" for c in h) else None


# ------------------------------------------------------------------ custody + storage

def custody(conn, evidence_id: int, action: str, actor: str, note: Optional[str] = None) -> None:
    """Append-only custody log. There is deliberately no update/delete function."""
    if action not in CUSTODY_ACTIONS:
        raise ValueError(f"unknown custody action {action}")
    conn.insert("INSERT INTO evidence_custody (evidence_id, action, actor, at, note) "
                "VALUES (?,?,?,?,?)", (evidence_id, action, actor, iso_utc(), note))


def store_evidence(conn, worker_id: int, kind: str, data: bytes, mime: str, *,
                   subkind: Optional[str] = None, client_sha256: Optional[str] = None,
                   caption: Optional[str] = None, entry_id: Optional[int] = None,
                   engagement_id: Optional[int] = None, actor: str = "system") -> dict:
    """Store the bytes exactly as received. The server hash is computed here, on receipt."""
    server_hash = sha256_hex(data)
    client_hash = _clean_hash(client_sha256)
    match = None if client_hash is None else (1 if client_hash == server_hash else 0)
    now = now_utc()
    ev_id = conn.insert(
        "INSERT INTO evidence (worker_id, kind, subkind, mime, size, sha256, client_sha256, "
        "hash_match, data, caption, entry_id, engagement_id, received_at, received_at_ist) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (worker_id, kind, subkind, mime, len(data), server_hash, client_hash, match, data,
         (caption or "").strip()[:500] or None, entry_id, engagement_id, iso_utc(now),
         iso_ist(now)))
    custody(conn, ev_id, "received", actor, f"{kind} {len(data)} bytes")
    return get_public(conn, ev_id)


def _public(row: Optional[dict]) -> Optional[dict]:
    if row is None:
        return None
    row = dict(row)
    row.pop("data", None)
    row["hash_match"] = None if row.get("hash_match") is None else bool(row["hash_match"])
    row["withdrawn"] = bool(row.get("withdrawn"))
    return row


def get_public(conn, evidence_id: int) -> Optional[dict]:
    return _public(conn.execute(f"SELECT {PUBLIC_COLS} FROM evidence WHERE id=?",
                                (evidence_id,)).fetchone())


def get_with_data(conn, worker_id: int, evidence_id: int) -> dict:
    row = conn.execute("SELECT * FROM evidence WHERE id=? AND worker_id=?",
                       (evidence_id, worker_id)).fetchone()
    if not row:
        raise HTTPException(404, "evidence not found")
    row["data"] = bytes(row["data"])
    return row


def list_evidence(conn, worker_id: int, entry_id: Optional[int] = None,
                  include_withdrawn: bool = False) -> list:
    sql, params = f"SELECT {PUBLIC_COLS} FROM evidence WHERE worker_id=?", [worker_id]
    if entry_id is not None:
        sql += " AND entry_id=?"
        params.append(entry_id)
    if not include_withdrawn:
        sql += " AND withdrawn=0"
    rows = conn.execute(sql + " ORDER BY id DESC", params).fetchall()
    return [_public(r) for r in rows]


def withdraw(conn, worker_id: int, evidence_id: int, actor: str) -> dict:
    """Soft delete only: mark withdrawn, keep the bytes (the identity agent handles escrow)."""
    ev = get_public(conn, evidence_id)
    if not ev or ev["worker_id"] != worker_id:
        raise HTTPException(404, "evidence not found")
    if not ev["withdrawn"]:
        conn.execute("UPDATE evidence SET withdrawn=1, withdrawn_at=? WHERE id=?",
                     (iso_utc(), evidence_id))
        custody(conn, evidence_id, "withdrawn", actor, "withdrawn by worker request")
    return get_public(conn, evidence_id)


def custody_log(conn, worker_id: int, evidence_id: int) -> list:
    if not get_public(conn, evidence_id) or get_public(conn, evidence_id)["worker_id"] != worker_id:
        raise HTTPException(404, "evidence not found")
    return conn.execute("SELECT id, evidence_id, action, actor, at, note FROM evidence_custody "
                        "WHERE evidence_id=? ORDER BY id", (evidence_id,)).fetchall()


def summary(conn, worker_id: int) -> dict:
    """Per-entry counts for ledger badges, plus totals."""
    by_entry: dict = {}
    totals = {"voice": 0, "photo": 0, "witnesses": 0}
    latest_voice = None
    for r in conn.execute("SELECT id, kind, entry_id FROM evidence WHERE worker_id=? AND withdrawn=0 "
                          "ORDER BY id", (worker_id,)).fetchall():
        k = "photo" if r["kind"] == "photo" else ("voice" if r["kind"] == "voice" else None)
        if k is None:
            continue
        totals[k] += 1
        if k == "voice":
            latest_voice = r["id"]
        if r["entry_id"] is not None:
            by_entry.setdefault(r["entry_id"], {"voice": 0, "photo": 0, "witnesses": 0})[k] += 1
    for r in conn.execute("SELECT entry_id FROM witnesses WHERE worker_id=? AND confirmed_at IS NOT NULL",
                          (worker_id,)).fetchall():
        totals["witnesses"] += 1
        by_entry.setdefault(r["entry_id"], {"voice": 0, "photo": 0, "witnesses": 0})["witnesses"] += 1
    return {"by_entry": {str(k): v for k, v in by_entry.items()}, "totals": totals,
            "latest_voice_id": latest_voice}


# ------------------------------------------------------------------ entry linking (hooks)

def _meta_dict(meta) -> dict:
    if isinstance(meta, dict):
        return dict(meta)
    if isinstance(meta, str) and meta.strip():
        try:
            v = json.loads(meta)
            return v if isinstance(v, dict) else {"note": meta}
        except ValueError:
            return {"note": meta}
    return {}


def _int_list(v) -> list:
    out = []
    for x in (v or []):
        try:
            out.append(int(x))
        except (TypeError, ValueError):
            continue
    return out


def before_entry_save(conn, worker: dict, data: dict) -> None:
    """Validate audio_id / evidence_ids belong to this worker and record their hashes in meta."""
    audio_id = data.get("audio_id")
    ev_ids = _int_list(data.get("evidence_ids"))
    if audio_id in (None, "") and not ev_ids:
        return
    meta = _meta_dict(data.get("meta"))
    if audio_id not in (None, ""):
        try:
            aid = int(audio_id)
        except (TypeError, ValueError):
            raise HTTPException(422, "invalid audio_id")
        row = conn.execute("SELECT id, worker_id, kind, sha256, mime, size, withdrawn FROM evidence "
                           "WHERE id=?", (aid,)).fetchone()
        if not row or row["worker_id"] != worker["id"] or row["kind"] != "voice":
            raise HTTPException(422, "invalid audio_id")
        data["audio_id"] = aid
        meta["audio"] = {"id": aid, "sha256": row["sha256"], "mime": row["mime"], "size": row["size"]}
    photos = []
    for eid in dict.fromkeys(ev_ids):
        row = conn.execute("SELECT id, worker_id, kind, subkind, sha256, withdrawn FROM evidence WHERE id=?",
                           (eid,)).fetchone()
        if not row or row["worker_id"] != worker["id"] or row["withdrawn"]:
            raise HTTPException(422, "invalid evidence_ids")
        photos.append({"id": eid, "kind": row["subkind"] or row["kind"], "sha256": row["sha256"]})
    if photos:
        meta["evidence"] = photos
    data["meta"] = meta


def after_entry_save(conn, worker: dict, saved: dict, data_hint: Optional[dict] = None) -> None:
    meta = saved.get("meta") if isinstance(saved.get("meta"), dict) else {}
    ids = []
    if saved.get("audio_id") is not None:
        ids.append(int(saved["audio_id"]))
    ids += [int(p["id"]) for p in meta.get("evidence", []) if "id" in p]
    for eid in dict.fromkeys(ids):
        conn.execute("UPDATE evidence SET entry_id=? WHERE id=? AND worker_id=? AND entry_id IS NULL",
                     (saved["id"], eid, worker["id"]))
        if saved.get("engagement_id") is not None:
            conn.execute("UPDATE evidence SET engagement_id=? WHERE id=? AND worker_id=? "
                         "AND engagement_id IS NULL", (saved["engagement_id"], eid, worker["id"]))


# ------------------------------------------------------------------ witnesses

def mask_phone(phone: Optional[str]) -> Optional[str]:
    digits = "".join(c for c in (phone or "") if c.isdigit())
    if not digits:
        return None
    return "X" * max(0, len(digits) - 2) + digits[-2:]


def normalise_code(code: str) -> str:
    return "".join(c for c in (code or "").upper() if c.isalnum())


def create_witness(conn, worker: dict, entry_id: int, lang: Optional[str] = None) -> dict:
    entry = conn.execute("SELECT id, worker_id FROM entries WHERE id=?", (entry_id,)).fetchone()
    if not entry or entry["worker_id"] != worker["id"]:
        raise HTTPException(404, "entry not found")
    for _ in range(10):
        code = "".join(secrets.choice(WITNESS_ALPHABET) for _ in range(6))
        if not conn.execute("SELECT 1 AS x FROM witnesses WHERE code=?", (code,)).fetchone():
            break
    else:  # pragma: no cover
        raise HTTPException(500, "could not allocate a code")
    now = now_utc()
    conn.insert("INSERT INTO witnesses (entry_id, worker_id, code, lang, created_at) "
                "VALUES (?,?,?,?,?)", (entry_id, worker["id"], code, lang or worker["language"],
                                       iso_utc(now)))
    return {"code": code, "entry_id": entry_id, "share_path": f"/witness.html?code={code}",
            "expires_at": iso_utc(now + timedelta(days=WITNESS_TTL_DAYS))}


def _witness_row(conn, code: str) -> dict:
    row = conn.execute("SELECT * FROM witnesses WHERE code=?", (normalise_code(code),)).fetchone()
    if not row:
        raise HTTPException(404, "code not found")
    created = datetime.fromisoformat(row["created_at"])
    row["expired"] = now_utc() > created + timedelta(days=WITNESS_TTL_DAYS)
    return row


def witness_public(conn, code: str) -> dict:
    """What the witness page may see: the entry's own summary and the worker's first name."""
    w = _witness_row(conn, code)
    e = conn.execute("SELECT work_date, site, contractor, hours, amount_paid, amount_pending, advance, "
                     "entry_type FROM entries WHERE id=?", (w["entry_id"],)).fetchone() or {}
    worker = conn.execute("SELECT name, language FROM workers WHERE id=?", (w["worker_id"],)).fetchone() or {}
    return {"code": w["code"], "confirmed": w["confirmed_at"] is not None, "expired": w["expired"],
            "worker_first_name": (worker.get("name") or "").split(" ")[0],
            "worker_language": worker.get("language"), "lang": w["lang"], "entry": e}


def witness_confirm(conn, code: str, name: str, phone: Optional[str], voice: Optional[bytes],
                    voice_mime: Optional[str], client_sha256: Optional[str] = None) -> dict:
    w = _witness_row(conn, code)
    if w["expired"]:
        raise HTTPException(410, "code expired")
    if w["confirmed_at"] is not None:
        raise HTTPException(409, "already confirmed")
    name = (name or "").strip()[:80]
    if not name:
        raise HTTPException(422, "name is required")
    voice_id = None
    with conn.transaction():
        if voice:
            if len(voice) > MAX_AUDIO_BYTES:
                raise HTTPException(413, "voice confirmation too large")
            ev = store_evidence(conn, w["worker_id"], "witness_voice", voice, voice_mime or "audio/webm",
                                client_sha256=client_sha256, entry_id=w["entry_id"],
                                actor=f"witness:{w['code']}")
            voice_id = ev["id"]
        conn.execute("UPDATE witnesses SET name=?, phone_masked=?, confirmed_at=?, voice_evidence_id=? "
                     "WHERE id=? AND confirmed_at IS NULL",
                     (name, mask_phone(phone), iso_utc(), voice_id, w["id"]))
    return {"ok": True, "voice_evidence_id": voice_id}


def witnesses_for_entry(conn, worker_id: int, entry_id: int) -> list:
    return conn.execute("SELECT id, entry_id, code, name, phone_masked, created_at, confirmed_at, "
                        "voice_evidence_id FROM witnesses WHERE worker_id=? AND entry_id=? ORDER BY id",
                        (worker_id, entry_id)).fetchall()


# ------------------------------------------------------------------ merkle anchors

_warned_dev_key = False


def signing_key() -> bytes:
    global _warned_dev_key
    key = os.environ.get("EVIDENCE_SIGNING_KEY", "").strip()
    if key:
        return key.encode()
    if not _warned_dev_key:
        log.warning("EVIDENCE_SIGNING_KEY is not set: anchors are signed with an insecure dev key")
        _warned_dev_key = True
    return b"hisaab-dev-signing-key-not-secret"


def dev_key_in_use() -> bool:
    return not os.environ.get("EVIDENCE_SIGNING_KEY", "").strip()


def _leaf(prefix: str, h: str) -> str:
    return hashlib.sha256(f"{prefix}:{h}".encode()).hexdigest()


def merkle_root(leaves: list) -> Optional[str]:
    level = sorted(leaves)
    if not level:
        return None
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [hashlib.sha256((level[i] + level[i + 1]).encode()).hexdigest()
                 for i in range(0, len(level), 2)]
    return level[0]


def day_leaves(conn, day: str) -> list:
    like = day + "%"
    leaves = [_leaf("E", r["sha256"]) for r in
              conn.execute("SELECT sha256 FROM evidence WHERE received_at LIKE ?", (like,)).fetchall()]
    leaves += [_leaf("N", r["hash"]) for r in
               conn.execute("SELECT hash FROM entries WHERE created_at LIKE ?", (like,)).fetchall()]
    return leaves


def sign_anchor(day: str, root: str, count: int) -> str:
    return hmac.new(signing_key(), f"{day}|{root}|{count}".encode(), hashlib.sha256).hexdigest()


def _anchor_public(row: dict) -> dict:
    row = dict(row)
    row["signature_valid"] = hmac.compare_digest(
        row["signature"], sign_anchor(row["anchor_date"], row["merkle_root"], row["leaf_count"]))
    return row


def seal_day(conn, day: str) -> Optional[dict]:
    """Create (once) the anchor for a UTC day. Returns None if the day has no records."""
    existing = conn.execute("SELECT * FROM anchors WHERE anchor_date=?", (day,)).fetchone()
    if existing:
        return _anchor_public(existing)
    leaves = day_leaves(conn, day)
    root = merkle_root(leaves)
    if root is None:
        return None
    try:
        conn.insert("INSERT INTO anchors (anchor_date, merkle_root, leaf_count, signature, created_at) "
                    "VALUES (?,?,?,?,?)", (day, root, len(leaves), sign_anchor(day, root, len(leaves)),
                                           iso_utc()))
    except Exception:  # lost a race with another process: the unique index protects us
        pass
    return _anchor_public(conn.execute("SELECT * FROM anchors WHERE anchor_date=?", (day,)).fetchone())


def ensure_anchors(conn, include_today: bool = False) -> None:
    today = now_utc().date().isoformat()
    days = set()
    for sql in ("SELECT DISTINCT substr(received_at,1,10) AS d FROM evidence",
                "SELECT DISTINCT substr(created_at,1,10) AS d FROM entries"):
        days.update(r["d"] for r in conn.execute(sql).fetchall() if r["d"])
    for d in sorted(days):
        if d < today or (include_today and d == today):
            seal_day(conn, d)


def provisional_today(conn) -> Optional[dict]:
    day = now_utc().date().isoformat()
    if conn.execute("SELECT 1 AS x FROM anchors WHERE anchor_date=?", (day,)).fetchone():
        return None
    leaves = day_leaves(conn, day)
    root = merkle_root(leaves)
    return None if root is None else {"anchor_date": day, "merkle_root": root,
                                      "leaf_count": len(leaves), "sealed": False}


def list_anchors(conn, limit: int = 60) -> list:
    rows = conn.execute("SELECT * FROM anchors ORDER BY anchor_date DESC LIMIT ?", (limit,)).fetchall()
    return [_anchor_public(r) for r in rows]


# ------------------------------------------------------------------ printable pieces

def _kind_text(ev: dict) -> str:
    if ev["kind"] == "photo":
        return "Photo: " + KIND_LABELS.get(ev.get("subkind") or "other", "Other")
    return {"voice": "Voice note (original audio)",
            "witness_voice": "Co-worker voice confirmation"}.get(ev["kind"], ev["kind"])


def _bi(key: str, lang: str) -> str:
    en = txt.label(key, "en-IN")
    own = txt.label(key, lang)
    return escape(en if own == en else f"{own} / {en}")


def annex_html(conn, worker: dict, official_lang: str = "en-IN") -> str:
    wl = worker["language"]
    evs = list(reversed(list_evidence(conn, worker["id"])))[:200]
    entries = {r["id"]: r for r in conn.execute(
        "SELECT id, work_date, hash FROM entries WHERE worker_id=?", (worker["id"],)).fetchall()}
    h = f"<h2>{_bi('annex_title', wl)}</h2>"
    if not evs:
        return h + f"<p>{_bi('none', wl)}</p>"
    rows = []
    for e in evs:
        ent = entries.get(e["entry_id"])
        match = {True: "yes", False: "NO", None: "-"}[e["hash_match"]]
        rows.append(
            f"<tr><td>{escape(e['received_at_ist'][:10])}</td><td>{escape(_kind_text(e))}"
            f"{(' - ' + escape(e['caption'])) if e['caption'] else ''}</td>"
            f"<td class='hash' style='word-break:break-all;font-size:8px'>{escape(e['sha256'])}</td>"
            f"<td>{escape(e['received_at_ist'].replace('T', ' ')[:19])} IST</td>"
            f"<td>{escape(ent['work_date']) + ' #' + str(ent['id']) if ent else '-'}</td>"
            f"<td>{match}</td></tr>")
    out = (h + "<table><thead><tr>"
           f"<th>{_bi('col_date', wl)}</th><th>{_bi('col_kind', wl)}</th><th>SHA-256</th>"
           f"<th>{_bi('col_server', wl)}</th><th>{_bi('col_entry', wl)}</th><th>{_bi('col_match', wl)}</th>"
           f"</tr></thead><tbody>{''.join(rows)}</tbody></table>")
    wit = conn.execute(
        "SELECT w.name, w.phone_masked, w.confirmed_at, w.voice_evidence_id, e.work_date, e.id AS eid "
        "FROM witnesses w JOIN entries e ON e.id=w.entry_id WHERE w.worker_id=? "
        "AND w.confirmed_at IS NOT NULL ORDER BY w.id", (worker["id"],)).fetchall()
    if wit:
        out += f"<h2>{_bi('witness_title', wl)}</h2><table><thead><tr>"
        out += (f"<th>{_bi('col_entry', wl)}</th><th>Name</th><th>Phone</th><th>{_bi('col_server', wl)}</th>"
                "<th>Voice</th></tr></thead><tbody>")
        for w in wit:
            out += (f"<tr><td>{escape(w['work_date'])} #{w['eid']}</td><td>{escape(w['name'] or '')}</td>"
                    f"<td>{escape(w['phone_masked'] or '-')}</td>"
                    f"<td>{escape((w['confirmed_at'] or '')[:19].replace('T', ' '))} UTC</td>"
                    f"<td>{('#' + str(w['voice_evidence_id'])) if w['voice_evidence_id'] else '-'}</td></tr>")
        out += "</tbody></table>"
    anchors = list_anchors(conn, 1)
    if anchors:
        a = anchors[0]
        out += (f"<h2>{_bi('anchor_title', wl)}</h2><table class='kv'>"
                f"<tr><td>Date (UTC)</td><td>{escape(a['anchor_date'])}</td></tr>"
                f"<tr><td>Merkle root</td><td class='hash' style='word-break:break-all'>{escape(a['merkle_root'])}</td></tr>"
                f"<tr><td>Records</td><td>{a['leaf_count']}</td></tr>"
                f"<tr><td>Server HMAC</td><td class='hash' style='word-break:break-all;font-size:8px'>{escape(a['signature'])}</td></tr>"
                "</table>")
    return out


def certificate_html(conn, worker: dict, mark_exported: bool = True) -> str:
    from . import ledger  # local import: keeps this module importable standalone
    wl = worker["language"]
    evs = list(reversed(list_evidence(conn, worker["id"])))
    ver = ledger.verify(conn, worker["id"])
    anchors = list_anchors(conn, 1)
    if mark_exported:
        for e in evs:
            custody(conn, e["id"], "exported", f"worker:{worker['id']}", "BSA s.63 certificate draft")
    rows = "".join(
        f"<tr><td>{e['id']}</td><td>{escape(_kind_text(e))}</td><td>{escape(e['mime'] or '')}</td>"
        f"<td>{e['size']}</td><td class='h'>{escape(e['sha256'])}</td>"
        f"<td class='h'>{escape(e['client_sha256'] or '-')}</td>"
        f"<td>{escape(e['received_at_ist'][:19].replace('T', ' '))} IST</td></tr>" for e in evs) \
        or "<tr><td colspan='7'>No evidence records.</td></tr>"
    anchor = ("None sealed yet." if not anchors else
              f"{escape(anchors[0]['anchor_date'])}: root {escape(anchors[0]['merkle_root'])} "
              f"({anchors[0]['leaf_count']} records), server HMAC {escape(anchors[0]['signature'])}")
    title_en, title_own = txt.label("cert_title", "en-IN"), txt.label("cert_title", wl)
    note_en, note_own = txt.label("cert_note", "en-IN"), txt.label("cert_note", wl)
    own = (f"<h1 lang='{wl}'>{escape(title_own)}</h1><p class='warn' lang='{wl}'>{escape(note_own)}</p>"
           if title_own != title_en else "")
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Hisaab - s.63(4) certificate draft</title>
<style>body{{font-family:'Noto Sans',system-ui,sans-serif;max-width:820px;margin:20px auto;padding:0 14px;color:#111;line-height:1.5}}
h1{{font-size:20px}}h2{{font-size:16px;margin-top:22px}}table{{border-collapse:collapse;width:100%;font-size:12px}}
td,th{{border:1px solid #888;padding:4px 6px;text-align:left;vertical-align:top}}.h{{font-family:monospace;font-size:9px;word-break:break-all}}
.warn{{border:2px solid #b00;background:#fff3f3;padding:10px;font-weight:700}}.box{{border:2px dashed #666;padding:14px;margin:10px 0}}
@media print{{.noprint{{display:none}}}}</style></head><body>
<button class="noprint" onclick="window.print()" style="padding:10px 18px;font-size:16px">Print</button>
{own}
<h1>{escape(title_en)}</h1>
<p class="warn">{escape(note_en)} This draft was generated automatically by Hisaab and is not legal advice.
The exact wording and field order of the Schedule must be checked against the notified text.</p>
<h2>Part A: to be signed by the person tendering the record</h2>
<p>I, <b>{escape(worker['name'])}</b>, of {escape(worker['city'])}, do hereby state as follows:</p>
<ol>
<li><b>The records.</b> The electronic records listed below were created by me using the Hisaab application
(version {escape(__version__)}) on my own mobile phone or browser, through its microphone, camera or form fields,
and were uploaded to the Hisaab server.</li>
<li><b>Device and software.</b> Hisaab is a web/mobile application (browser or Android WebView). Device make,
model and operating system: ____________________ (to be filled in by the worker).</li>
<li><b>How the records were produced.</b> Each record was captured by the application. Before upload the
browser computed its SHA-256 hash (where the browser supports it); on receipt the server computed the SHA-256
of the exact bytes received and stored the file unchanged. Every receipt, viewing, export and withdrawal is
written to an append-only custody log. Wage entries are chained with SHA-256
(chain valid: <b>{'yes' if ver['valid'] else 'NO'}</b>, head hash
<span class="h">{escape(ver['head_hash'])}</span>). Daily Merkle roots over all evidence and entry hashes are
signed by the server: {anchor}</li>
<li><b>Lawful control.</b> The device and account were in my lawful control during capture. ____ (confirm)</li>
</ol>
<h2>Hash values (algorithm: SHA-256)</h2>
<table><thead><tr><th>ID</th><th>Record</th><th>Format</th><th>Bytes</th><th>Server SHA-256</th>
<th>Phone SHA-256</th><th>Received</th></tr></thead><tbody>{rows}</tbody></table>
<p>Generated: {escape(iso_ist())} IST. Worker language of the app: {escape(wl)}.</p>
<p style="margin-top:40px">Signature of the person tendering the record: ______________________ &nbsp; Date: __________</p>
<h2>Part B: expert certificate</h2>
<div class="box"><b>NOT COMPLETED.</b> Part B must be completed and signed by an expert (for example a notified
Examiner of Electronic Evidence under IT Act s.79A, or a qualified cyber-forensics professional whom the court
accepts). Hisaab cannot fill in or sign Part B. Take the original files and this hash list to the expert, and
have a lawyer review this whole document before it is filed.</div>
</body></html>"""

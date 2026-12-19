"""Payment requests, access tokens and question locking."""
import base64, hashlib, hmac, json, os, secrets, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = Path(os.environ.get("STORE_DIR", ROOT / "data"))
DB = STORE / "payment_requests.json"
RECEIPTS = STORE / "receipts"
FREE_EXAM, FREE_COUNT = "2015", 20
# Admin identity is configurable; never bundle passwords in the source archive.
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "mengistubirhan721@gmail.com").strip().lower()
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")  # optional override; otherwise the salted hash below is used
# PBKDF2-SHA256 (200k rounds) of the default admin password: the plain text is never stored in the code.
ADMIN_SALT = "23f9e095e0713ee15ba11abb3015dd07"
ADMIN_HASH = "59e3e1ae19fadbd370685a148e7eccb1944ff63627ad4708ec31aa143440160e"
_admin = {"sessions": set(), "fails": 0, "locked_until": 0}
MAX_FILE = 5 * 1024 * 1024
MAGIC = {b"\x89PNG": ".png", b"\xff\xd8\xff": ".jpg", b"%PDF": ".pdf"}
LOCK = threading.Lock()

def _read():
    return json.loads(DB.read_text(encoding="utf-8")) if DB.exists() else []

def _write(rows):
    STORE.mkdir(parents=True, exist_ok=True)
    tmp = DB.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(DB)

def status(email):
    mine = [r["status"] for r in _read() if r.get("email") == email]
    if "approved" in mine:
        return "approved"
    return mine[-1] if mine else "none"

def admin_login(p):
    if _admin["locked_until"] > time.time():
        raise ValueError("ብዙ ሙከራ አድርገዋል፣ ከ15 ደቂቃ በኋላ ይሞክሩ")
    email_ok = hmac.compare_digest(str(p.get("email", "")).strip().lower().encode(), ADMIN_EMAIL.encode())
    given = str(p.get("password", ""))
    if len(ADMIN_PASSWORD) >= 8:
        pass_ok = hmac.compare_digest(given.encode(), ADMIN_PASSWORD.encode())
    else:
        h = hashlib.pbkdf2_hmac("sha256", given.encode(), bytes.fromhex(ADMIN_SALT), 200_000).hex()
        pass_ok = hmac.compare_digest(h, ADMIN_HASH)
    if not (email_ok and pass_ok):
        _admin["fails"] += 1
        if _admin["fails"] >= 5:
            _admin.update(fails=0, locked_until=time.time() + 900)
        raise ValueError("Email ወይም password ተሳስቷል")
    _admin["fails"] = 0
    token = secrets.token_urlsafe(24)
    _admin["sessions"].add(token)
    return token

def is_admin(token):
    return token in _admin["sessions"]

def submit(p, email):
    name, phone = str(p.get("student_name", "")).strip()[:80], str(p.get("phone", "")).strip()[:20]
    if not name or len(phone) < 9:
        raise ValueError("ስም እና ትክክለኛ ስልክ ያስገቡ")
    raw = base64.b64decode(str(p.get("file_data", "")), validate=True)
    ext = next((e for m, e in MAGIC.items() if raw.startswith(m)), None)
    if not ext or len(raw) > MAX_FILE:
        raise ValueError("PNG, JPG ወይም PDF (እስከ 5MB) ብቻ ይላኩ")
    with LOCK:
        rows = _read()
        if any(r.get("email") == email and r["status"] == "pending" for r in rows):
            raise ValueError("ደረሰኝዎ አስቀድሞ ተልኳል፣ Admin እስኪያረጋግጥ ይጠብቁ")
        if status(email) == "approved":
            raise ValueError("ክፍያዎ አስቀድሞ ተረጋግጧል")
        if sum(r["status"] == "pending" for r in rows) >= 300:
            raise ValueError("ብዙ ጥያቄ እየተጠባበቀ ነው፣ ቆይተው ይሞክሩ")
        rid = secrets.token_hex(8)
        RECEIPTS.mkdir(parents=True, exist_ok=True)
        (RECEIPTS / (rid + ext)).write_bytes(raw)
        rows.append({"id": rid, "email": email, "student_name": name, "phone": phone,
                     "tx_ref": str(p.get("tx_ref", "")).strip()[:40], "file_name": rid + ext,
                     "status": "pending", "created": time.strftime("%Y-%m-%d %H:%M")})
        _write(rows)

def latest(email):
    """The student's most relevant payment request (approved wins, else the newest)."""
    mine = [r for r in _read() if r.get("email") == email]
    ok = [r for r in mine if r["status"] == "approved"]
    return (ok or mine or [None])[-1]

def set_status(rid, new, reason=""):
    with LOCK:
        rows = _read()
        row = next((r for r in rows if r["id"] == rid), None)
        if not row or new not in ("approved", "rejected"):
            raise ValueError("not found")
        row["status"] = new
        row["decided"] = time.strftime("%Y-%m-%d %H:%M")
        row["reason"] = str(reason or "").strip()[:200] if new == "rejected" else ""
        _write(rows)

def _json(rel):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))

def free_numbers():
    qs = _json(f"data/exams/{FREE_EXAM}/questions.json")["questions"]
    return {str(q.get("examNumber")) for q in qs[:FREE_COUNT]}

def data_file(path, unlocked):
    """Return the JSON a visitor may see, None for 404, or "locked"."""
    cat = _json("data/catalog.json")
    if path == "data/catalog.json":
        for e in cat["exams"]:
            e["locked"] = not unlocked and e["id"] != FREE_EXAM
        return cat
    if path == "data/cognitive_practice.json":
        c = _json(path)
        if not unlocked:
            free = free_numbers()
            for lv in c["levels"]:
                all_n = len(lv["questions"])
                lv["questions"] = [q for q in lv["questions"] if str(q.get("sourceExamId")) == FREE_EXAM and str(q.get("examNumber")) in free]
                lv["count"] = len(lv["questions"])
                lv["lockedCount"] = all_n - lv["count"]
        return c
    exam = next((e for e in cat["exams"] if e["questionsPath"] == path), None)
    if not exam:
        return None
    if not unlocked and exam["id"] != FREE_EXAM:
        return "locked"
    d = _json(path)
    if not unlocked:
        d["lockedCount"] = max(0, len(d["questions"]) - FREE_COUNT)
        d["questions"] = d["questions"][:FREE_COUNT]
    return d

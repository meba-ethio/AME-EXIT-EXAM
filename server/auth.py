"""Student accounts: register, login, password reset."""
import hashlib, hmac, os, re, secrets, smtplib, threading, time
from email.message import EmailMessage
import json
from paywall import STORE

DB = STORE / "users.json"
LOCK = threading.RLock()

def _read():
    return json.loads(DB.read_text(encoding="utf-8")) if DB.exists() else {}

def _write(users):
    STORE.mkdir(parents=True, exist_ok=True)
    tmp = DB.with_suffix(".tmp")
    tmp.write_text(json.dumps(users, ensure_ascii=False), encoding="utf-8")
    tmp.replace(DB)

def _hash(text, salt):
    return hashlib.pbkdf2_hmac("sha256", text.encode(), bytes.fromhex(salt), 200_000).hex()

def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()

def _set_password(u, password):
    if len(password) < 8:
        raise ValueError("Password ቢያንስ 8 ፊደል/ቁጥር ይሁን")
    u["salt"] = secrets.token_hex(16)
    u["hash"] = _hash(password, u["salt"])

def _device(p):
    d = str(p.get("deviceId", "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,80}", d):
        raise ValueError("Device መለያ አልተገኘም። ገጹን ያድሱ (Refresh) እና እንደገና ይሞክሩ።")
    return _sha("device:" + d)

DEVICE_MSG = "ይህ አካውንት የተመዘገበው በሌላ መሣሪያ ነው። በተመዘገቡበት መሣሪያ ብቻ ይግቡ። መሣሪያ ከቀየሩ Admin ን ያነጋግሩ።"

def _check_device(u, dev):
    """Bind the account to the first device; every other device is refused."""
    bound = u.get("deviceHash")
    if not bound:
        u["deviceHash"] = dev  # legacy accounts bind on their first login
    elif not hmac.compare_digest(bound, dev):
        raise ValueError(DEVICE_MSG)

def admin_set_password(email, password, release_device=False):
    """Admin gives a student a brand-new password (e.g. after the student asked on Telegram)."""
    with LOCK:
        users = _read(); u = users.get(email)
        if not u: raise ValueError("ይህ email የተመዘገበ ተማሪ የለም። Student not found.")
        _set_password(u, password)  # enforces the 8-character minimum
        u.update(sessions=[], fails=0, locked_until=0)
        u.pop("reset", None)
        if release_device: u.pop("deviceHash", None)
        _write(users)

def reset_device(email):
    with LOCK:
        users = _read(); u = users.get(email)
        if not u: return False
        u.pop("deviceHash", None); u["sessions"] = []
        _write(users)
    return True

def _session(u):
    token = secrets.token_urlsafe(24)
    u["sessions"] = [_sha(token)]  # one device: a new login ends the old one
    return token

def user_for(token, device=None):
    if token:
        h = _sha(token)
        for email, u in _read().items():
            if h in u.get("sessions", []):
                bound = u.get("deviceHash")
                if bound and not (device and hmac.compare_digest(bound, _sha("device:" + str(device)))):
                    return None  # token used from a different device
                return {"email": email, "name": u["name"], "role": "student"}
    return None

def _smtp_ready():
    return bool(os.environ.get("SMTP_USER", "").strip() and os.environ.get("SMTP_PASS", "").strip())

def _email(p):
    return str(p.get("email", "")).strip().lower()[:120]

def register(p):
    email, name = _email(p), str(p.get("name", "")).strip()[:80]
    if not name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("ስም እና ትክክለኛ email ያስገቡ")
    if p.get("se") != "yes":
        raise ValueError("ለ Software Engineering ተማሪዎች ብቻ ነው")
    from paywall import ADMIN_EMAIL
    if email == ADMIN_EMAIL:
        raise ValueError("ይህ email ለ Student መመዝገብ አይቻልም")
    dev = _device(p)
    with LOCK:
        users = _read()
        if email in users:
            raise ValueError("ይህ email ተመዝግቧል፣ Login ያድርጉ")
        verify = False  # email OTP disabled: students register with name/email/password only
        u = users[email] = {"name": name, "role": "student", "department": str(p.get("department") or "Software Engineering").strip()[:100], "createdAt": time.time(), "deviceHash": dev, "emailVerified": not verify}
        _set_password(u, str(p.get("password", "")))
        if not verify:
            token = _session(u)
            _write(users)
            return {"verificationRequired": False, "token": token, "email": email}
        code = f"{secrets.randbelow(10**6):06d}"
        u["verification"] = {"code": _sha(code), "expires": time.time() + 15 * 60, "tries": 0, "sent": time.time()}
        _write(users)
    try:
        _send_verification_mail(email, code)
    except Exception as e:
        with LOCK:
            users = _read(); users.pop(email, None); _write(users)
        print("Email verification delivery failed:", repr(e), flush=True)
        raise ValueError("Email verification code መላክ አልተቻለም። Admin SMTP_USER እና SMTP_PASS እንዲያስተካክል ያሳውቁ።")
    return {"verificationRequired": True, "email": email, "message": "6-digit verification code ወደ emailዎ ተልኳል። Inbox/Spam ይመልከቱ።"}

def login(p):
    dev = _device(p)
    with LOCK:
        users = _read()
        u = users.get(_email(p))
        if u and u.get("locked_until", 0) > time.time():
            raise ValueError("ብዙ ሙከራ አድርገዋል፣ ከ15 ደቂቃ በኋላ ይሞክሩ")
        if not u or not hmac.compare_digest(u["hash"], _hash(str(p.get("password", "")), u["salt"])):
            if u:
                u["fails"] = u.get("fails", 0) + 1
                if u["fails"] >= 5:
                    u.update(fails=0, locked_until=time.time() + 900)
                _write(users)
            raise ValueError("Email ወይም password ተሳስቷል")
        _check_device(u, dev)  # password was right, but is this the registered device?
        u["fails"] = 0
        token = _session(u)
        _write(users)
    return token

def verify_email(p):
    dev = _device(p)
    email = _email(p); code = str(p.get("code", "")).strip()
    with LOCK:
        users = _read(); u = users.get(email); v = (u or {}).get("verification")
        if not v or v.get("expires", 0) < time.time() or v.get("tries", 0) >= 5:
            raise ValueError("Verification code ጊዜው አልፏል ወይም አይሰራም። Resend code ይጫኑ።")
        if not hmac.compare_digest(v.get("code", ""), _sha(code)):
            v["tries"] = v.get("tries", 0) + 1; _write(users)
            raise ValueError("Verification code ተሳስቷል።")
        _check_device(u, dev)
        u["emailVerified"] = True; u.pop("verification", None)
        token = _session(u); _write(users)
    return token

def resend_verification(p):
    email = _email(p)
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("ትክክለኛ Email ያስገቡ")
    with LOCK:
        users = _read(); u = users.get(email)
        if not u: raise ValueError("ይህ Email አልተመዘገበም።")
        if u.get("emailVerified", True): raise ValueError("Email አስቀድሞ ተረጋግጧል።")
        if time.time() - u.get("verification", {}).get("sent", 0) < 60:
            raise ValueError("አዲስ code ለመጠየቅ 1 ደቂቃ ይጠብቁ።")
        code = f"{secrets.randbelow(10**6):06d}"
        u["verification"] = {"code": _sha(code), "expires": time.time()+900, "tries": 0, "sent": time.time()}
        _write(users)
    try: _send_verification_mail(email, code)
    except Exception as e:
        with LOCK:
            users = _read(); users[email].pop("verification", None); _write(users)
        print("Verification resend failed:", repr(e), flush=True)
        raise ValueError("Email መላክ አልተቻለም። SMTP settings ያረጋግጡ።")
    return "አዲስ verification code ተልኳል።"

def new_code(email, minutes):
    with LOCK:
        users = _read()
        u = users.get(email)
        if not u:
            return None
        code = f"{secrets.randbelow(10**6):06d}"
        u["reset"] = {"code": _sha(code), "expires": time.time() + minutes * 60, "tries": 0, "sent": time.time()}
        _write(users)
    return code

def _send_verification_mail(to, code):
    smtp_user = os.environ.get("SMTP_USER", "").strip(); smtp_pass = os.environ.get("SMTP_PASS", "").strip()
    if not smtp_user or not smtp_pass: raise RuntimeError("Email service is not configured. Set SMTP_USER and SMTP_PASS.")
    msg = EmailMessage(); msg["Subject"] = "Verify your email — Ethiopian SE Exit Exam"; msg["From"] = smtp_user; msg["To"] = to
    msg.set_content(f"Hello,\n\nYour email verification code is: {code}\n\nThis code expires in 15 minutes. If you did not create this account, ignore this email.\n\nEthiopian Software Engineering Exit Exam Practice")
    with smtplib.SMTP_SSL(os.environ.get("SMTP_HOST", "smtp.gmail.com"), int(os.environ.get("SMTP_PORT", "465")), timeout=20) as smtp:
        smtp.login(smtp_user, smtp_pass); smtp.send_message(msg)

def _send_mail(to, code):
    """Send a short password-reset email through the configured Gmail SMTP account."""
    smtp_user = os.environ.get("SMTP_USER", "").strip()
    smtp_pass = os.environ.get("SMTP_PASS", "").strip()
    if not smtp_user or not smtp_pass:
        raise RuntimeError("Email service is not configured. Set SMTP_USER and SMTP_PASS.")
    msg = EmailMessage()
    msg["Subject"] = "Password reset — Ethiopian SE Exit Exam"
    msg["From"] = smtp_user
    msg["To"] = to
    msg.set_content(
        "Hello,\n\n"
        f"Your password reset code is: {code}\n\n"
        "This code expires in 15 minutes. Enter it on the Forgot Password page "
        "to choose a new password. If you did not request this, ignore this email.\n\n"
        "Ethiopian Software Engineering Exit Exam Practice"
    )
    with smtplib.SMTP_SSL(os.environ.get("SMTP_HOST", "smtp.gmail.com"), int(os.environ.get("SMTP_PORT", "465")), timeout=20) as smtp:
        smtp.login(smtp_user, smtp_pass)
        smtp.send_message(msg)

def forgot(p):
    if not _smtp_ready():
        raise ValueError("Password ረስተዋል? Admin ን በTelegram ያነጋግሩ፤ አዲስ password ይሰጡዎታል። Contact the admin on Telegram for a new password.")
    email = _email(p)
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("ትክክለኛ Gmail/Email ያስገቡ")
    with LOCK:
        users = _read()
        u = users.get(email)
        if not u:
            # Keep the response generic so account existence is not disclosed.
            return "If this email is registered, a reset code will be sent. Check Inbox and Spam."
        last_sent = u.get("reset", {}).get("sent", 0)
        if time.time() - last_sent < 60:
            return "A reset email was already sent recently. Check Inbox/Spam and try again in 1 minute."
        code = new_code(email, 15)
    try:
        _send_mail(email, code)
    except Exception as e:
        # Invalidate the code if delivery failed so an undelivered code cannot be used.
        with LOCK:
            users = _read()
            current = users.get(email)
            if current:
                current.pop("reset", None)
                _write(users)
        print("Password reset email failed:", repr(e), flush=True)
        raise ValueError("Email መላክ አልተቻለም። Admin የGmail SMTP settings (SMTP_USER/SMTP_PASS) እንዲያስተካክል ያሳውቁ።")
    return "Reset code ወደ emailዎ ተልኳል። Gmail Inbox ወይም Spam ይመልከቱ።"

def reset(p):
    dev = _device(p)
    with LOCK:
        users = _read()
        u = users.get(_email(p))
        r = (u or {}).get("reset")
        if not r or r["expires"] < time.time() or r["tries"] >= 5:
            raise ValueError("Code አይሰራም፣ አዲስ ይጠይቁ")
        if not hmac.compare_digest(r["code"], _sha(str(p.get("code", "")).strip())):
            r["tries"] += 1
            _write(users)
            raise ValueError("Code ተሳስቷል")
        _check_device(u, dev)
        _set_password(u, str(p.get("password", "")))
        u.pop("reset")
        u.update(sessions=[], fails=0, locked_until=0)
        token = _session(u)
        _write(users)
    return token

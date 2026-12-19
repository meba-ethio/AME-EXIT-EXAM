"""Practice app server: static files + offline explanations API."""

import json
import os
import re
from http.server import SimpleHTTPRequestHandler
from pathlib import Path
from socketserver import ThreadingTCPServer
from urllib.parse import unquote
import paywall
import auth

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public"
CATALOG = ROOT / "data" / "catalog.json"
PORT = int(os.environ.get("PORT", "8081"))

_deep_cache: dict[str, tuple[float, dict]] = {}


ADMIN_EXAMS_CATALOG = paywall.STORE / "admin_exams_catalog.json"
ADMIN_EXAMS_DIR = paywall.STORE / "admin_exams"

def load_catalog() -> dict:
    base = json.loads(CATALOG.read_text(encoding="utf-8")) if CATALOG.exists() else {"exams": []}
    saved = read_json_store(ADMIN_EXAMS_CATALOG, {"exams": []})
    base["exams"] = list(base.get("exams", [])) + list(saved.get("exams", []))
    return base

def save_admin_exam_catalog(catalog):
    paywall.STORE.mkdir(parents=True, exist_ok=True)
    tmp = ADMIN_EXAMS_CATALOG.with_suffix(".tmp")
    tmp.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(ADMIN_EXAMS_CATALOG)

def exam_asset_path(exam, kind="questions"):
    if exam.get("storagePath"):
        return paywall.STORE / exam["storagePath"] / ("questions.json" if kind == "questions" else "deep_explanations.json")
    rel = exam.get("questionsPath" if kind == "questions" else "deepPath", "")
    return ROOT / rel


def _read_deep_file(path: Path, cache_key: str) -> dict:
    # Check the file metadata BEFORE reading/parsing. The previous implementation
    # parsed every explanation JSON on every health check, even when cached.
    try:
        mtime = path.stat().st_mtime_ns
    except OSError:
        return {}
    cached = _deep_cache.get(cache_key)
    if cached and cached[0] == mtime:
        return cached[1]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    _deep_cache[cache_key] = (mtime, data)
    return data


def load_deep(exam_id: str = "2015") -> dict:
    for exam in load_catalog().get("exams", []):
        if exam.get("id") == exam_id:
            path = exam_asset_path(exam, "deep")
            if path.is_file():
                return _read_deep_file(path, exam_id)
    legacy = ROOT / "data" / "deep_explanations.json"
    if legacy.is_file():
        return _read_deep_file(legacy, exam_id)
    return {}


def offline_explain(payload: dict, deep: dict) -> dict:
    exam_num = str(payload.get("examNumber", ""))
    if exam_num in deep:
        entry = deep[exam_num]
        return {
            "overview": entry.get("overview", ""),
            "options": entry.get("options", {}),
            "studyTip": entry.get("studyTip", ""),
            "source": "offline-deep",
        }

    q = payload["question"]
    answer = payload["answer"]
    opts = {o["key"]: o["text"] for o in payload["options"]}
    topic = payload.get("topic", "General")

    options_out = {}
    for key, text in opts.items():
        if key == answer:
            options_out[key] = (
                f"CORRECT — {text}\n\n"
                f"This matches what the question asks in {topic}. "
                f"It is the standard answer taught in software engineering exit exam preparation."
            )
        else:
            options_out[key] = (
                f"INCORRECT — {text}\n\n"
                f"This is a distractor. It may relate to {topic} but does not satisfy this question. "
                f"Compare with option {answer}."
            )

    return {
        "overview": (
            f"This {topic} question tests a specific definition or rule. "
            f"The correct answer is {answer}: {opts.get(answer, '')}."
        ),
        "options": options_out,
        "studyTip": f"Review {topic} notes and practice similar MCQs.",
        "source": "offline-fallback",
    }


ADMIN_CONFIG = paywall.STORE / "admin_config.json"
ACTIVITY_DB = paywall.STORE / "admin_activity.json"
RESULTS_DB = paywall.STORE / "exam_results.json"

def read_json_store(path, default):
    try: return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError): return default

def append_activity(kind, message, email="", extra=None):
    paywall.STORE.mkdir(parents=True, exist_ok=True)
    rows = read_json_store(ACTIVITY_DB, [])
    rows.append({"type": kind, "message": message[:240], "email": email[:120], "at": __import__("time").time(), **(extra or {})})
    ACTIVITY_DB.write_text(json.dumps(rows[-500:], ensure_ascii=False, indent=2), encoding="utf-8")
def read_admin_config():
    try: return json.loads(ADMIN_CONFIG.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError): return {"registrationOpen": True, "scheduledExams": []}
def write_admin_config(cfg):
    paywall.STORE.mkdir(parents=True, exist_ok=True)
    tmp = ADMIN_CONFIG.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(ADMIN_CONFIG)


# ── Admin question management helpers ──────────────────────────────────────
def find_exam(exam_id):
    return next((e for e in load_catalog().get("exams", []) if e.get("id") == str(exam_id or "").strip()), None)

def clean_question(p):
    text = str(p.get("text", "")).strip()[:5000]
    topic = str(p.get("topic", "") or "General").strip()[:120] or "General"
    options = [{"key": k, "text": str(p.get("option" + k, "")).strip()[:1000]} for k in "ABCD"]
    answer = str(p.get("answer", "")).strip().upper()[:1]
    if not text or any(not o["text"] for o in options) or answer not in list("ABCD"):
        raise ValueError("Question, all four options and correct answer are required.")
    return {"text": text, "topic": topic, "options": options, "answer": answer, "explanation": str(p.get("explanation", "")).strip()[:4000]}

def update_question_count(exam, n):
    exam["questionCount"] = n
    if exam.get("storagePath"):
        ac = read_json_store(ADMIN_EXAMS_CATALOG, {"exams": []})
        for e in ac.get("exams", []):
            if e.get("id") == exam.get("id"): e["questionCount"] = n
        save_admin_exam_catalog(ac)
    else:
        cat = load_catalog()
        for e in cat.get("exams", []):
            if e.get("id") == exam.get("id"): e["questionCount"] = n
        CATALOG.write_text(json.dumps({"exams": [e for e in cat.get("exams", []) if not e.get("storagePath")]}, ensure_ascii=False, indent=2), encoding="utf-8")

def append_questions(exam, items):
    """Append validated questions to an exam bank (and optional explanations). Returns (numbers, total)."""
    qpath = exam_asset_path(exam, "questions")
    data = json.loads(qpath.read_text(encoding="utf-8"))
    qs = data.setdefault("questions", [])
    nxt = max([int(q.get("examNumber") or 0) for q in qs] + [0]) + 1
    dpath = exam_asset_path(exam, "deep")
    deep = {}
    if any(i.get("explanation") for i in items):
        try: deep = json.loads(dpath.read_text(encoding="utf-8")) if dpath.is_file() else {}
        except (OSError, json.JSONDecodeError): deep = {}
    numbers = []
    for it in items:
        qs.append({"examNumber": nxt, "id": nxt, "topic": it["topic"], "text": it["text"], "options": it["options"], "answer": it["answer"], "concept": it["explanation"] or f"Key idea ({it['topic']})", "addedByAdmin": True})
        if it.get("explanation"):
            deep[str(nxt)] = {"overview": it["explanation"] + f"\n\n✅ Answer: {it['answer']}", "options": {}, "studyTip": f"Review: {it['topic']}"}
        numbers.append(nxt); nxt += 1
    data["total"] = len(qs); data["dataRevision"] = int(data.get("dataRevision", 0)) + 1
    qpath.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    if deep:
        dpath.parent.mkdir(parents=True, exist_ok=True)
        dpath.write_text(json.dumps(deep, ensure_ascii=False, indent=2), encoding="utf-8")
    update_question_count(exam, len(qs))
    return numbers, len(qs)

def parse_bulk(text):
    """Blocks separated by a blank line:  Q: .. / A) .. B) .. C) .. D) .. / Answer: B / Topic: .. / Explanation: .."""
    items, errors = [], []
    blocks = [b for b in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()) if b.strip()]
    for n, block in enumerate(blocks[:300], 1):
        f = {"text": [], "explanation": []}; cur = "text"; opts = {}
        for line in block.split("\n"):
            l = line.strip()
            m = re.match(r"^(?:Q(?:uestion)?\s*\d*\s*[:.)-]|\d+\s*[.)])\s*(.*)$", l, re.I)
            mo = re.match(r"^\(?([ABCD])[\).:]\s*(.*)$", l)
            ma = re.match(r"^(?:Answer|Ans|Correct)\s*[:=-]\s*\(?([ABCD])\)?", l, re.I)
            mt = re.match(r"^Topic\s*[:=-]\s*(.*)$", l, re.I)
            me = re.match(r"^(?:Explanation|Explain)\s*[:=-]\s*(.*)$", l, re.I)
            if ma: f["answer"] = ma.group(1).upper(); cur = None
            elif mt: f["topic"] = mt.group(1); cur = None
            elif me: f["explanation"].append(me.group(1)); cur = "explanation"
            elif mo: opts[mo.group(1)] = mo.group(2); cur = "opt:" + mo.group(1)
            elif m and not f["text"]: f["text"].append(m.group(1)); cur = "text"
            elif cur == "text": f["text"].append(l)
            elif cur == "explanation": f["explanation"].append(l)
            elif cur and cur.startswith("opt:"): opts[cur[4:]] += " " + l
        try:
            items.append(clean_question({"text": " ".join(x for x in f["text"] if x), "topic": f.get("topic", ""), "answer": f.get("answer", ""), "explanation": " ".join(x for x in f["explanation"] if x),
                                         **{"option" + k: opts.get(k, "") for k in "ABCD"}}))
        except ValueError:
            errors.append(f"question #{n} is missing text, an option (A–D) or the Answer line")
    return items, errors


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PUBLIC), **kwargs)

    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Access-Token, X-Admin-Code, X-Device-Id")
        if self.path.endswith(".json"):
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()

    def _send(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _unlocked(self):
        user = self._user()
        return bool(user) and paywall.status(user["email"]) == "approved"

    def _user(self):
        return auth.user_for(self.headers.get("X-Access-Token"), self.headers.get("X-Device-Id"))

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 7_500_000:
                return self._send({"error": "ፋይሉ በጣም ትልቅ ነው"}, 413)
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if self.path == "/api/register":
                if not read_admin_config().get("registrationOpen", True):
                    return self._send({"error": "Student registration is currently closed by the administrator."}, 403)
                result = auth.register(payload)
                append_activity("registration", f"New student registered: {str(payload.get('name','Student'))[:80]}", auth._email(payload))
                return self._send(result)
            if self.path == "/api/verify-email":
                token = auth.verify_email(payload)
                append_activity("email_verified", "Student email verified", auth._email(payload))
                return self._send({"token": token})
            if self.path == "/api/resend-verification":
                return self._send({"message": auth.resend_verification(payload)})
            if self.path in ("/api/login", "/api/reset"):
                return self._send({"token": getattr(auth, self.path[5:])(payload)})
            if self.path == "/api/admin/login":
                return self._send({"token": paywall.admin_login(payload)})
            # Every admin write endpoint is protected centrally. Only the login
            # endpoint above is public; students cannot mutate admin settings,
            # create exams, add questions, or manage payment requests.
            if self.path.startswith("/api/admin/") and not paywall.is_admin(self.headers.get("X-Admin-Code")):
                return self._send({"error": "Admin authentication required."}, 401)
            if self.path == "/api/forgot":
                return self._send({"message": auth.forgot(payload)})
            if self.path in ("/api/activity/tab-switch", "/api/exam-result"):
                user = self._user()
                if not user: return self._send({"error": "login"}, 401)
                if self.path == "/api/activity/tab-switch":
                    append_activity("tab_switch", f"Tab switch detected during exam: {str(payload.get('examTitle', 'Exam'))[:120]}", user["email"], {"examTitle": str(payload.get("examTitle", "Exam"))[:120]})
                    return self._send({"ok": True})
                result = {"email": user["email"], "name": user.get("name", "Student"), "examId": str(payload.get("examId", ""))[:100], "examTitle": str(payload.get("examTitle", "Exam"))[:120], "pct": max(0, min(100, float(payload.get("pct", 0)))), "passed": float(payload.get("pct", 0)) >= 50, "at": __import__("time").time()}
                paywall.STORE.mkdir(parents=True, exist_ok=True)
                results = read_json_store(RESULTS_DB, [])
                results.append(result)
                RESULTS_DB.write_text(json.dumps(results[-5000:], ensure_ascii=False, indent=2), encoding="utf-8")
                append_activity("exam_result", f"{result['name']} completed {result['examTitle']} — {result['pct']:.1f}%", user["email"], {"passed": result["passed"]})
                return self._send({"ok": True})
            if self.path == "/api/admin/settings":
                cfg = read_admin_config()
                cfg["registrationOpen"] = bool(payload.get("registrationOpen"))
                write_admin_config(cfg)
                return self._send({"ok": True, "registrationOpen": cfg["registrationOpen"]})
            if self.path == "/api/admin/exams/create":
                title = str(payload.get("title", "")).strip()[:120]
                starts = str(payload.get("startsAt", "")).strip()
                hours = max(1, min(8, int(payload.get("timeLimitHours", 3))))
                if not title or not starts:
                    return self._send({"error": "Exam title and start date/time are required."}, 400)
                catalog = load_catalog()
                base = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:36] or "exam"
                exam_id, suffix = base, 2
                existing = {str(e.get("id")) for e in catalog.get("exams", [])}
                while exam_id in existing:
                    exam_id = f"{base}-{suffix}"; suffix += 1
                exam_dir = ADMIN_EXAMS_DIR / exam_id
                exam_dir.mkdir(parents=True, exist_ok=False)
                qfile = exam_dir / "questions.json"
                qfile.write_text(json.dumps({"title": title, "source": "Admin-created exam", "total": 0, "focusGuide": {}, "questions": [], "dataRevision": 1}, ensure_ascii=False, indent=2), encoding="utf-8")
                (exam_dir / "deep_explanations.json").write_text("{}", encoding="utf-8")
                admin_catalog = read_json_store(ADMIN_EXAMS_CATALOG, {"exams": []})
                admin_catalog.setdefault("exams", []).append({"id": exam_id, "title": title, "questionsPath": f"data/admin-exams/{exam_id}/questions.json", "deepPath": f"data/admin-exams/{exam_id}/deep_explanations.json", "storagePath": f"admin_exams/{exam_id}", "timeLimitHours": hours, "questionCount": 0, "source": "Admin-created"})
                save_admin_exam_catalog(admin_catalog)
                cfg = read_admin_config(); cfg.setdefault("scheduledExams", []).append({"id": exam_id, "title": title, "startsAt": starts, "timeLimitHours": hours})
                write_admin_config(cfg)
                return self._send({"ok": True, "exam": {"id": exam_id, "title": title}})
            if self.path == "/api/admin/exams/assign":
                exam_id = str(payload.get("examId", "")).strip()
                selected = payload.get("studentEmails", [])
                if not isinstance(selected, list):
                    return self._send({"error": "Select one or more student accounts."}, 400)
                catalog = load_catalog()
                exam = next((e for e in catalog.get("exams", []) if e.get("id") == exam_id and e.get("source") == "Admin-created"), None)
                if not exam:
                    return self._send({"error": "Select a valid admin-created exam."}, 404)
                users = auth._read()
                valid = sorted({str(email).strip().lower() for email in selected if str(email).strip().lower() in users and paywall.status(str(email).strip().lower()) == "approved"})
                if not valid:
                    return self._send({"error": "Select at least one registered student with approved payment."}, 400)
                cfg = read_admin_config()
                assignments = cfg.setdefault("examAssignments", {})
                # Add newly selected students without removing previously assigned accounts.
                assignments[exam_id] = sorted(set(assignments.get(exam_id, [])) | set(valid))
                write_admin_config(cfg)
                saved = assignments[exam_id]
                return self._send({"ok": True, "examId": exam_id, "assignedCount": len(saved), "studentEmails": saved})
            if self.path == "/api/admin/questions/add":
                exam = find_exam(payload.get("examId"))
                if not exam: return self._send({"error": "Select a valid exam bank."}, 404)
                item = clean_question(payload)
                added, total = append_questions(exam, [item])
                return self._send({"ok": True, "count": total, "number": added[0]})
            if self.path == "/api/admin/questions/bulk":
                exam = find_exam(payload.get("examId"))
                if not exam: return self._send({"error": "Select a valid exam bank."}, 404)
                items, errors = parse_bulk(str(payload.get("text", ""))[:400_000])
                if errors and not payload.get("skipInvalid"):
                    return self._send({"error": "Fix these and try again: " + "; ".join(errors[:6]), "errors": errors}, 400)
                if not items:
                    return self._send({"error": "No valid questions found. Check the format shown under the box."}, 400)
                added, total = append_questions(exam, items)
                return self._send({"ok": True, "added": len(added), "skipped": len(errors), "count": total})
            if self.path == "/api/admin/questions/delete":
                exam = find_exam(payload.get("examId"))
                if not exam: return self._send({"error": "Select a valid exam bank."}, 404)
                qpath = exam_asset_path(exam, "questions"); data = json.loads(qpath.read_text(encoding="utf-8"))
                num = payload.get("examNumber")
                keep, removed = [], None
                for q in data.get("questions", []):
                    if removed is None and q.get("examNumber") == num and (q.get("addedByAdmin") or exam.get("storagePath")): removed = q
                    else: keep.append(q)
                if removed is None: return self._send({"error": "Only questions added from the admin dashboard can be deleted."}, 400)
                data["questions"] = keep; data["total"] = len(keep); data["dataRevision"] = int(data.get("dataRevision", 0)) + 1
                qpath.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                update_question_count(exam, len(keep))
                return self._send({"ok": True, "count": len(keep)})
            if self.path == "/api/admin/set-password":
                email = auth._email(payload)
                auth.admin_set_password(email, str(payload.get("password", "")), bool(payload.get("releaseDevice")))
                append_activity("password_reset", "Admin set a new password for a student", email)
                return self._send({"ok": True})
            if self.path == "/api/admin/reset-device":
                ok = auth.reset_device(auth._email(payload))
                return self._send({"ok": True} if ok else {"error": "Student not found."}, 200 if ok else 404)
            if self.path == "/api/admin/reset-code":
                if not paywall.is_admin(self.headers.get("X-Admin-Code")):
                    return self._send({"error": "login"}, 401)
                code = auth.new_code(auth._email(payload), 60)
                return self._send({"code": code}) if code else self._send({"error": "email አልተገኘም"}, 404)
            if self.path in ("/api/admin/approve", "/api/admin/reject"):
                if not paywall.is_admin(self.headers.get("X-Admin-Code")):
                    return self._send({"error": "login"}, 401)
                new_status = "approved" if self.path.endswith("approve") else "rejected"
                paywall.set_status(payload.get("id"), new_status, payload.get("reason", ""))
                who = next((r for r in paywall._read() if r.get("id") == payload.get("id")), {})
                append_activity("payment_" + new_status, f"Payment {new_status}: {str(who.get('student_name', 'Student'))[:80]}", who.get("email", ""))
                return self._send({"ok": True})
            if not self._user():
                return self._send({"error": "login"}, 401)
            if self.path == "/api/payment":
                paywall.submit(payload, self._user()["email"])
                append_activity("payment_submitted", f"Payment receipt submitted: {str(payload.get('student_name', 'Student'))[:80]}", self._user()["email"])
                return self._send({"ok": True})
        except ValueError as e:
            return self._send({"error": str(e)}, 400)
        if self.path != "/api/explain":
            return self._send({"error": "not found"}, 404)
        if not self._unlocked() and not (str(payload.get("examId")) == paywall.FREE_EXAM
                                         and str(payload.get("examNumber")) in paywall.free_numbers()):
            return self._send({"error": "locked"}, 403)

        try:
            exam_id = payload.get("examId", "2015")
            deep = load_deep(exam_id)
            result = offline_explain(payload, deep)
            body = json.dumps(result, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except Exception as e:
            self._json_error(500, str(e))

    def do_HEAD(self):
        self.send_error(405)

    def do_GET(self):
        path = unquote(self.path.split("?", 1)[0])
        if path.startswith("/data/"):
            user = self._user()
            public_paths = {"data/catalog.json", "data/cognitive_practice.json", "data/exams/2015/questions.json"}
            if not user and path[1:] not in public_paths:
                return self._send({"error": "login"}, 401)
            catalog = load_catalog()
            cfg = read_admin_config(); assignments = cfg.get("examAssignments", {})
            if path[1:] == "data/catalog.json":
                d = json.loads(json.dumps(catalog))
                visible = []
                for exam in d.get("exams", []):
                    if exam.get("source") == "Admin-created":
                        allowed = bool(user and paywall.status(user["email"]) == "approved" and user["email"] in assignments.get(exam.get("id"), []))
                        if not allowed: continue
                        exam["locked"] = False
                    else:
                        exam["locked"] = not self._unlocked() and exam.get("id") != paywall.FREE_EXAM
                    visible.append(exam)
                d["exams"] = visible
                return self._send(d)
            admin_exam = next((e for e in catalog.get("exams", []) if e.get("questionsPath") == path[1:] and e.get("storagePath")), None)
            if admin_exam:
                if not user or paywall.status(user["email"]) != "approved" or user["email"] not in assignments.get(admin_exam.get("id"), []):
                    return self._send({"error": "This exam has not been assigned to your account."}, 403)
                d = read_json_store(exam_asset_path(admin_exam, "questions"), None)
                return self._send(d) if d is not None else self._send({"error": "not found"}, 404)
            d = paywall.data_file(path[1:], self._unlocked())
            if d is None: return self._send({"error": "not found"}, 404)
            if d == "locked": return self._send({"error": "locked"}, 403)
            return self._send(d)
        if path == "/api/me":
            user = self._user()
            if not user:
                return self._send({"error": "login"}, 401)
            last = paywall.latest(user["email"]) or {}
            return self._send({**user, "status": paywall.status(user["email"]), "reason": last.get("reason", ""), "decided": last.get("decided", "")})
        if path.startswith("/api/admin/"):
            if not paywall.is_admin(self.headers.get("X-Admin-Code")):
                return self._send({"error": "login"}, 401)
            rows = paywall._read()
            if path == "/api/admin/requests":
                return self._send(rows)
            if path == "/api/admin/settings":
                cfg = read_admin_config()
                return self._send({"registrationOpen": cfg.get("registrationOpen", True), "scheduledExams": cfg.get("scheduledExams", []), "exams": load_catalog().get("exams", [])})
            if path == "/api/admin/students":
                users = auth._read()
                return self._send([{"email": email, "name": user.get("name", "Student"), "department": user.get("department", ""), "status": paywall.status(email)} for email, user in sorted(users.items())])
            if path.startswith("/api/admin/questions"):
                from urllib.parse import parse_qs, urlparse
                exam = find_exam(parse_qs(urlparse(self.path).query).get("examId", [""])[0])
                if not exam: return self._send({"error": "Select a valid exam bank."}, 404)
                qs = json.loads(exam_asset_path(exam, "questions").read_text(encoding="utf-8")).get("questions", [])
                return self._send({"total": len(qs), "questions": [{"examNumber": q.get("examNumber"), "topic": q.get("topic", ""), "text": str(q.get("text", ""))[:160], "answer": q.get("answer"), "deletable": bool(q.get("addedByAdmin") or exam.get("storagePath"))} for q in qs[-60:]][::-1]})
            if path == "/api/admin/exam-assignments":
                cfg = read_admin_config()
                return self._send(cfg.get("examAssignments", {}))
            if path == "/api/admin/stats":
                users = auth._read()
                catalog = load_catalog()
                total_questions = 0
                questions_by_exam = []
                questions_by_topic = {}
                available_exam_sets = 0
                for exam in catalog.get("exams", []):
                    qpath = exam_asset_path(exam, "questions")
                    questions = []
                    if qpath.is_file():
                        try:
                            questions = json.loads(qpath.read_text(encoding="utf-8")).get("questions", [])
                        except (OSError, json.JSONDecodeError):
                            questions = []
                    count = len(questions)
                    total_questions += count
                    if count:
                        available_exam_sets += 1
                    questions_by_exam.append({"name": exam.get("title", exam.get("id", "Exam")), "count": count})
                    for question in questions:
                        topic = str(question.get("topic") or "Uncategorized").strip() or "Uncategorized"
                        questions_by_topic[topic] = questions_by_topic.get(topic, 0) + 1
                student_emails = set(users.keys())
                pending_emails = {r.get("email", "").strip().lower() for r in rows
                                  if r.get("email") and paywall.status(r["email"]) == "pending"}
                cfg = read_admin_config()
                from datetime import datetime, timezone
                now = datetime.now(timezone.utc)
                scheduled_count = 0
                for session in cfg.get("scheduledExams", []):
                    try:
                        start = datetime.fromisoformat(session.get("startsAt", "").replace("Z", "+00:00"))
                        end = start.timestamp() + int(session.get("timeLimitHours", 3)) * 3600
                        if end >= now.timestamp(): scheduled_count += 1
                    except (ValueError, TypeError): pass
                # Department distribution uses each account's saved department; legacy accounts are labelled clearly.
                departments = {}
                for email, user in users.items():
                    department = str(user.get("department") or "Not specified")
                    departments[department] = departments.get(department, 0) + 1
                exam_results = read_json_store(RESULTS_DB, [])
                completed = [x for x in exam_results if isinstance(x, dict)]
                passed = sum(1 for x in completed if x.get("passed"))
                failed = max(0, len(completed) - passed)
                activity = read_json_store(ACTIVITY_DB, [])
                recent = sorted(activity, key=lambda x: x.get("at", 0), reverse=True)[:25]
                return self._send({
                    "totalStudents": len(student_emails),
                    "studentsByDepartment": sorted([{"name": k, "count": v} for k, v in departments.items()], key=lambda x: x["count"], reverse=True),
                    "passFail": {"passed": passed, "failed": failed, "total": len(completed), "passRate": round((passed / len(completed) * 100), 1) if completed else 0, "failRate": round((failed / len(completed) * 100), 1) if completed else 0},
                    "recentActivities": recent,
                    "pendingApprovals": len(pending_emails),
                    "totalQuestions": total_questions,
                    "activeExams": scheduled_count,
                    "availableExamSets": available_exam_sets,
                    "questionsByExam": questions_by_exam,
                    "questionsByTopic": sorted(
                        [{"name": k, "count": v} for k, v in questions_by_topic.items()],
                        key=lambda x: x["count"], reverse=True
                    )
                })
            row = next((r for r in rows if path == "/api/admin/receipt/" + r["id"]), None)
            if not row:
                return self._send({"error": "not found"}, 404)
            body = (paywall.RECEIPTS / row["file_name"]).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", self.guess_type(row["file_name"]))
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        if path == "/admin":
            self.path = "/admin.html"
        if self.path == "/api/health":
            catalog = load_catalog()
            deep_counts = {e["id"]: len(load_deep(e["id"])) for e in catalog.get("exams", [])}
            body = json.dumps({
                "ok": True,
                "exams": catalog.get("exams", []),
                "deepCounts": deep_counts,
            }).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def _json_error(self, code, message):
        body = json.dumps({"error": message}).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        first = args[0] if args else ""
        if isinstance(first, str) and "/api/" in first:
            super().log_message(fmt, *args)


class PracticeHTTPServer(ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 64


def main():
    catalog = load_catalog()
    with PracticeHTTPServer(("", PORT), Handler) as httpd:
        print(f"Practice app: http://localhost:{PORT}")
        print(f"Admin page: /admin   (login: {paywall.ADMIN_EMAIL or "ADMIN_EMAIL not set"})", flush=True)
        for e in catalog.get("exams", []):
            print(f"  - {e['id']}: {e['title']} ({len(load_deep(e['id']))} deep explanations)")
        httpd.serve_forever()


if __name__ == "__main__":
    main()

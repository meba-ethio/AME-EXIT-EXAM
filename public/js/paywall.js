const TOKEN_KEY = "access_token";
const rawFetch = window.fetch.bind(window);
// A random id kept in this browser; the account is bound to the device that registered it.
function deviceId() {
  let id = "";
  try { id = localStorage.getItem("device_id") || ""; } catch (e) {}
  if (!id) { const m = document.cookie.match(/(?:^|; )device_id=([\w-]+)/); id = m ? m[1] : ""; }
  if (!id) id = (crypto.randomUUID ? crypto.randomUUID() : Array.from(crypto.getRandomValues(new Uint8Array(24)), (b) => b.toString(16).padStart(2, "0")).join("")).replace(/[^\w-]/g, "");
  try { localStorage.setItem("device_id", id); } catch (e) {}
  document.cookie = "device_id=" + id + "; max-age=63072000; path=/; SameSite=Lax";
  return id;
}
window.fetch = (url, opts = {}) => {
  const t = localStorage.getItem(TOKEN_KEY);
  return rawFetch(url, t ? { ...opts, headers: { ...opts.headers, "X-Access-Token": t, "X-Device-Id": deviceId() } } : opts).then((res) => {
    if (t && res.status === 401 && localStorage.getItem(TOKEN_KEY) === t) {
      localStorage.removeItem(TOKEN_KEY);
      alert("አካውንትዎ በሌላ መሣሪያ ተከፍቷል። እንደገና ይግቡ።");
      location.reload();
    }
    return res;
  });
};
setInterval(() => localStorage.getItem(TOKEN_KEY) && fetch("/api/me"), 30000);

// ── Payment status banner: pending / rejected / approved, refreshed every 20 s ──
let lastPay = null;
function payBanner(html, kind, action) {
  let b = document.getElementById("pay-banner");
  if (!html) return b && b.remove();
  if (!b) { b = document.createElement("div"); b.id = "pay-banner"; document.body.prepend(b); }
  b.className = "pay-banner " + kind;
  b.innerHTML = `<span>${html}</span>` + (action ? `<button type="button" class="btn primary" id="pay-act">${action}</button>` : "") + `<button type="button" class="pay-x" aria-label="Close">&times;</button>`;
  b.querySelector(".pay-x").onclick = () => { b.remove(); try { localStorage.setItem("pay_dismissed", kind + ":" + (lastPay && lastPay.decided || "")); } catch (e) {} };
  const a = b.querySelector("#pay-act"); if (a) a.onclick = () => { b.remove(); showPaywall(); };
}
function paintPayment(me) {
  const key = me.status + ":" + (me.decided || "");
  lastPay = me;
  let seen = ""; try { seen = localStorage.getItem("pay_seen") || ""; } catch (e) {}
  if (me.status === "approved") {
    if (seen !== "approved") {
      try { localStorage.setItem("pay_seen", "approved"); if (seen) sessionStorage.setItem("pay_just_approved", "1"); } catch (e) {}
      if (seen) return location.reload(); // was locked a moment ago: unlock everything right away
    }
    let first = false; try { first = sessionStorage.getItem("pay_just_approved") === "1"; sessionStorage.removeItem("pay_just_approved"); } catch (e) {}
    if (first) { payBanner("✅ ክፍያዎ ተረጋግጧል! ሁሉም ጥያቄዎች ተከፍተዋል። Payment approved — all questions unlocked.", "ok"); setTimeout(() => payBanner(""), 8000); }
    else payBanner("");
    return;
  }
  try { localStorage.setItem("pay_seen", me.status); } catch (e) {}
  if (me.status === "pending") return payBanner("⏳ ደረሰኝዎ በAdmin እየተረጋገጠ ነው። ሲጸድቅ ጥያቄዎቹ በራስ-ሰር ይከፈታሉ። Your receipt is being reviewed.", "wait");
  if (me.status === "rejected") {
    let dismissed = ""; try { dismissed = localStorage.getItem("pay_dismissed") || ""; } catch (e) {}
    if (dismissed === "rejected:" + (me.decided || "")) return;
    return payBanner("❌ የላኩት ደረሰኝ ተቀባይነት አላገኘም (ትክክል አይደለም)" + (me.reason ? " — " + me.reason : "") + "። ጥያቄዎቹ እንደተቆለፉ ናቸው። እባክዎ በትክክል ክፍያ ፈጽመው ደረሰኙን እንደገና ይላኩ (Submit)። <br><small>Your receipt was rejected. Please pay correctly and submit a valid receipt again.</small>", "bad", "ደረሰኝ እንደገና ላክ · Submit again");
  }
  payBanner("");
}
async function checkPayment() {
  if (!localStorage.getItem(TOKEN_KEY)) return;
  try { const r = await fetch("/api/me"); if (r.ok) paintPayment(await r.json()); } catch (e) {}
}

async function showPaywall() {
  if (document.getElementById("paywall")) return;
  const me0 = await (await fetch("/api/me")).json();
  const status = me0.status;
  const note = { pending: "⏳ ደረሰኝዎ በAdmin እየተረጋገጠ ነው። እባክዎ ይጠብቁ።", rejected: "❌ የላኩት ደረሰኝ ተቀባይነት አላገኘም" + (me0.reason ? " — " + me0.reason : "") + "። እባክዎ በትክክል ክፍያ ፈጽመው ደረሰኙን እንደገና ይላኩ (Submit)።", approved: "✅ ክፍያዎ ተረጋግጧል። ገጹን ያድሱ (Refresh)።" }[status] || "";
  const box = document.createElement("div");
  box.id = "paywall";
  box.innerHTML = `<div class="pw-card">
    <h2>🔒 ይህ ክፍል ተቆልፏል</h2>
    <p>ሙሉ የፈተና ጥያቄዎችን ለመክፈት 200 ETB በCBE Birr / Commercial Bank of Ethiopia ይክፈሉ።</p>
    <div class="pw-bank">Mengistu Birhan<strong>1000474209637</strong>200 ብር</div>
    <p>ከከፈሉ በኋላ ደረሰኙን ወይም Screenshot ከታች ይላኩ።</p>
    <b>${note}</b>
    <input id="pw-name" placeholder="ሙሉ ስም">
    <input id="pw-phone" placeholder="ስልክ ቁጥር" inputmode="tel">
    <input id="pw-tx" placeholder="Transaction No (ካለ)">
    <input id="pw-file" type="file" accept=".png,.jpg,.jpeg,.pdf">
    <button class="btn primary" id="pw-send">Submit Receipt</button>
    <p id="pw-msg"></p>
    <button class="btn ghost" id="pw-close">ዝጋ</button>
    <small>© 2019 E.C. Developed by Mengistu Birhan. የቅጂ መብቱ የተጠበቀ ነው።</small>
    </div>`;
  document.body.appendChild(box);
  const $ = (id) => box.querySelector("#" + id);
  $("pw-close").onclick = () => box.remove();
  if (status === "pending" || status === "approved") // nothing to submit: waiting for admin, or already unlocked
    box.querySelectorAll("#pw-name,#pw-phone,#pw-tx,#pw-file,#pw-send").forEach((el) => (el.style.display = "none"));
  $("pw-send").onclick = () => {
    const file = $("pw-file").files[0];
    if (!file || file.size > 5 * 1024 * 1024) return ($("pw-msg").textContent = "እስከ 5MB የሆነ ፋይል ይምረጡ");
    const reader = new FileReader();
    reader.onload = async () => {
      $("pw-send").disabled = true;
      try {
        const res = await fetch("/api/payment", { method: "POST", body: JSON.stringify({
          student_name: $("pw-name").value, phone: $("pw-phone").value, tx_ref: $("pw-tx").value,
          file_data: reader.result.split(",")[1] }) });
        const out = await res.json();
        if (!res.ok) throw new Error(out.error);
        $("pw-msg").textContent = "✅ ተልኳል። Admin ሲያረጋግጥ ጥያቄዎቹ በራስ-ሰር ይከፈታሉ።";
        setTimeout(() => { box.remove(); checkPayment(); }, 1500);
      } catch (e) {
        $("pw-msg").textContent = e.message;
        $("pw-send").disabled = false;
      }
    };
    reader.readAsDataURL(file);
  };
}

function showAuth(initialView = "choice") {
  const box = document.createElement("div");
  box.id = "paywall";
  document.body.appendChild(box);
  const views = {
    register: ["Student ይመዝገቡ", ["name", "email", "password"], "Register", { login: "Student Login" }],
    choice: ["Login · ይግቡ", [], "", { admin: "👤 Admin Login", login: "🎓 Student Login", register: "Student አካውንት ክፈት (Register)" }],
    login: ["Student Login", ["email", "password"], "Login", { register: "Student አካውንት ክፈት", forgot: "Forgot password?", choice: "← Back" }],
    admin: ["Admin Login", ["email", "password"], "Admin Login", { choice: "← Back" }],
    forgot: ["Forgot Password / Password ረሱ?", ["email"], "Send reset code to my email", { login: "Back to Login" }],
    reset: ["Enter email code and create a new password", ["email", "code", "password"], "Reset Password", { forgot: "Resend code", login: "Back to Login" }],
    verify: ["Verify your email / Email ያረጋግጡ", ["email", "code"], "Verify Email", { resend: "Resend verification code", login: "Back to Login" }],
    resend: ["Resend verification code", ["email"], "Resend code", { verify: "Enter verification code", login: "Back to Login" }],
  };
  const hints = { name: "ሙሉ ስም", email: "Email", password: "Password (ቢያንስ 8)", code: "6-digit verification / reset code" };
  const show = (view, message = "", email = "") => {
    const [title, fields, action, links] = views[view];
    box.innerHTML = `<form class="pw-card"><button type="button" class="pw-close" aria-label="Close">&times;</button><h2>${title}</h2>
      ${fields.map((f) => `<input name="${f}" type="${f === "email" || f === "password" ? f : "text"}" placeholder="${hints[f]}" required>`).join("")}
      ${view === "choice" ? '<p>Choose how you want to log in.</p>' : view !== "admin" ? '<p><b>Student access — ይህ ሲስተም ለ Software Engineering ተማሪዎች ብቻ ነው።</b></p>' : '<p><b>Authorized administrators only.</b></p>'}
      ${view === "register" ? '<label><input type="checkbox" name="se" value="yes" required style="width:auto"> የ Software Engineering ተማሪ ነኝ</label>' : ""}
      ${view === "forgot" ? '<p>Enter the Gmail address used during registration. A 6-digit reset code will be emailed to you and expires in 15 minutes. Check Inbox and Spam.</p>' : ""}
      ${view === "reset" ? '<p>Enter the 6-digit code sent to your email and choose a new password (at least 8 characters).</p>' : ""}
      ${view === "verify" ? '<p>Enter the 6-digit code sent to your email. The code expires in 15 minutes.</p>' : ""}
      ${action ? `<button class="btn primary">${action}</button>` : ""}<p class="pw-note"></p>
      ${view === "login" ? '<button type="button" class="btn ghost" id="auth-back-home">← Back to System Home</button>' : ''}
      ${Object.entries(links).map(([v, label]) => `<button type="button" class="btn ghost" data-view="${v}">${label}</button>`).join("")}
      <small>© 2019 E.C. Developed by Mengistu Birhan.</small></form>`;
    const form = box.querySelector("form"), note = form.querySelector(".pw-note");
    form.querySelector(".pw-close").onclick = () => box.remove();
    const backHome = form.querySelector("#auth-back-home");
    if (backHome) backHome.onclick = () => { box.remove(); document.body.classList.add("on-home"); };
    note.textContent = message;
    if (form.elements.email) form.elements.email.value = email;
    form.querySelectorAll("[data-view]").forEach((b) => (b.onclick = () => show(b.dataset.view, "", form.elements.email.value)));
    form.onsubmit = async (e) => {
      e.preventDefault();
      const body = Object.fromEntries(new FormData(form));
      if (view !== "admin") body.deviceId = deviceId();
      const endpoint = view === "admin" ? "/api/admin/login" : view === "verify" ? "/api/verify-email" : view === "resend" ? "/api/resend-verification" : "/api/" + view;
      note.textContent = "...";
      let res, out;
      try {
        res = await rawFetch(endpoint, { method: "POST", body: JSON.stringify(body) });
        out = await res.json();
      } catch (err) {
        note.classList.add("pw-error");
        return (note.textContent = "Server ጋር መገናኘት አልተቻለም። እንደገና ይሞክሩ።");
      }
      note.classList.remove("pw-error");
      if (!res.ok) { note.classList.add("pw-error"); return (note.textContent = out.error || "Error"); }
      if (view === "login" || view === "reset") localStorage.setItem("student_email", body.email);
      if (view === "forgot") return show("reset", out.message, body.email);
      if (view === "register" && out.token) { localStorage.setItem(TOKEN_KEY, out.token); location.reload(); return; }
      if (view === "register") return show("verify", out.message || "Verification code sent. Check Inbox and Spam.", body.email);
      if (view === "resend") return show("verify", out.message, body.email);
      if (view === "verify") { localStorage.setItem(TOKEN_KEY, out.token); location.reload(); return; }
      if (view === "admin") {
        sessionStorage.setItem("admin_access_token", out.token);
        location.href = "/admin";
        return;
      }
      localStorage.setItem(TOKEN_KEY, out.token);
      location.reload();
    };
  };
  show(initialView);
}
window.showAuth = showAuth;
document.addEventListener("click", (event) => {
  const authButton = event.target.closest("[data-auth-view]");
  if (authButton) { event.preventDefault(); showAuth(authButton.dataset.authView || "choice"); }
  if (event.target.closest("#btn-free-sample, #btn-free-sample-bottom, #btn-free-sample-price")) {
    event.preventDefault();
    if (typeof window.startFreeSample === "function") window.startFreeSample();
  }
});

(async () => {
  const res = await fetch("/api/me");
  if (res.status === 401) return;
  const out = document.createElement("button");
  out.className = "btn ghost";
  const me = await res.json();
  paintPayment(me);
  setInterval(checkPayment, 20000);
  out.textContent = `${me.name} · Logout`;
  const mark = document.createElement("div");
  mark.className = "watermark";
  for (let i = 0; i < 40; i++) mark.appendChild(document.createElement("span")).textContent = me.email;
  document.body.appendChild(mark);
  for (const type of ["copy", "cut", "contextmenu"])
    document.addEventListener(type, (e) => e.target.closest("input") || e.preventDefault());
  out.onclick = () => { localStorage.removeItem(TOKEN_KEY); location.reload(); };
  const authActions = document.querySelector("#screen-home .landing-auth-actions");
  if (authActions) {
    authActions.innerHTML = "";
    out.className = "btn landing-login";
    out.style.cursor = "pointer";
    authActions.appendChild(out);
  } else {
    document.querySelector("#screen-home .studio-footer").prepend(out);
  }
})();

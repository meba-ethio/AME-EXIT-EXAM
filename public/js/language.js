(() => {
  const translations = {
    "Ethiopian SE Exit Exam Practice":"የኢትዮጵያ ሶፍትዌር ኢንጂነሪንግ መውጫ ፈተና ልምምድ",
    "Exams":"ፈተናዎች", "Choose a timed exam, or practice by MoEE cognitive level in feedback mode.":"በጊዜ ገደብ ያለውን ፈተና ይምረጡ ወይም በMoEE የአስተሳሰብ ደረጃ መሠረት ይለማመዱ።",
    "Search exam…":"ፈተና ፈልግ…", "Search exams":"ፈተናዎችን ፈልግ", "Practice by Cognitive Level":"በአስተሳሰብ ደረጃ መሠረት ይለማመዱ",
    "Home":"መነሻ", "Results":"ውጤቶች", "Exam Complete":"ፈተናው ተጠናቋል", "Correct":"ትክክል", "Incorrect":"ስህተት", "Skipped":"የተዘለለ",
    "Question Panel":"የጥያቄ ፓነል", "Questions":"ጥያቄዎች", "Answered":"የተመለሰ", "Not visited":"ያልተጎበኘ", "Time Remaining":"የቀረ ጊዜ",
    "Submit Exam":"ፈተናውን አስገባ", "Flag":"ለግምገማ ምልክት አድርግ", "Review All Answers with Explanations":"ሁሉንም መልሶች ከማብራሪያ ጋር ገምግም",
    "Review Missed Only":"የተሳሳቱትን ብቻ ገምግም", "Questions You Missed":"ያመለጡዎት ጥያቄዎች", "Close":"ዝጋ", "Loading…":"በመጫን ላይ…",
    "Student Login":"የተማሪ መግቢያ", "Admin Login":"የአስተዳዳሪ መግቢያ", "Login":"ግባ", "Register":"ተመዝገብ", "Forgot password?":"የይለፍ ቃል ረሱ?",
    "Back to Login":"ወደ መግቢያ ተመለስ", "Back to System Home":"ወደ ሲስተሙ መነሻ ተመለስ", "Admin Dashboard":"የአስተዳዳሪ ዳሽቦርድ",
    "Payment review · Student access management":"የክፍያ ማረጋገጫ · የተማሪ መዳረሻ አስተዳደር", "Logout":"ውጣ", "Refresh requests":"ጥያቄዎችን አድስ",
    "Total requests":"ጠቅላላ ጥያቄዎች", "Pending":"በመጠባበቅ ላይ", "Approved":"የተፈቀደ", "Rejected":"ውድቅ የተደረገ",
    "Date":"ቀን", "Student":"ተማሪ", "Email":"ኢሜይል", "Phone":"ስልክ", "Status":"ሁኔታ", "Receipt / Action":"ደረሰኝ / እርምጃ",
    "Download receipt":"ደረሰኙን አውርድ", "Approve":"አጽድቅ", "Reject":"ውድቅ አድርግ", "No payment requests found.":"ምንም የክፍያ ጥያቄ አልተገኘም።",
    "Search student / email / transaction":"ተማሪ / ኢሜይል / ግብይት ፈልግ", "All statuses":"ሁሉም ሁኔታዎች", "Password reset assistance":"የይለፍ ቃል መቀየር እገዛ",
    "Generate reset code":"የመቀየሪያ ኮድ ፍጠር", "Total Students · ጠቅላላ ተማሪዎች":"ጠቅላላ የተመዘገቡ ተማሪዎች", "Pending Approvals · ማረጋገጫ የሚጠብቁ":"ማረጋገጫ የሚጠብቁ ተማሪዎች", "Total Questions · ጠቅላላ ጥያቄዎች":"ጠቅላላ የጥያቄዎች ብዛት", "Active / Ongoing Exams · ንቁ ፈተናዎች":"ንቁ / በሂደት ላይ ያሉ ፈተናዎች", "Registered student accounts":"የተመዘገቡ የተማሪ አካውንቶች", "Students waiting for payment approval":"የክፍያ ማረጋገጫ የሚጠብቁ ተማሪዎች", "Questions in all exam banks":"በሁሉም የፈተና ባንኮች ያሉ ጥያቄዎች", "No scheduled exam sessions configured":"የተቀጠረ የፈተና ክፍለ ጊዜ አልተዋቀረም", "Available exam banks":"ያሉ የፈተና ባንኮች", "Questions by Exam / Department":"በፈተና / ዲፓርትመንት የተከፋፈሉ ጥያቄዎች", "Questions by Subject / Topic":"በትምህርት ዓይነት / ርዕስ የተከፋፈሉ ጥያቄዎች", "Total payment requests":"ጠቅላላ የክፍያ ጥያቄዎች", "Refresh dashboard":"ዳሽቦርዱን አድስ", "Scheduling not configured":"የፈተና ቀጠሮ ማስያዣ አልተዋቀረም", "available exam banks":"ያሉ የፈተና ባንኮች", "English":"English", "አማርኛ":"አማርኛ"
  };
  const reverse = Object.fromEntries(Object.entries(translations).map(([en, am]) => [am, en]));
  const key = 'exitExamLanguage';
  let lang = localStorage.getItem(key) || 'en';
  let timer = null;
  const observer = new MutationObserver(() => schedule());
  const observe = () => document.body && observer.observe(document.body, { childList: true, subtree: true });
  // run at most once per 60ms, not once per DOM change (full-page text walk is expensive)
  const schedule = () => { if (timer) return; timer = setTimeout(() => { timer = null; if (!document.getElementById('language-toggle')) add(); else apply(); }, 60); };
  const apply = () => {
    observer.disconnect(); // our own edits must NOT re-trigger the observer (that was the infinite loop)
    try {
    document.documentElement.lang = lang === 'am' ? 'am' : 'en';
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let node; while ((node = walker.nextNode())) { const t = node.nodeValue.trim(); if (!t) continue; const dict = lang === 'am' ? translations : reverse; if (dict[t]) node.nodeValue = node.nodeValue.replace(t, dict[t]); }
    document.querySelectorAll('input[placeholder],button[aria-label],input[aria-label]').forEach(el => { const attr = el.hasAttribute('placeholder') ? 'placeholder' : 'aria-label'; const dict = lang === 'am' ? translations : reverse; if (dict[el.getAttribute(attr)]) el.setAttribute(attr, dict[el.getAttribute(attr)]); });
    const b = document.getElementById('language-toggle'); const label = lang === 'am' ? 'English' : 'አማርኛ'; if (b && b.textContent !== label) b.textContent = label;
    } finally { observe(); }
  };
  const add = () => { if (!document.getElementById('language-toggle')) { const b=document.createElement('button'); b.id='language-toggle'; b.type='button'; b.className='language-toggle'; b.onclick=()=>{lang=lang==='en'?'am':'en';localStorage.setItem(key,lang);apply();}; document.body.appendChild(b); } apply(); };
  if(document.readyState==='loading') document.addEventListener('DOMContentLoaded',add); else add();
  observe();
})();

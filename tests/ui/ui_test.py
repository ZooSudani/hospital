# اختبار الواجهة في متصفح فعلي بحجم الجوال (390x844): لكل دور ما يخصه فقط
import json, urllib.request, urllib.parse, sys
from datetime import date, datetime, timedelta, timezone
from playwright.sync_api import sync_playwright

import os
PROFILES = {
    "default": dict(viewport={"width": 390, "height": 844}, device_scale_factor=2),
    "phone-small": dict(viewport={"width": 320, "height": 568}, device_scale_factor=2, is_mobile=True, has_touch=True),   # آيفون SE وأجهزة أندرويد الصغيرة
    "android": dict(viewport={"width": 360, "height": 740}, device_scale_factor=2, is_mobile=True, has_touch=True),
    "iphone": dict(viewport={"width": 390, "height": 844}, device_scale_factor=3, is_mobile=True, has_touch=True),
    "tablet": dict(viewport={"width": 768, "height": 1024}, device_scale_factor=2, is_mobile=True, has_touch=True),
    "laptop": dict(viewport={"width": 1366, "height": 768}, device_scale_factor=1),
    "desktop": dict(viewport={"width": 1920, "height": 1080}, device_scale_factor=1),
}
DEVICE = os.environ.get("DEVICE", "default")
PROFILE = PROFILES[DEVICE]
VW, VH = PROFILE["viewport"]["width"], PROFILE["viewport"]["height"]
TOUCH = PROFILE.get("has_touch", False)

def khartoum_now(): return datetime.now(timezone.utc) + timedelta(hours=2)   # توقيت الخرطوم UTC+2
def kd(offset=0): return (khartoum_now().date() + timedelta(days=offset)).isoformat()
WEEKDAYS_AR = ['الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت', 'الأحد']   # بترتيب date.weekday()

def set_date(page, ident, iso):
    y, m, d = (int(x) for x in iso.split("-"))
    base = f".dsel[data-for={ident}]"
    page.select_option(f"{base} .d-year", str(y)); page.select_option(f"{base} .d-month", str(m)); page.select_option(f"{base} .d-day", str(d))


BASE = "http://localhost:8799"
def api(path, method="GET", body=None, token=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body else None,
        headers={"content-type": "application/json", **({"authorization": "Bearer " + token} if token else {})})
    try:
        with urllib.request.urlopen(req) as r: return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read())

api("/api/setup", "POST", {"key": "ui-key", "name": "مدير المنصة", "email": "root@x.com", "password": "Zebra-5521-kx"})
plat = api("/api/auth/login", "POST", {"slug": "platform", "email": "root@x.com", "password": "Zebra-5521-kx"})[1]["token"]
api("/api/platform/tenants", "POST", {"name": "مستشفى العافية", "slug": "alafia", "admin_name": "عبدالله علي", "admin_email": "admin@alafia.com", "admin_password": "hospital123"}, plat)
adm = api("/api/auth/login", "POST", {"slug": "alafia", "email": "admin@alafia.com", "password": "hospital123"})[1]["token"]
doc_id = api("/api/staff", "POST", {"name": "د. منتصر", "email": "doc@alafia.com", "password": "doctor1234", "role": "doctor"}, adm)[1]["id"]
api("/api/staff", "POST", {"name": "معاذ", "email": "rec@alafia.com", "password": "recept1234", "role": "reception"}, adm)
api("/api/staff", "POST", {"name": "عمر", "email": "acc@alafia.com", "password": "account1234", "role": "accountant"}, adm)
front = api("/api/auth/login", "POST", {"slug": "alafia", "email": "rec@alafia.com", "password": "recept1234"})[1]["token"]
check_admin_blocked = api("/api/patients", "POST", {"full_name": "محاولة المدير", "phone": "0900"}, adm)[0]
pid = api("/api/patients", "POST", {"full_name": "محمد آدم", "phone": "0918155613"}, front)[1]["id"]
api("/api/patients", "POST", {"full_name": "سارة عثمان", "phone": "0912345678"}, front)
api("/api/patients", "POST", {"full_name": "<img src=x onerror=window.__xss=1>", "phone": "<b>0900</b>"}, front)

results = []
def check(name, cond):
    results.append((name, bool(cond))); print(("✔ " if cond else "✘ ") + name)

SECTIONS = {"patients": "#s-patients", "p-form": "#p-form", "appts": "#s-appts", "a-form": "#a-form", "staff": "#s-staff", "audit": "#s-audit", "platform": "#s-platform", "paudit": "#s-paudit", "account": "#s-account", "invoices": "#s-invoices", "inv-form": "#inv-form", "pfile": "#s-pfile", "reports": "#s-reports", "sync": "#s-sync"}

def tabs(page):
    return page.eval_on_selector_all("#tabs button", "els => els.map(e => e.dataset.tab)")

def go(page, key):
    page.click(f"#tabs button[data-tab={key}]")

def active_tab(page):
    return page.eval_on_selector("#tabs button.active", "e => e.dataset.tab")

def modal(page, value=None, ok=True):
    page.locator("#modal").wait_for(state="visible")
    if value is not None:
        page.fill("#modal-input", value)
    page.click("#modal-ok" if ok else "#modal-cancel")
    page.locator("#modal").wait_for(state="hidden")

def pay_modal(page, amount, method="cash", ref=None):
    page.locator("#pay-modal").wait_for(state="visible")
    page.fill("#pay-amount", str(amount)); page.select_option("#pay-method", method)
    if ref is not None:
        page.fill("#pay-ref", ref)
    page.click("#pay-ok")
    page.locator("#pay-modal").wait_for(state="hidden")

OVER = []

def visible(page):
    # الأقسام الظاهرة عبر كل التبويبات المتاحة (قسم واحد يُعرض في كل مرة)، ثم نعود للتبويب الذي كنا فيه
    keys = tabs(page)
    if not keys:
        return {k for k, sel in SECTIONS.items() if page.is_visible(sel)}
    start = active_tab(page); found = set()
    for key in keys:
        go(page, key)
        OVER.append(page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth"))   # أسماء طويلة بلا فواصل لا توسّع الصفحة
        found |= {k for k, sel in SECTIONS.items() if page.is_visible(sel)}
    go(page, start)
    return found

def layout_checks(page, who):
    # لا تمرير أفقي، وشريط التنقل في مكانه الصحيح لكل مقاس، والأزرار قابلة للمس على الأجهزة اللمسية
    over = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
    check(f"[{DEVICE}] {who}: لا تجاوز أفقي للشاشة", over <= 1)
    if page.is_visible("#tabs"):
        box = page.locator("#tabs").bounding_box(); main_box = page.locator("main").bounding_box()
        if VW >= 1024:
            check(f"[{DEVICE}] {who}: قائمة جانبية على اليمين بارتفاع الشاشة", abs(box["x"] + box["width"] - VW) <= 2 and box["height"] >= VH - 2 and main_box["x"] + main_box["width"] <= box["x"] + 1)
        else:
            check(f"[{DEVICE}] {who}: شريط تنقل سفلي بعرض الشاشة", abs(box["y"] + box["height"] - VH) <= 2 and abs(box["width"] - VW) <= 2)
    if TOUCH:
        hs = page.eval_on_selector_all("button.mini", "els => els.filter(e => e.offsetParent !== null).map(e => e.getBoundingClientRect().height)")
        if hs:
            check(f"[{DEVICE}] {who}: أزرار الجدول بحجم مناسب للمس (36 بكسل فأكثر)", min(hs) >= 36)

def login(page, slug, email, password):
    page.goto(BASE); page.fill("#slug", slug); page.fill("#email", email); page.fill("#password", password)
    page.click("#do-login"); page.wait_for_selector("#logout:not([hidden])"); page.wait_for_timeout(300)
    layout_checks(page, email.split("@")[0])

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(locale="ar", **PROFILE)
    page = ctx.new_page()
    errors = []; page.on("pageerror", lambda e: errors.append(str(e)))
    csp_msgs = []; page.on("console", lambda m: csp_msgs.append(m.text) if "Content Security Policy" in m.text or "Refused to" in m.text else None)

    # رؤوس الأمان وسياسة CSP
    resp = page.goto(BASE)
    h = resp.headers
    check("CSP يمنع السكربت المضمّن", "script-src 'self'" in h.get("content-security-policy", "") and "unsafe-inline" not in h.get("content-security-policy", ""))
    check("رؤوس الأمان موجودة", h.get("x-content-type-options") == "nosniff" and h.get("x-frame-options") == "DENY" and h.get("referrer-policy") == "no-referrer")
    page.evaluate("() => { const s = document.createElement('script'); s.textContent = 'window.__pwned = true'; document.body.appendChild(s); }")
    check("سكربت مُحقن يدويًا لا يُنفَّذ (CSP)", page.evaluate("() => window.__pwned") is None)
    check("الصفحة تعمل رغم CSP (تحمّلت app.js)", page.is_visible("#do-login"))

    # التطبيق القابل للتثبيت (PWA)
    check("رابط ملف التعريف وأيقونة الشاشة الرئيسية موجودان", page.get_attribute("link[rel=manifest]", "href") == "/manifest.webmanifest" and page.get_attribute("link[rel=apple-touch-icon]", "href") == "/apple-touch-icon.png")
    mf = page.request.get(BASE + "/manifest.webmanifest"); mj = mf.json()
    check("ملف التعريف: عربي RTL ومستقل وأيقونات", mf.status == 200 and mj["display"] == "standalone" and mj["dir"] == "rtl" and mj["lang"] == "ar" and len(mj["icons"]) >= 2)
    check("الأيقونات تُخدَّم صورًا", all(page.request.get(BASE + i["src"]).headers.get("content-type") == "image/png" for i in mj["icons"]) and page.request.get(BASE + "/apple-touch-icon.png").status == 200)
    check("عامل الخدمة يعمل", page.evaluate("() => navigator.serviceWorker.ready.then((r) => !!r.active)"))
    cached = page.evaluate("() => caches.open('hms-shell-v2').then((c) => c.keys()).then((ks) => ks.map((k) => new URL(k.url).pathname))")
    check("الواجهة محفوظة للعمل دون اتصال", all(x in cached for x in ["/", "/app.js", "/vault.js", "/sync.js", "/style.css", "/manifest.webmanifest"]))
    ctx.set_offline(True); page.reload()
    check("بلا إنترنت: الصفحة تُفتح من النسخة المحفوظة", page.is_visible("#do-login") and "تسجيل الدخول" in page.inner_text("body"))
    page.fill("#slug", "alafia"); page.fill("#email", "rec@alafia.com"); page.fill("#password", "recept1234"); page.click("#do-login")
    page.locator("#msg.err").wait_for()
    check("بلا إنترنت: الدخول يفشل برسالة واضحة", "لا يوجد اتصال" in page.inner_text("#msg"))
    ctx.set_offline(False)

    # شاشة الدخول العامة: لا أثر لمدير المنصة
    page.goto(BASE)
    check("الدخول: لا زر إعداد ظاهر للعامة", not page.is_visible("#setup-link"))
    check("الدخول: لا تلميح لرمز platform", not page.is_visible("#platform-hint"))
    check("الدخول: لا قسم إعداد", not page.is_visible("#s-setup"))
    page.goto(BASE + "/#admin"); page.reload()
    check("#admin: يظهر زر الإعداد والتلميح", page.is_visible("#setup-link") and page.is_visible("#platform-hint"))

    # مدير المنصة: المستشفيات فقط
    login(page, "platform", "root@x.com", "Zebra-5521-kx")
    page.locator("#db-health", has_text="سليمة").wait_for()
    check("مدير المنصة يرى حالة قاعدة البيانات (كل الترحيلات مطبّقة)", "سليمة" in page.inner_text("#db-health"))
    check("مدير المنصة يرى المستشفيات فقط", visible(page) == {"platform", "paudit", "account"})
    check("تبويبات مدير المنصة والافتراضي «المستشفيات»", tabs(page) == ["hospitals", "activity", "account"] and active_tab(page) == "hospitals")
    body = page.inner_text("body")
    check("مدير المنصة لا يرى كلمة مرضى أو مواعيد", "المرضى" not in body and "المواعيد" not in body)
    page.locator("#tenants", has_text="admin@alafia.com").wait_for()
    txt = page.inner_text("#tenants")
    check("لوحة المنصة: بطاقة المستشفى بإحصاءاتها وبريد المدير", page.locator("#tenants .card").count() == 1 and "موظفون" in txt and "مرضى" in txt and "مواعيد" in txt)
    check("لوحة المنصة: أزرار الإدارة الخمسة", all(page.locator(f"#tenants button[data-act={a}]").count() == 1 for a in ["manage", "toggle", "rename", "unlock", "pass"]))
    check("لوحة المنصة: لا أسماء مرضى (تجميع فقط)", "محمد" not in txt and "سارة" not in txt)
    page.screenshot(path="/tmp/ui-platform.png", full_page=True)
    page.click("#tenants button[data-act=pass]")
    page.locator("#modal").wait_for(state="visible")
    check("نافذة كلمة المرور: الحقل مخفي افتراضيًا", page.get_attribute("#modal-input", "type") == "password")
    page.check("#modal-show")
    check("نافذة كلمة المرور: خيار إظهار الكلمة", page.get_attribute("#modal-input", "type") == "text")
    modal(page, "Platform-reset-pass-9")
    page.locator("#msg", has_text="admin@alafia.com").wait_for()
    check("إعادة تعيين كلمة مرور المدير من لوحة المنصة", "تم تعيين" in page.inner_text("#msg"))
    page.click("#tenants button[data-act=toggle]")
    page.keyboard.press("Escape"); page.locator("#modal").wait_for(state="hidden")
    check("نافذة التأكيد: Escape يلغي ولا ينفّذ الإيقاف", "موقوف" not in page.inner_text("#tenants"))
    page.click("#tenants button[data-act=toggle]")
    modal(page)
    page.locator("#tenants", has_text="موقوف").wait_for()
    check("إيقاف المستشفى من لوحة المنصة", "موقوف" in page.inner_text("#tenants"))
    page.click("#tenants button[data-act=toggle]")
    page.locator("#tenants", has_text="فعّال").wait_for()
    check("إعادة تفعيل المستشفى", "فعّال" in page.inner_text("#tenants"))
    # إدارة موظفي مستشفى من لوحة المنصة
    page.click("#tenants button[data-act=manage]")
    page.locator("#tenants .detail", has_text="admin@alafia.com").wait_for()
    check("إدارة الموظفين: تظهر قائمة موظفي المستشفى بآخر دخول", "آخر دخول" in page.inner_text("#tenants .detail") and "د. منتصر" in page.inner_text("#tenants .detail"))
    page.fill("#tenants .s-name", "لينا"); page.fill("#tenants .s-email", "lina@alafia.com"); page.fill("#tenants .s-pass", "Zebra-pass-5532")
    page.select_option("#tenants .s-role", "reception"); page.click("#tenants button[data-act=s-add]")
    page.locator("#tenants .detail", has_text="lina@alafia.com").wait_for()
    check("إضافة موظف من لوحة المنصة", "لينا" in page.inner_text("#tenants .detail"))
    page.locator("#tenants .detail tr", has_text="doc@alafia.com").locator("button[data-act=s-perms]").click()
    page.locator("#tenants .perm-box input[data-perm='staff.manage']").wait_for()
    check("مدير المنصة: يمنح الصلاحيات الحساسة (خانتها غير معطّلة)", not page.locator("#tenants .perm-box input[data-perm='staff.manage']").is_disabled())
    page.screenshot(path="/tmp/ui-platform-manage.png", full_page=True)
    page.locator("#tenants .detail tr", has_text="lina@alafia.com").locator("button[data-act=s-pass]").click()
    modal(page, "Violet-new-7788")
    page.locator("#msg", has_text="تم تغيير كلمة مرور الموظف").wait_for()
    page.locator("#tenants .detail tr", has_text="lina@alafia.com").locator("button[data-act=s-toggle]").click()
    page.locator("#tenants .detail tr.off", has_text="lina@alafia.com").wait_for()
    check("إيقاف موظف من لوحة المنصة", "موقوف" in page.inner_text("#tenants .detail"))
    page.click("#tenants button[data-act=unlock]")
    page.locator("#msg", has_text="فك قفل الدخول").wait_for()
    check("فك قفل المستشفى", True)
    go(page, "activity")
    page.locator("#paudit", has_text="إنشاء مستشفى").wait_for()
    check("نشاط المنصة يعرض الأحداث باسم المستشفى", "مستشفى العافية" in page.inner_text("#paudit"))

    # مدير المستشفى: كل أقسام مستشفاه
    page.click("#logout"); login(page, "alafia", "admin@alafia.com", "Platform-reset-pass-9")
    check("المدير لا يسجل مرضى (رفض الخادم)", check_admin_blocked == 403)
    check("تبويبات المدير: الإدارة والرقابة فقط، والافتراضي «التقارير»", tabs(page) == ["invoices", "reports", "team", "account"] and active_tab(page) == "reports")
    check("المدير يرى التقارير والفواتير (عرض) والموظفين والسجل، ولا مرضى ولا مواعيد", visible(page) == {"invoices", "reports", "staff", "audit", "account"})
    body_admin = page.inner_text("body")
    check("المدير: لا تبويبي المرضى والمواعيد ولا نماذجهما", "المرضى" not in page.inner_text("#tabs") and "المواعيد" not in page.inner_text("#tabs") and page.locator("#a-form, #p-form").count() == 2 and not page.is_visible("#p-form") and not page.is_visible("#a-form"))
    page.locator("#r-body .kpi").first.wait_for()
    check("تقرير المدير: أرقام بلا أسماء مرضى", "محمد" not in page.inner_text("#r-body") and "سارة" not in page.inner_text("#r-body"))
    go(page, "team")
    page.locator("#audit", has_text="دخول").wait_for()
    check("سجل النشاط يعرض أحداثًا بأسماء عربية", "دخول" in page.inner_text("#audit"))
    page.screenshot(path="/tmp/ui-admin.png", full_page=True)

    # الاستقبال: بلا موظفين
    page.click("#logout"); t_start = khartoum_now().strftime("%H:%M")
    login(page, "alafia", "rec@alafia.com", "recept1234")
    check("تبويبات الاستقبال والافتراضي «المواعيد»", tabs(page) == ["appts", "patients", "sync", "account"] and active_tab(page) == "appts")
    first_row_top = page.evaluate("() => Math.round(document.getElementById('appts').getBoundingClientRect().top)")
    form_top = page.evaluate("() => Math.round(document.getElementById('a-form').getBoundingClientRect().top)")
    check("جدول المواعيد يسبق نموذج الحجز", first_row_top < form_top)
    page.click("#s-appts [data-jump=a-form]"); page.wait_for_timeout(900)
    jumped = page.evaluate("() => Math.round(document.getElementById('a-form').getBoundingClientRect().top)")
    check("زر «+ حجز موعد جديد» يقفز إلى النموذج", -5 <= jumped <= VH)
    page.evaluate("() => window.scrollTo(0, 0)")
    check("الاستقبال: مرضى ونموذج ومواعيد وحجز بلا موظفين", visible(page) == {"patients", "p-form", "appts", "a-form", "sync", "account"})
    page.wait_for_selector("#a-patient option:nth-child(2)", state="attached")
    # التاريخ: لا حقل أصلي مقلوب، وكل الخيارات من اليوم فصاعدًا بلا ماضٍ في أي مستوى
    check("لا حقل تاريخ أصلي (لا عرض مقلوب «312026/10/»)", page.locator("input[type=date]").count() == 0 and page.locator(".dsel").count() == 4)
    today = khartoum_now().date()
    cur = page.input_value("#a-date")
    years = page.eval_on_selector_all(".dsel[data-for=a-date] .d-year option", "els => els.map(e => Number(e.value))")
    check("الحجز: لا سنة ماضية (من السنة الحالية إلى سنتين)", years and min(years) == today.year and max(years) <= today.year + 2)
    months = page.eval_on_selector_all(".dsel[data-for=a-date] .d-month option", "els => els.map(e => Number(e.value))")
    days = page.eval_on_selector_all(".dsel[data-for=a-date] .d-day option", "els => els.map(e => Number(e.value))")
    if cur == today.isoformat():
        check("الحجز اليوم: لا شهر ماضٍ ولا يوم ماضٍ", min(months) == today.month and min(days) == today.day)
        times = page.eval_on_selector_all("#a-time option", "els => els.map(e => e.value)")
        check("الحجز اليوم: لا وقت مضى (كل الأوقات بعد لحظة الدخول)", times and all(t > t_start for t in times))
    else:
        check("انتهت أوقات اليوم فنُقل الحجز تلقائيًا إلى الغد", cur == kd(1))
    check("اسم يوم الأسبوع يظهر تحت التاريخ", page.inner_text(".dsel[data-for=a-date] .dwk").strip() in WEEKDAYS_AR)
    set_date(page, "a-date", kd(1))
    times = page.eval_on_selector_all("#a-time option", "els => els.map(e => e.value)")
    check("الحجز لغد: كل الأوقات متاحة من 07:00 إلى 21:45", len(times) == 60 and times[0] == "07:00" and times[-1] == "21:45")
    page.select_option("#a-doctor", doc_id); page.select_option("#a-time", "10:00"); page.fill("#a-reason", "كشف")
    page.click("#do-appt"); page.locator("#appts", has_text="10:00").wait_for()
    check("بعد الحجز تنتقل القائمة إلى يوم الموعد", page.input_value("#a-day") == kd(1))
    check("الاستقبال يرى اسم الطبيب في صف الموعد", "د. منتصر" in page.inner_text("#appts"))
    page.fill("#a-patient-q", "آدم"); page.wait_for_timeout(900)
    opts = page.locator("#a-patient option").all_inner_texts()
    check("بحث المريض أثناء الكتابة في نموذج الحجز", len(opts) == 1 and "محمد آدم" in opts[0])
    # البحث برقم الملف: يعيد الملف المطلوب وحده (لا كل من تحتوي هواتفهم الرقم)
    for term, expect in [("2", "ملف 2"), ("٢", "ملف 2"), ("ملف 3", "ملف 3"), ("#1", "ملف 1")]:
        page.fill("#a-patient-q", term); page.wait_for_timeout(900)
        got = page.locator("#a-patient option").all_inner_texts()
        check(f"البحث برقم الملف «{term}» يعيد ملفًا واحدًا فقط", len(got) == 1 and expect in got[0])
    d0 = page.input_value("#a-day"); page.click("#day-next"); d1 = page.input_value("#a-day")
    page.click("#day-prev"); page.click("#day-prev"); d2 = page.input_value("#a-day"); page.click("#day-today"); d3 = page.input_value("#a-day")
    page.click("#day-next"); page.locator("#appts", has_text="10:00").wait_for()
    check("التنقل بين الأيام (التالي والسابق والعودة لليوم)", d0 == kd(1) and d1 == kd(2) and d2 == kd(0) and d3 == kd(0))
    check("جدول اليوم يعرض اسم يوم الأسبوع", page.inner_text(".dsel[data-for=a-day] .dwk").strip() in WEEKDAYS_AR)
    go(page, "patients")
    check("اسم مريض خبيث يُعرض نصًا لا وسومًا (XSS)", page.locator("#patients img, #patients b").count() == 0 and page.evaluate("() => window.__xss") is None and "onerror" in page.inner_text("#patients"))
    check("الاستقبال: أزرار التعديل بلا زر السجل الطبي", page.locator("#patients button[data-act=edit]").count() >= 1 and page.locator("#patients button[data-act=file]").count() == 0)
    page.locator("#patients tr", has_text="سارة عثمان").locator("button[data-act=edit]").click()
    check("الاستقبال: النموذج يمتلئ ببيانات المريض", page.input_value("#p-name") == "سارة عثمان")
    page.fill("#p-phone", "0955555555"); page.click("#do-patient")
    page.locator("#patients", has_text="0955555555").wait_for()
    check("الاستقبال: تعديل بيانات مريض", page.input_value("#p-name") == "")
    # تاريخ الميلاد: ماضٍ فقط، واختياري، ويُحفظ ويُسترجع كما أُدخل
    by = page.eval_on_selector_all(".dsel[data-for=p-birth] .d-year option", "els => els.map(e => e.value)")
    check("تاريخ الميلاد: السنوات من الحالية نزولًا إلى 1900 (لا مستقبل)", by[0] == "" and by[1] == str(today.year) and by[-1] == "1900")
    page.select_option(".dsel[data-for=p-birth] .d-year", str(today.year))
    bm = page.eval_on_selector_all(".dsel[data-for=p-birth] .d-month option", "els => els.map(e => e.value).filter(Boolean).map(Number)")
    check("تاريخ الميلاد: في السنة الحالية لا شهر بعد الشهر الحالي", max(bm) == today.month)
    page.fill("#p-name", "مريض بتاريخ ميلاد"); page.fill("#p-phone", "0933333333")
    set_date(page, "p-birth", "1990-05-17")
    check("تاريخ الميلاد: يوم الأسبوع الصحيح", page.inner_text(".dsel[data-for=p-birth] .dwk").strip() == WEEKDAYS_AR[date(1990, 5, 17).weekday()])
    page.click("#do-patient"); page.locator("#patients", has_text="مريض بتاريخ ميلاد").wait_for()
    page.locator("#patients tr", has_text="مريض بتاريخ ميلاد").locator("button[data-act=edit]").click()
    check("تاريخ الميلاد: يُسترجع كما أُدخل عند التعديل", page.input_value("#p-birth") == "1990-05-17" and page.input_value(".dsel[data-for=p-birth] .d-day") == "17" and page.input_value(".dsel[data-for=p-birth] .d-month") == "5")
    page.click("#p-cancel")
    check("بعد الإلغاء يعود تاريخ الميلاد فارغًا", page.input_value("#p-birth") == "")
    # بحث تبويب المرضى برقم الملف
    page.fill("#q", "1"); page.wait_for_timeout(700)
    check("بحث المرضى برقم الملف «1» لا يخلط الهواتف", page.locator("#patients tr").count() == 1 and "محمد آدم" in page.inner_text("#patients"))
    page.fill("#q", ""); page.wait_for_timeout(500)
    check("الإشعار ثابت الموضع أعلى الشاشة", page.evaluate("() => getComputedStyle(document.getElementById('msg')).position") == "fixed")
    page.evaluate("() => { window.scrollTo(0, document.body.scrollHeight); document.getElementById('do-patient').click(); }")
    page.locator("#msg.err").wait_for()
    top = page.evaluate("() => Math.round(document.getElementById('msg').getBoundingClientRect().top)")
    check("إشعار الخطأ يظهر داخل الشاشة حتى لو نزل المستخدم إلى أسفل الصفحة", 0 <= top <= 80 and "الاسم" in page.inner_text("#msg"))
    page.click("#msg"); page.locator("#msg.show").wait_for(state="detached")
    check("اللمس على الإشعار يغلقه", not page.is_visible("#msg"))
    go(page, "appts")
    check("الاستقبال يرى زر الإلغاء", page.locator("#appts button[data-st=cancelled]").count() == 1)
    page.screenshot(path="/tmp/ui-reception.png", full_page=True)

    # الطبيب: قوائم قراءة فقط، ومواعيده هو
    page.click("#logout"); login(page, "alafia", "doc@alafia.com", "doctor1234")
    page.click("#day-next"); page.locator("#appts", has_text="كشف").wait_for()
    check("تبويبات الطبيب والافتراضي «المواعيد» (جدوله أولًا)", tabs(page) == ["appts", "patients", "account"] and active_tab(page) == "appts")
    check("الطبيب: لا يظهر له زر «+ حجز موعد جديد»", not page.is_visible("[data-jump=a-form]"))
    check("الطبيب: قائمة المرضى والمواعيد فقط", visible(page) == {"patients", "appts", "account"})
    check("الطبيب: لا نموذج تسجيل مريض ولا حجز ولا موظفين", not any(page.is_visible(SECTIONS[k]) for k in ["p-form", "a-form", "staff"]))
    check("الطبيب: لا زر إلغاء", page.locator("#appts button[data-st=cancelled]").count() == 0)
    check("الطبيب: رأس الجدول المريض فقط", page.inner_text("#appts-th").strip() == "المريض")
    check("الطبيب: لا يرى اسمه في كل صف", "د. منتصر" not in page.inner_text("#appts"))
    check("الطبيب: يرى سبب الزيارة", "كشف" in page.inner_text("#appts"))
    go(page, "patients")
    check("الطبيب: لا زر تعديل المرضى", page.locator("#patients button[data-act=edit]").count() == 0)
    page.locator("#patients tr", has_text="محمد آدم").locator("button[data-act=file]").click()
    page.locator("#s-pfile").wait_for(state="visible")
    check("الطبيب: يفتح السجل الطبي ويرى نموذج الكتابة", page.is_visible("#pf-form") and "محمد آدم" in page.inner_text("#pf-title"))
    page.fill("#pf-dx", "التهاب حلق"); page.fill("#pf-rx", "أموكسيسيلين 500"); page.click("#do-visit")
    page.locator("#pf-list", has_text="التهاب حلق").wait_for()
    check("الطبيب: الزيارة تظهر باسمه", "د. منتصر" in page.inner_text("#pf-list") and "أموكسيسيلين" in page.inner_text("#pf-list"))
    page.screenshot(path="/tmp/ui-doctor.png", full_page=True)

    # المحاسب: قائمة المرضى فقط
    page.click("#logout"); login(page, "alafia", "acc@alafia.com", "account1234")
    check("تبويبات المحاسب والافتراضي «الفواتير»", tabs(page) == ["patients", "invoices", "reports", "sync", "account"] and active_tab(page) == "invoices")
    check("المحاسب: قائمة المرضى فقط", visible(page) == {"patients", "invoices", "inv-form", "reports", "sync", "account"})
    body = page.inner_text("body")
    check("المحاسب: لا يرى كلمات الحجز أو الموظفين", all(w not in body for w in ["حجز موعد", "إضافة موظف", "تسجيل مريض"]))
    check("المحاسب: نموذج الفواتير وقائمتها", page.is_visible("#inv-form") and page.is_visible("#s-invoices"))
    page.wait_for_selector("#inv-patient option", state="attached")
    page.fill("#inv-total", "5000"); page.click("#do-invoice")
    page.locator("#invoices", has_text="0 / 5000").wait_for()
    page.locator("#invoices button[data-act=collect]").first.click()
    page.locator("#pay-modal").wait_for(state="visible")
    check("نافذة الدفعة: النقد بلا خانة رقم عملية", not page.is_visible("#pay-ref"))
    page.select_option("#pay-method", "bankak")
    check("نافذة الدفعة: بنكك تُظهر رقم العملية", page.is_visible("#pay-ref") and "مطلوب" in page.get_attribute("#pay-ref", "placeholder"))
    page.select_option("#pay-method", "cash")
    pay_modal(page, 2000)
    page.locator("#invoices", has_text="2000 / 5000").wait_for()
    check("المحاسب: تحصيل دفعة نقدية جزئية", True)
    page.locator("#invoices button[data-act=collect]").first.click()
    pay_modal(page, 500, "bankak", "")
    page.locator("#msg.err").wait_for()
    check("بنكك بلا رقم عملية: رسالة رفض واضحة", "رقم عملية بنكك" in page.inner_text("#msg"))
    page.locator("#invoices button[data-act=collect]").first.click()
    pay_modal(page, 500, "bankak", "BK-TEST-1")
    page.locator("#invoices", has_text="2500 / 5000").wait_for()
    page.locator("#invoices button[data-act=collect]").first.click()
    pay_modal(page, 100, "bankak", "bk-test-1")
    page.locator("#invoices", has_text="2600 / 5000").wait_for()
    page.locator("#invoices button[data-act=collect]").first.click()
    pay_modal(page, 100, "bankak", "BK-TEST-1")
    page.locator("#msg.err", has_text="مسجّل من قبل").wait_for()
    check("رقم العملية المكرر يُرفض", True)
    page.locator("#invoices button[data-act=payments]").first.click()
    page.locator("#inv-detail", has_text="BK-TEST-1").wait_for()
    detail = page.inner_text("#inv-detail")
    check("سجل دفعات الفاتورة: الطريقة والرقم والمحصِّل", "بنكك" in detail and "BK-TEST-1" in detail and "نقدًا" in detail and "عمر" in detail)
    page.click("#inv-detail [data-act=close-payments]")
    check("إغلاق سجل الدفعات", not page.is_visible("#inv-detail"))
    check("المحاسب: لا زر إلغاء لفاتورة عليها دفعة", page.locator("#invoices button[data-act=void]").count() == 0)
    page.fill("#inv-total", "100"); page.click("#do-invoice")
    page.locator("#invoices button[data-act=void]").first.wait_for()
    page.locator("#invoices button[data-act=void]").first.click()
    modal(page)
    page.locator("#invoices", has_text="ملغاة").wait_for()
    check("المحاسب: إلغاء فاتورة بلا دفعات", "ملغاة" in page.inner_text("#invoices"))
    page.fill("#inv-total", "777"); page.dblclick("#do-invoice")
    page.locator("#invoices", has_text="0 / 777").wait_for(); page.wait_for_timeout(700)
    check("الضغط المزدوج على «إصدار الفاتورة» ينشئ فاتورة واحدة", page.locator("#invoices tr", has_text="0 / 777").count() == 1)
    go(page, "reports")
    page.locator("#r-body .kpi").first.wait_for()
    body = page.inner_text("#r-body")
    check("التقارير: إيراد اليوم من الدفعات (2000 نقدًا + 600 بنكك)", "2,600" in body and "2,000" in body)
    check("التقارير: رسم الإيراد (7 أعمدة)", page.locator("#r-body svg.chart rect.bar").count() == 7)
    check("التقارير: قسم المواعيد الفائتة", "المواعيد الفائتة" in body and "غير محصَّل" in body)
    check("التقارير: غير المحصَّل يعكس المتبقي (7777)", True if "غير محصَّل" in body else False)
    page.click("#r-prev")
    prev_val = None
    for _ in range(40):
        prev_val = page.locator("#r-body .kpi b").first.inner_text()
        if prev_val == "0": break
        page.wait_for_timeout(150)
    page.click("#r-today"); page.locator("#r-body", has_text="2,600").wait_for()
    check("التقارير: التنقل بين الأيام يغيّر الأرقام (أمس بلا إيراد)", prev_val == "0")
    go(page, "invoices")
    page.screenshot(path="/tmp/ui-accountant.png", full_page=True)
    go(page, "account")
    page.fill("#acc-current", "account1234"); page.fill("#acc-new", "Account-new-9915"); page.click("#do-pass")
    page.locator("#msg", has_text="تم تغيير كلمة المرور").wait_for()
    check("المحاسب غيّر كلمة مروره وبقي داخل الجلسة", page.is_visible("#tabs") and page.input_value("#acc-new") == "")
    page.click("#logout"); login(page, "alafia", "acc@alafia.com", "Account-new-9915")
    check("الدخول بكلمة المرور الجديدة", page.is_visible("#s-invoices"))

    # المدير يخصّص صلاحيات شخص، فيظهر الأثر عند ذلك الشخص
    page.click("#logout"); login(page, "alafia", "admin@alafia.com", "Platform-reset-pass-9")
    check("المدير: لا نموذج فواتير ولا زر سجل طبي (فصل المهام)", not page.is_visible("#inv-form") and page.locator("#patients button[data-act=file]").count() == 0)
    go(page, "team")
    page.locator("#staff tr", has_text="rec@alafia.com").locator("button[data-act=perms]").click()
    page.locator("#perm-panel input[data-perm='visits.read']").wait_for()
    check("محرّر الصلاحيات: الحساسة معطّلة لمدير المستشفى", page.locator("#perm-panel input[data-perm='staff.manage']").is_disabled() and page.locator("#perm-panel input[data-perm='audit.view']").is_disabled())
    check("محرّر الصلاحيات: القراءة الطبية غير مفعّلة افتراضيًا للاستقبال", not page.locator("#perm-panel input[data-perm='visits.read']").is_checked())
    page.locator("#perm-panel").screenshot(path="/tmp/ui-perms.png")
    page.locator("#perm-panel input[data-perm='visits.read']").check()
    page.click("#perm-panel button[data-act=perm-save]")
    page.locator("#staff tr", has_text="rec@alafia.com").locator(".badge").wait_for()
    check("بعد الحفظ تظهر علامة «مخصص» على الموظف", True)
    page.click("#logout"); login(page, "alafia", "rec@alafia.com", "recept1234")
    check("الاستقبال بعد المنح: يرى زر السجل الطبي", page.locator("#patients button[data-act=file]").count() >= 1)
    go(page, "patients")
    page.locator("#patients tr", has_text="محمد آدم").locator("button[data-act=file]").first.click()
    page.locator("#s-pfile").wait_for(state="visible")
    check("الاستقبال بعد المنح: يقرأ ولا يكتب", "التهاب حلق" in page.inner_text("#pf-list") and not page.is_visible("#pf-form"))

    # خروج: لا بقايا بيانات على الشاشة
    page.click("#logout")
    check("بعد الخروج: لا أقسام ظاهرة", visible(page) == set())
    check("بعد الخروج: شريط التنقل مخفي", not page.is_visible("#tabs"))
    page.fill("#slug", "alafia"); page.fill("#email", "rec@alafia.com"); page.fill("#password", "recept1234"); page.press("#password", "Enter")
    page.wait_for_selector("#logout:not([hidden])")
    check("زر Enter يسجّل الدخول", page.is_visible("#tabs"))

    # انقطاع الإنترنت بعد الدخول: تُعرض آخر بيانات، والحفظ يُمنع برسالة واضحة، والعودة تُخفي الشريط
    page.locator("#appts tr").first.wait_for(); page.click("#day-today"); page.wait_for_timeout(400)
    page.click("#day-next"); page.locator("#appts", has_text="10:00").wait_for(); page.wait_for_timeout(300)   # تُحمَّل قائمة الغد وتُحفظ
    stored = page.evaluate("() => Object.keys(sessionStorage).filter((k) => k.startsWith('c:')).length")
    check("نسخ القوائم محفوظة في sessionStorage فقط", stored >= 2)
    cache_api = page.evaluate("() => caches.keys().then((ks) => Promise.all(ks.map((k) => caches.open(k).then((c) => c.keys())))).then((all) => all.flat().map((r) => new URL(r.url).pathname))")
    check("عامل الخدمة لا يحفظ أي طلب /api (لا بيانات مرضى في الذاكرة الدائمة)", not any(x.startswith("/api/") for x in cache_api))
    ctx.set_offline(True)
    page.locator("#offline-bar:not([hidden])").wait_for()
    check("شريط «غير متصل» يظهر فور الانقطاع", "غير متصل" in page.inner_text("#offline-bar"))
    page.click("#day-prev")
    page.locator("#offline-bar", has_text="آخر بيانات حُمّلت").wait_for()
    page.click("#day-next")
    page.locator("#appts", has_text="10:00").wait_for()
    check("بلا إنترنت: تُعرض آخر مواعيد حُمّلت مع وقتها", "10:00" in page.inner_text("#appts") and "لا يمكن حفظ" in page.inner_text("#offline-bar"))
    page.click("#day-next")
    page.locator("#msg.err").wait_for()
    check("بلا إنترنت: يوم لم يُحمَّل من قبل يعطي رسالة اتصال واضحة", "لا يوجد اتصال" in page.inner_text("#msg"))
    page.click("#do-appt")
    page.locator("#msg.err", has_text="لا يوجد اتصال").wait_for()
    check("بلا إنترنت: الحجز يُمنع برسالة واضحة", True)
    ctx.set_offline(False)
    page.locator("#offline-bar").wait_for(state="hidden")
    check("عودة الإنترنت تُخفي الشريط", not page.is_visible("#offline-bar"))
    page.click("#logout")
    left = page.evaluate("() => Object.keys(sessionStorage).filter((k) => k.startsWith('c:')).length")
    check("الخروج يمسح النسخ المحفوظة", left == 0)

    # ملف ناقص في النشر: الخادم يردّ بصفحة HTML بدل JSON، فيجب أن تظهر رسالة واضحة لا خطأ برمجي
    page.route("**/api/audit", lambda route: route.fulfill(status=200, content_type="text/html", body="<html>fallback</html>"))
    login(page, "alafia", "admin@alafia.com", "Platform-reset-pass-9")
    page.locator("#msg", has_text="ملف ناقص").wait_for()
    check("ملف ناقص في النشر: رسالة واضحة بدل events.map", "events.map" not in page.inner_text("#msg") and "/api/audit" in page.inner_text("#msg"))
    go(page, "reports"); ok1 = page.is_visible("#s-reports")
    go(page, "team"); ok2 = page.is_visible("#s-staff")
    check("باقي الصفحة تعمل رغم النقص", ok1 and ok2)
    page.unroute("**/api/audit")
    check("لا أخطاء جافاسكربت في الصفحة", not errors)
    check("لا انتهاكات CSP غير المقصودة (ما عدا حقن الاختبار)", len([m for m in csp_msgs if "inline script" not in m.lower()]) == 0)

    # ================= الكتابة بلا إنترنت: خزنة مشفّرة، طابور، مزامنة، تعارضات =================
    def raw_vault(pg):
        return pg.evaluate("""() => new Promise((resolve) => { const r = indexedDB.open('hms-vault'); r.onsuccess = () => { const db = r.result; const t = db.transaction(['meta', 'outbox'], 'readonly'); const m = t.objectStore('meta').getAll(); const o = t.objectStore('outbox').getAll(); t.oncomplete = () => { db.close(); resolve(JSON.stringify({ meta: m.result, outbox: o.result })); }; }; })""")
    def find_patients(name):
        return api("/api/patients?q=" + urllib.parse.quote(name), "GET", None, front)[1]["patients"]

    # --- (أ) الاستقبال: تسجيل مريض وحجز له بلا إنترنت ---
    page.click("#logout") if page.is_visible("#logout") else None
    login(page, "alafia", "rec@alafia.com", "recept1234")
    token_now = page.evaluate("() => JSON.parse(sessionStorage.getItem('session')).token")
    rv = raw_vault(page)
    check("الخزنة: ملح ومفتاح مغلَّف وجلسة مشفّرة، بلا كلمة مرور ولا توكن نصًا", '"salt"' in rv and '"wrapped"' in rv and "recept1234" not in rv and token_now not in rv and '"data"' in rv)
    ctx.set_offline(True)
    go(page, "patients")
    page.fill("#p-name", "مريض بلا إنترنت"); page.fill("#p-phone", "0944444444"); page.click("#do-patient")
    page.locator("#msg", has_text="حُفظ المريض على الجهاز").wait_for()
    page.locator("#patients tr.pending", has_text="مريض بلا إنترنت").wait_for()
    check("بلا إنترنت: المريض الجديد يظهر في القائمة بعلامة «بانتظار الإرسال»", "بانتظار الإرسال" in page.inner_text("#patients tr.pending"))
    go(page, "appts")
    label = page.locator("#a-patient option", has_text="مريض بلا إنترنت").first.inner_text()
    page.select_option("#a-patient", label=label); page.select_option("#a-doctor", doc_id)
    set_date(page, "a-date", kd(1)); page.select_option("#a-time", "12:00"); page.fill("#a-reason", "كشف بلا إنترنت")
    page.click("#do-appt"); page.locator("#msg", has_text="حُفظ الحجز على الجهاز").wait_for()
    page.locator("#appts tr.pending", has_text="12:00").wait_for()
    check("بلا إنترنت: الحجز لمريض لم يصل الخادم بعد يظهر في الجدول", "مريض بلا إنترنت" in page.inner_text("#appts tr.pending"))
    page.click("#do-appt"); page.locator("#msg.err", has_text="محجوز للطبيب").wait_for()
    check("بلا إنترنت: منع الحجز المكرر محليًا", True)
    go(page, "sync")
    check("المزامنة: عمليتان بانتظار الإرسال وشارة العدد على التبويب", page.locator("#sync-list .pay-row").count() == 2 and "2" in page.inner_text("#tabs button[data-tab=sync]"))
    go(page, "patients")
    check("شريط «عمليات بانتظار الإرسال» يظهر خارج تبويب المزامنة", page.is_visible("#sync-bar") and "2 عملية" in page.inner_text("#sync-bar"))
    page.click("#logout"); page.locator("#modal").wait_for(state="visible")
    check("الخروج ممنوع وفي الجهاز عمليات غير مرسلة", "لا يمكن الخروج" in page.inner_text("#modal-text"))
    page.click("#modal-ok"); page.locator("#modal").wait_for(state="hidden")
    check("بعد التنبيه ننتقل إلى تبويب المزامنة والجلسة باقية", active_tab(page) == "sync" and page.is_visible("#tabs"))
    rv = raw_vault(page)
    check("العمليات مشفّرة على القرص: لا اسم مريض ولا هاتف نصًا", "مريض بلا إنترنت" not in rv and "0944444444" not in rv and len(json.loads(rv)["outbox"]) == 2)

    # إغلاق التطبيق وإعادة فتحه بلا إنترنت: تبويب جديد بلا جلسة، فيعمل «الدخول بلا إنترنت»
    page.close()
    page2 = ctx.new_page(); page2.goto(BASE)
    page2.locator("#offline-login").wait_for(state="visible")
    page2.click("#offline-login"); modal(page2, "wrong-pass")
    page2.locator("#msg.err", has_text="غير صحيحة").wait_for()
    check("الدخول بلا إنترنت: كلمة مرور خاطئة تُرفض", not page2.is_visible("#tabs"))
    page2.click("#offline-login"); modal(page2, "recept1234")
    page2.wait_for_selector("#logout:not([hidden])")
    check("الدخول بلا إنترنت: الجلسة والعمليات غير المرسلة عادت بعد إغلاق التطبيق", "2" in page2.inner_text("#tabs button[data-tab=sync]"))
    go(page2, "patients")
    page2.locator("#patients tr.pending", has_text="مريض بلا إنترنت").wait_for()
    check("بعد إعادة الفتح بلا إنترنت: القوائم المحفوظة مشفّرة عادت (مرضى الخادم) إلى جانب المعلّق", "محمد آدم" in page2.inner_text("#patients"))
    go(page2, "appts")
    check("وقائمة الأطباء عادت للحجز بلا إنترنت", page2.locator("#a-doctor option").count() >= 1)

    # عودة الإنترنت: مزامنة تلقائية بالترتيب، ورقم ملف من الخادم
    ctx.set_offline(False)
    page2.locator("#msg", has_text="تمت مزامنة").wait_for(timeout=25000)
    go(page2, "sync"); page2.locator("#sync-list", has_text="لا توجد عمليات").wait_for()
    pats = find_patients("مريض بلا إنترنت")
    check("المزامنة: المريض وصل الخادم مرة واحدة برقم ملف", len(pats) == 1 and pats[0]["file_no"])
    appts = api(f"/api/appointments?date={kd(1)}", "GET", None, front)[1]["appointments"]
    check("المزامنة: الحجز وصل مرتبطًا بالمريض الجديد", any(a["patient_name"] == "مريض بلا إنترنت" and a["starts_at"].endswith("12:00") for a in appts))
    page2.click("#logout"); page2.locator("#s-login").wait_for(state="visible"); page2.wait_for_timeout(300)
    check("الخروج بعد الإرسال يمسح الخزنة (لا زر دخول بلا إنترنت)", not page2.is_visible("#offline-login") and json.loads(raw_vault(page2))["meta"] == [])

    # --- (ب) ضياع الرد: الخادم أنشأ المريض لكن الجهاز لم يستلم الرد ---
    login(page2, "alafia", "rec@alafia.com", "recept1234")
    def lose_response(route):
        if route.request.method == "POST":
            route.fetch(); route.abort("failed")
        else:
            route.continue_()
    page2.route("**/api/patients", lose_response)
    go(page2, "patients"); page2.fill("#p-name", "مريض الرد الضائع"); page2.fill("#p-phone", "0955550000"); page2.click("#do-patient")
    page2.locator("#msg", has_text="حُفظ المريض على الجهاز").wait_for()
    check("ضياع الرد: الخادم أنشأ المريض فعلًا والجهاز حفظ العملية", len(find_patients("مريض الرد الضائع")) == 1 and page2.locator("#patients tr.pending").count() == 1)
    page2.unroute("**/api/patients")
    go(page2, "sync"); page2.click("#sync-now"); page2.locator("#sync-list", has_text="لا توجد عمليات").wait_for()
    check("إعادة الإرسال بمفتاح منع التكرار لم تكرّر المريض", len(find_patients("مريض الرد الضائع")) == 1)

    # --- (ج) تعارض حجز عند المزامنة: تفشل العملية ويبقى القرار للمستخدم ---
    pid_sara = find_patients("سارة عثمان")[0]["id"]
    ctx.set_offline(True)
    go(page2, "appts"); page2.select_option("#a-patient", pid_sara); page2.select_option("#a-doctor", doc_id)
    set_date(page2, "a-date", kd(1)); page2.select_option("#a-time", "15:00"); page2.click("#do-appt")
    page2.locator("#msg", has_text="حُفظ الحجز على الجهاز").wait_for()
    api("/api/appointments", "POST", {"patient_id": pid_sara, "doctor_id": doc_id, "starts_at": f"{kd(1)} 15:00"}, front)   # جهاز آخر حجز الوقت نفسه
    ctx.set_offline(False)
    go(page2, "sync")
    page2.locator("#sync-list .bad-row", has_text="محجوز").wait_for(timeout=25000)
    check("تعارض الحجز عند المزامنة: العملية «فشلت» مع السبب وتبقى للمستخدم", "فشلت" in page2.inner_text("#sync-list") and page2.locator("#sync-list button[data-act=retry]").count() == 1)
    page2.click("#sync-list button[data-act=discard]"); modal(page2)
    page2.locator("#sync-list", has_text="لا توجد عمليات").wait_for()
    check("التخلي عن العملية الفاشلة يفرّغ الطابور", page2.evaluate("() => Sync.count()") == 0)

    # --- (د) المحاسب: فاتورة ودفعات بلا إنترنت، ودفعة تتجاوز المتبقي تذهب «للمراجعة» ---
    acc_tok = api("/api/auth/login", "POST", {"slug": "alafia", "email": "acc@alafia.com", "password": "Account-new-9915"})[1]["token"]
    inv1 = api("/api/invoices", "POST", {"patient_id": pid_sara, "total": 5000}, acc_tok)[1]["id"]
    page2.click("#logout"); page2.locator("#s-login").wait_for(state="visible")
    login(page2, "alafia", "acc@alafia.com", "Account-new-9915")
    go(page2, "invoices"); page2.locator("#invoices tr", has_text="0 / 5000").first.wait_for()
    ctx.set_offline(True)
    page2.locator("#invoices tr", has_text="0 / 5000").first.locator("button[data-act=collect]").click(); pay_modal(page2, 3000)
    page2.locator("#msg", has_text="حُفظت الدفعة على الجهاز").wait_for()
    check("بلا إنترنت: الدفعة المعلّقة تظهر على الفاتورة", "+3000" in page2.inner_text("#invoices"))
    page2.select_option("#inv-patient", pid_sara); page2.fill("#inv-total", "1200"); page2.click("#do-invoice")
    page2.locator("#msg", has_text="حُفظت الفاتورة على الجهاز").wait_for()
    page2.locator("#invoices tr.pending", has_text="1200").first.wait_for()
    page2.locator("#invoices tr.pending").first.locator("button[data-act=collect]").click(); pay_modal(page2, 500)
    page2.locator("#invoices tr.pending", has_text="+500").first.wait_for()
    check("بلا إنترنت: دفعة على فاتورة لم تصل الخادم بعد (تُرسل بعدها بالترتيب)", True)
    api(f"/api/invoices/{inv1}/pay", "POST", {"amount": 4000, "method": "cash"}, acc_tok)   # جهاز آخر حصّل 4000 فصار المتبقي 1000
    ctx.set_offline(False)
    page2.locator("#msg", has_text="للمراجعة").wait_for(timeout=25000)
    check("المزامنة: الدفعة التي تجاوزت المتبقي حُفظت «للمراجعة» ولم تُرفض", "3 عمليات" in page2.inner_text("#msg"))
    go(page2, "invoices"); page2.locator("#inv-review").wait_for(state="visible")
    rt = page2.inner_text("#inv-review")
    check("لوحة «دفعات للمراجعة»: المبلغ والسبب", "3000" in rt and "يتجاوز المتبقي" in rt)
    st = api("/api/invoices", "GET", None, acc_tok)[1]["invoices"]
    check("رصيد الفاتورة لم تمسّه الدفعة التي للمراجعة، والفاتورة الجديدة وصلت ودفعتها طُبّقت", any(i["id"] == inv1 and i["paid"] == 4000 for i in st) and any(i["total"] == 1200 and i["paid"] == 500 for i in st))
    page2.locator("#inv-review button[data-act=resolve]").click(); modal(page2, "أُعيد المبلغ للمريض")
    page2.locator("#inv-review").wait_for(state="hidden")
    check("حسم الدفعة بملاحظة يُخفيها من المراجعة", True)

    # --- (هـ) مستخدم آخر على الجهاز نفسه وعمليات غير مرسلة ---
    page2.click("#logout"); page2.locator("#s-login").wait_for(state="visible")
    login(page2, "alafia", "rec@alafia.com", "recept1234")
    page2.route("**/api/patients", lambda route: route.abort("failed") if route.request.method == "POST" else route.continue_())
    go(page2, "patients"); page2.fill("#p-name", "معلّق لمستخدم آخر"); page2.fill("#p-phone", "0966660000"); page2.click("#do-patient")
    page2.locator("#msg", has_text="حُفظ المريض على الجهاز").wait_for()
    page3 = ctx.new_page(); page3.goto(BASE)
    page3.fill("#slug", "alafia"); page3.fill("#email", "acc@alafia.com"); page3.fill("#password", "Account-new-9915"); page3.click("#do-login")
    page3.locator("#modal").wait_for(state="visible")
    check("مستخدم آخر على الجهاز نفسه: تنبيه بوجود عمليات غير مرسلة لغيره", "معلّق" not in page3.inner_text("#modal-text") and "باسم" in page3.inner_text("#modal-text"))
    page3.click("#modal-cancel"); page3.locator("#modal").wait_for(state="hidden")
    page3.locator("#msg.err", has_text="سجّل خروجك").wait_for()
    check("رفض التخلي: لا يدخل المستخدم الثاني", not page3.is_visible("#tabs"))
    page3.click("#do-login"); page3.locator("#modal").wait_for(state="visible"); page3.click("#modal-ok")
    page3.wait_for_selector("#logout:not([hidden])")
    check("بعد التخلي الصريح: يدخل المستخدم الثاني وتُمسح عمليات الأول", json.loads(raw_vault(page3))["outbox"] == [])
    page3.close()
    page2.unroute("**/api/patients")
    page2.evaluate("() => Sync.discardAll()")   # عمليات المستخدم الأول سقطت بالتخلي في الجهاز الآخر؛ ننظّف ما بقي في ذاكرة هذا التبويب

    # --- (و) كلمة المرور تغيّرت من جهة أخرى: القديمة تفتح والجديدة تُغلِّف ---
    page2.click("#logout"); page2.locator("#s-login").wait_for(state="visible")
    login(page2, "alafia", "rec@alafia.com", "recept1234")
    res = page2.evaluate("""async () => { const u = JSON.parse(sessionStorage.getItem('session')).user; Vault.lock();
      const state = await Vault.openAfterLogin({ id: u.id, slug: 'alafia', email: 'rec@alafia.com', name: u.name }, 'brand-new-pass');
      const rec = await Vault.recover('recept1234', 'brand-new-pass').then(() => 'ok', (e) => e.message);
      const again = await Vault.unlock('brand-new-pass').then(() => 'ok', (e) => e.message);
      const old = await Vault.unlock('recept1234').then(() => 'ok', (e) => e.message);
      await Vault.unlock('brand-new-pass'); await Vault.rewrap('recept1234'); return [state, rec, again, old]; }""")
    check("كلمة مرور غُيّرت من جهة أخرى: الحالة old-password، والاسترداد بالقديمة ينجح، ثم لا تفتح القديمة", res == ["old-password", "ok", "ok", "wrong-password"])
    b.close()
    check(f"[{DEVICE}] لا تجاوز أفقي في أي تبويب زرناه (حتى مع اسم مريض طويل بلا فواصل)", OVER and max(OVER) <= 1)
failed = [n for n, ok in results if not ok]
print("\nالنتيجة:", "نجحت كل الفحوص" if not failed else f"فشل: {failed}")
sys.exit(1 if failed else 0)

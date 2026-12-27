#!/usr/bin/env python3
"""Standalone Playwright UI acceptance harness (optional; NOT collected by pytest).

Covers the Phase-2 admin UI against a real web + agent + MediaMTX + ffmpeg stack:
login/avatar/nav, scan auto UI, Settings groups + advanced collapse, resumable
Upload (pause, reload-resume, ingest, Open in Videos), Users roles, self-password,
Audit, expired-session redirect, Chinese locale sweep, mobile 375px checks,
logout revocation and login throttling.  Expects the fixture created by
scripts/ui-e2e.sh (see tests/ui/README.md); run it with `make ui-e2e`.

Required env:
  UI_BASE_URL, UI_ADMIN_PASSWORD, UI_NEW_PASSWORD, UI_VIEWER_PASSWORD,
  UI_UPLOAD_FILE, UI_UPLOAD_NAME
Optional env:
  UI_ARTIFACT_DIR  screenshot directory (default: a fresh temp directory)
Exit codes: 0 pass, 1 UI failures, 2 missing env/Playwright.
"""
import json, os, re, sys, tempfile, time

try:
    from playwright.sync_api import sync_playwright
except Exception as exc:  # ImportError or broken install
    sys.stderr.write(
        "ERROR: Python Playwright is not importable (%s). Install with "
        "'pip install playwright && playwright install chromium' or set UI_PYTHON.\n" % (exc,)
    )
    sys.exit(2)


def _need(name):
    value = os.environ.get(name)
    if not value:
        sys.stderr.write(
            "ERROR: missing required environment variable %s (see tests/ui/README.md; "
            "run via 'make ui-e2e').\n" % name
        )
        sys.exit(2)
    return value


BASE = (os.environ.get("UI_BASE_URL") or os.environ.get("BASE") or "http://127.0.0.1:13850").rstrip("/")
ADMIN_PASS = _need("UI_ADMIN_PASSWORD")
NEW_PASS = _need("UI_NEW_PASSWORD")
VIEWER_PASS = _need("UI_VIEWER_PASSWORD")
UPLOAD_FILE = _need("UI_UPLOAD_FILE")
UPLOAD_NAME = _need("UI_UPLOAD_NAME")
ARTIFACT_DIR = os.environ.get("UI_ARTIFACT_DIR") or tempfile.mkdtemp(prefix="seastart-ui-artifacts-")
os.makedirs(ARTIFACT_DIR, exist_ok=True)

js_errors = []
console_errors = []
EXPECTED_CONSOLE = re.compile(r"Failed to load resource: the server responded with a status of (401|403|429)|net::ERR_ABORTED")

def record_js(msg):
    js_errors.append(str(msg))

def record_console(msg):
    if msg.type == "error":
        console_errors.append(msg.text)

def shot(page, name):
    page.screenshot(path=os.path.join(ARTIFACT_DIR, name + ".png"), full_page=False)

def step(name, fn):
    try:
        fn()
        print("PASS " + name, flush=True)
    except Exception as e:
        print("FAIL " + name + " :: " + repr(e), flush=True)
        try:
            print("URL:", page.url, flush=True)
            print("JS_ERRORS:", js_errors[:5], flush=True)
            print("CONSOLE_ERRS:", console_errors[:8], flush=True)
            print("API_SCANS:", str(api("/scans")[1])[:600], flush=True)
            print("API_ACTIVE:", str(api("/scans/active")[1])[:300], flush=True)
            print("BODY_SNIP:", page.locator("body").inner_text()[:900].replace("\n", " | "), flush=True)
            shot(page, "fail")
        except Exception:
            pass
        raise

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
    context = browser.new_context(viewport={"width": 1440, "height": 1000})
    page = context.new_page()
    page.on("pageerror", record_js)
    page.on("console", record_console)

    # ---------- helpers ---------------------------------------------------
    def wait_text(substr, timeout=20000):
        page.wait_for_function("t => document.body.innerText.includes(t)", arg=substr, timeout=timeout)

    def wait_function(expr, arg=None, timeout=20000):
        if arg is None:
            page.wait_for_function(expr, timeout=timeout)
        else:
            page.wait_for_function(expr, arg=arg, timeout=timeout)

    def wait_path(path, timeout=15000):
        page.wait_for_function("p => location.pathname === p", arg=path, timeout=timeout)

    def wait_url_contains(part, timeout=15000):
        page.wait_for_function("s => location.href.includes(s)", arg=part, timeout=timeout)

    def wait_until(fn, timeout=30000, desc="", interval=0.3):
        end = time.time() + timeout / 1000.0
        last = None
        while time.time() < end:
            try:
                last = fn()
                if last:
                    return last
            except Exception as e:
                last = e
            time.sleep(interval)
        raise AssertionError("timeout waiting for " + desc + " last=" + str(last)[:300])

    def nav(text, path):
        page.locator(".menu-item", has_text=text).first.click()
        wait_path(path)
        time.sleep(0.2)

    def api(path, token=None):
        tok = token if token is not None else page.evaluate("localStorage.getItem('token')")
        res = page.evaluate(
            "async (o) => { const r = await fetch(o.p, { headers: { Authorization: 'Bearer ' + o.t } }); return { status: r.status, text: await r.text() }; }",
            {"p": path, "t": tok or ""},
        )
        try:
            body = json.loads(res["text"])
        except Exception:
            body = res["text"]
        return res["status"], body

    def confirm_box():
        page.wait_for_selector(".el-message-box", state="visible", timeout=10000)
        time.sleep(0.15)
        page.locator(".el-message-box__btns .el-button--primary").click()
        page.wait_for_selector(".el-message-box", state="hidden", timeout=10000)

    def dialog_visible():
        dlg = page.locator(".el-dialog:visible").first
        dlg.wait_for(state="visible", timeout=10000)
        return dlg

    def dialog_hidden():
        page.wait_for_function(
            "() => [...document.querySelectorAll('.el-dialog')].every(d => d.offsetParent === null)",
            timeout=10000,
        )

    def login(password):
        page.wait_for_selector(".login-form", timeout=15000)
        inputs = page.locator(".login-form input")
        inputs.nth(0).fill("admin")
        inputs.nth(1).fill(password)
        page.locator(".login-button").click()

    def check_overflow(label):
        sw = page.evaluate("Math.max(document.documentElement.scrollWidth, document.body.scrollWidth)")
        iw = page.evaluate("window.innerWidth")
        if sw > iw + 1:
            offenders = page.evaluate(
                "() => [...document.querySelectorAll('*')].filter(e => e.offsetParent !== null && e.getBoundingClientRect().right > window.innerWidth + 2).slice(0, 8).map(e => (typeof e.className === 'string' && e.className ? e.className : e.tagName) + ':' + Math.round(e.getBoundingClientRect().right))"
            )
            raise AssertionError(label + " horizontal overflow: scrollWidth=" + str(sw) + " innerWidth=" + str(iw) + " offenders=" + str(offenders))

    # ---------- 1. login, avatar, nav rename -------------------------------
    def s_login():
        page.goto(BASE + "/login", wait_until="domcontentloaded")
        login(ADMIN_PASS)
        wait_function("() => location.pathname === '/'", timeout=15000)
        wait_text("Engines:", 25000)
        avatar = page.locator(".avatar-initials")
        avatar.wait_for(state="visible", timeout=5000)
        assert avatar.inner_text().strip() == "AD", "avatar initials: " + avatar.inner_text()
        assert page.locator(".avatar-initials img").count() == 0
        html = page.content()
        assert "elemecdn" not in html, "external avatar CDN still referenced"
        labels = page.evaluate("() => [...document.querySelectorAll('.menu-item')].map(e => e.innerText.trim())")
        for need in ["Home", "Engines", "Scan", "Tags", "Upload", "Settings", "Audit", "Users", "About"]:
            assert need in labels, "nav missing " + need + ": " + str(labels)
        assert "FFservers" not in labels, "old FFservers label still in nav: " + str(labels)
        assert "FFservers" not in page.locator("body").inner_text(), "old FFservers title text still present"
        shot(page, "01-home")
    step("login: local initials avatar, admin nav (Engines/Upload/Audit) and no FFservers label", s_login)

    # ---------- 2. Scan auto UI + manual trigger + counts ------------------
    def s_scan():
        nav("Scan", "/vms/scan")
        wait_text("Auto-scan", 20000)
        wait_text("Auto-scan")
        wait_text("Next run")
        wait_text("Last automatic scan")
        wait_text("Root marker guard")
        wait_text("Runs every")
        wait_function(
            "() => [...document.querySelectorAll('.el-table__body-wrapper tr.el-table__row')].some(r => r.innerText.includes('Auto') && r.innerText.includes('Success'))",
            timeout=20000,
        )
        row_txt = page.evaluate("() => [...document.querySelectorAll('.el-table__body-wrapper tr.el-table__row')].map(r => r.innerText).join(' || ')")
        assert "Auto" in row_txt and ("+1" in row_txt or "=1" in row_txt), "auto scan row/chips missing: " + row_txt[:300]
        assert page.locator(".count-chip").count() >= 3, "count chips missing"
        shot(page, "02-scan-auto")
        page.locator(".head-actions .el-button", has_text="Start scan").first.click()
        manual = wait_until(
            lambda: next((s for s in (api("/scans")[1].get("data") or []) if s.get("trigger") == "manual" and s.get("state") in ("success", "failed")), None),
            45000,
            "manual scan completion",
        )
        assert manual["state"] == "success", "manual scan failed: " + str(manual)[:300]
        wait_function(
            "() => [...document.querySelectorAll('.el-table__body-wrapper tr.el-table__row')].some(r => r.innerText.includes('Manual') && r.innerText.includes('Success'))",
            timeout=15000,
        )
        wait_function(
            "() => [...document.querySelectorAll('.count-chip')].some(c => c.innerText.trim().startsWith('='))",
            timeout=10000,
        )
    step("Scan page: auto-scan status/next/last/sentinel, trigger tags, counts chips; manual scan trigger", s_scan)

    # ---------- 3. Settings new groups + advanced collapse -----------------
    def s_settings():
        nav("Settings", "/vms/setting")
        wait_text("Engine capacity", 20000)
        wait_text("Automatic scans")
        wait_text("Scan interval")
        wait_text("Missing-file grace period")
        wait_text("Enable uploads")
        wait_text("Max upload file size")
        body = page.locator("body").inner_text()
        for hidden in ["First status port", "Sample interval", "Require root sentinel marker", "Incomplete upload retention"]:
            assert hidden not in body, "advanced field visible before expanding: " + hidden
        assert "Show advanced settings (12)" in body.replace("\n", " "), "advanced count not shown"
        before = page.locator(".field-item").count()
        page.locator(".advanced-toggle .el-button").click()
        wait_text("First status port")
        wait_text("Sample interval")
        wait_text("Require root sentinel marker")
        wait_text("Incomplete upload retention")
        after = page.locator(".field-item").count()
        assert after > before, "advanced toggle did not reveal fields: " + str(before) + " -> " + str(after)
        shot(page, "03-settings-advanced")
        page.locator(".advanced-toggle .el-button").click()
        wait_function("() => !document.body.innerText.includes('First status port')", timeout=10000)
    step("Settings: new Scan/Uploads groups + labels; advanced fields collapsed/revealed", s_settings)

    # ---------- 4. Upload: throttle, pause, reload-resume, ingest, video ---
    def s_upload():
        nav("Upload", "/vms/upload")
        wait_text("Upload videos", 15000)
        wait_text("No uploads yet")
        shot(page, "04-upload-empty")
        cdp = context.new_cdp_session(page)
        cdp.send("Network.enable")
        cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 5, "downloadThroughput": 50000000, "uploadThroughput": 1400000})
        page.set_input_files("input[type=file]", UPLOAD_FILE)
        page.wait_for_selector(".upload-item", timeout=15000)
        def upload_tags():
            return page.evaluate("() => { const it = document.querySelector('.upload-item'); return it ? [...it.querySelectorAll('.el-tag')].map(t => t.innerText.trim()).join(',') : ''; }")
        wait_until(lambda: "Uploading" in upload_tags(), 20000, "uploading state")
        page.locator(".upload-item .el-button", has_text="Pause").first.click()
        wait_until(lambda: "Paused" in upload_tags(), 25000, "paused state")
        sessions = api("/uploads")[1].get("data") or []
        s = next(x for x in sessions if x["filename"] == UPLOAD_NAME)
        assert 0 < int(s["offset"]) < int(s["size"]), "paused at unexpected offset: " + str(s["offset"]) + "/" + str(s["size"])
        # Remove throttling so the resumed upload can finish quickly.
        cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 0, "downloadThroughput": 1000000000, "uploadThroughput": 1000000000})
        page.reload(wait_until="domcontentloaded")
        wait_path("/vms/upload", 20000)
        wait_function(
            "(name) => [...document.querySelectorAll('.upload-item')].some(i => i.innerText.includes(name) && i.innerText.includes('Incomplete'))",
            arg=UPLOAD_NAME,
            timeout=25000,
        )
        wait_text("Select file to resume")
        shot(page, "05-upload-incomplete")
        page.set_input_files("input[type=file]", UPLOAD_FILE)
        wait_until(
            lambda: "Ingested" in upload_tags() or "Uploading" in upload_tags() or "Ingesting" in upload_tags(),
            20000,
            "resume started",
        )
        wait_function(
            "(name) => { const it = [...document.querySelectorAll('.upload-item')].find(i => i.innerText.includes(name)); return !!it && [...it.querySelectorAll('.el-tag')].some(t => t.innerText.trim() === 'Ingested'); }",
            arg=UPLOAD_NAME,
            timeout=90000,
        )
        page.locator(".upload-item .el-button", has_text="Open in Videos").first.wait_for(state="visible", timeout=10000)
        shot(page, "06-upload-ingested")
        final = wait_until(
            lambda: next((x for x in (api("/uploads")[1].get("data") or []) if x["filename"] == UPLOAD_NAME), None),
            10000,
            "upload session",
        )
        assert final["state"] == "ingested" and final.get("video_id"), "session not ingested: " + str(final)[:300]
        wait_until(
            lambda: next((r for r in (api("/rtsps")[1].get("data") or []) if r["file"] == UPLOAD_NAME), None),
            10000,
            "rtsp row after upload",
        )
        active = wait_until(
            lambda: next((r for r in (api("/rtsps")[1].get("data") or []) if r["file"] == UPLOAD_NAME and r["state"] == "active" and r["rtsp"]), None),
            60000,
            "uploaded RTSP row active",
        )
        assert active["rtsp"].startswith("rtsp://")
        page.locator(".upload-item .el-button", has_text="Open in Videos").first.click()
        wait_url_contains("search_value=", 15000)
        wait_path("/vms", 15000)
        wait_text("Uploading", 1) if False else None
        wait_function(
            "(name) => [...document.querySelectorAll('.el-table__body-wrapper tr.el-table__row')].some(r => r.innerText.includes(name))",
            arg=UPLOAD_NAME,
            timeout=20000,
        )
        shot(page, "07-video-after-upload")
    step("Upload page: chunked upload, pause (server offset), reload -> Incomplete, resume same file -> Ingested -> Open in Videos (active RTSP row)", s_upload)

    # ---------- 5. Users: role mgmt, promote/demote, self rules ------------
    users_checked = {"row_role": None}
    def user_row(name):
        rows = page.locator(".users-table .el-table__body-wrapper tr.el-table__row")
        for i in range(rows.count()):
            row = rows.nth(i)
            cells = row.locator("td")
            if cells.count() > 2 and cells.nth(1).inner_text().strip() == name:
                return row
        return None

    def role_of(name):
        r = user_row(name)
        if r is None:
            return None
        return r.locator(".el-tag").first.inner_text().strip()

    def fill_add_dialog(username, password, admin=False):
        page.locator(".page-head .el-button", has_text="Add user").first.click()
        dlg = dialog_visible()
        time.sleep(0.2)
        inputs = dlg.locator("input")
        inputs.nth(0).fill(username)
        inputs.nth(1).fill(password)
        inputs.nth(2).fill(password)
        if admin:
            dlg.locator(".el-checkbox").first.click()
        dlg.locator("button.el-button--primary", has_text="Create user").click()
        dialog_hidden()
        wait_until(lambda: user_row(username) is not None, 15000, "user row " + username)

    def s_users():
        nav("Users", "/admin/user")
        wait_text("Users", 15000)
        wait_until(lambda: user_row("admin") is not None, 20000, "admin row")
        admin_row = user_row("admin")
        assert "This is you" in admin_row.inner_text(), "self marker missing"
        assert admin_row.locator("button", has_text="Make admin").count() == 0
        assert admin_row.locator("button", has_text="Remove admin").count() == 0
        assert admin_row.locator("button", has_text="Delete").count() == 0
        fill_add_dialog("viewer", VIEWER_PASS, admin=False)
        assert role_of("viewer") == "User", "viewer role: " + str(role_of("viewer"))
        fill_add_dialog("opsuser", VIEWER_PASS, admin=True)
        assert role_of("opsuser") == "Admin", "opsuser should be created as Admin: " + str(role_of("opsuser"))
        # promote viewer
        user_row("viewer").locator("button", has_text="Make admin").click()
        confirm_box()
        wait_until(lambda: role_of("viewer") == "Admin", 15000, "viewer promoted")
        api_users = api("/user")[1].get("data") or []
        assert next(u for u in api_users if u["name"] == "viewer")["admin"] is True
        # demote viewer
        user_row("viewer").locator("button", has_text="Remove admin").click()
        confirm_box()
        wait_until(lambda: role_of("viewer") == "User", 15000, "viewer demoted")
        api_users = api("/user")[1].get("data") or []
        assert next(u for u in api_users if u["name"] == "viewer")["admin"] is False
        shot(page, "08-users")
    step("Users: self row protected, create user (User), create admin checkbox, promote/demote with confirm (API verified)", s_users)

    # ---------- 6. Self password with fresh token --------------------------
    old_token = {"value": None}
    def s_password():
        old_token["value"] = page.evaluate("localStorage.getItem('token')")
        page.locator(".avatar-initials").click()
        page.locator(".menu-row", has_text="Change password").first.click()
        dlg = dialog_visible()
        time.sleep(0.2)
        inputs = dlg.locator("input")
        assert inputs.count() == 3, "password dialog inputs: " + str(inputs.count())
        inputs.nth(0).fill("WrongPass!000")
        inputs.nth(1).fill(NEW_PASS)
        inputs.nth(2).fill(NEW_PASS)
        dlg.locator(".el-button--primary").click()
        wait_function("() => { const d = [...document.querySelectorAll('.el-dialog')].find(x => x.offsetParent !== null); return !!d && d.innerText.includes('Current password is incorrect.'); }", timeout=10000)
        assert page.evaluate("location.pathname") == "/admin/user", "wrong current password redirected away"
        assert page.locator(".el-dialog:visible").count() == 1
        dlg.locator("input").nth(0).fill(ADMIN_PASS)
        dlg.locator("input").nth(1).fill(NEW_PASS)
        dlg.locator("input").nth(2).fill(NEW_PASS)
        dlg.locator(".el-button--primary").click()
        dialog_hidden()
        new_tok = wait_until(lambda: (lambda t: t if t and t != old_token["value"] else None)(page.evaluate("localStorage.getItem('token')")), 10000, "fresh token stored")
        st_old = page.evaluate("async (t) => { const r = await fetch('/me', {headers: {Authorization: 'Bearer ' + t}}); return r.status; }", old_token["value"])
        assert st_old == 401, "old token still valid: " + str(st_old)
        st_new = page.evaluate("async (t) => { const r = await fetch('/me', {headers: {Authorization: 'Bearer ' + t}}); return r.status; }", new_tok)
        assert st_new == 200, "new token invalid: " + str(st_new)
    step("Self password: wrong current rejected inline (no redirect); change succeeds with fresh token; old token revoked", s_password)

    # ---------- 7. Audit filters/detail + expired-login redirect ------------
    def audit_cells():
        return page.evaluate(
            "() => [...document.querySelectorAll('.audit-table .el-table__body-wrapper tr.el-table__row')].map(r => [...r.querySelectorAll('td')].map(c => c.innerText.trim()))"
        )

    def s_audit():
        nav("Audit", "/vms/audit")
        wait_text("Audit log", 15000)
        wait_text("auth.password_change", 20000)
        wait_function("() => document.querySelectorAll('.audit-table .el-table__body-wrapper tr.el-table__row').length > 2", timeout=15000)
        # action prefix filter
        page.locator(".filter-field input").nth(0).fill("auth.")
        page.locator(".filter-actions .el-button--primary").click()
        wait_until(lambda: (lambda cells: cells if cells and all(len(c) > 3 and c[3].startswith("auth.") for c in cells) else None)(audit_cells()), 15000, "audit action filter")
        # reset, then actor filter
        page.locator(".filter-actions .el-button", has_text="Reset").click()
        wait_until(lambda: (lambda cells: cells if cells and any(len(c) > 3 and not c[3].startswith("auth.") for c in cells) else None)(audit_cells()), 15000, "audit reset")
        page.locator(".filter-field input").nth(1).fill("admin")
        page.locator(".filter-actions .el-button--primary").click()
        wait_until(lambda: (lambda cells: cells if cells and all(len(c) > 2 and c[2] == "admin" for c in cells) else None)(audit_cells()), 15000, "audit actor filter")
        page.locator(".filter-actions .el-button", has_text="Reset").click()
        wait_until(lambda: (lambda cells: cells if cells and any(len(c) > 2 and c[2] != "admin" for c in cells) else None)(audit_cells()), 15000, "audit reset 2")
        # detail expand
        page.locator(".audit-table .el-table__expand-icon").first.click()
        page.wait_for_selector(".detail-json", state="visible", timeout=10000)
        detail = page.locator(".detail-json").first.inner_text().strip()
        assert detail and detail != "—", "audit detail empty"
        shot(page, "09-audit")
    step("Audit page: action/actor filters, reset, expandable JSON detail", s_audit)

    def s_expired():
        # Load audit with valid session, then poison the stored token and refresh.
        nav("Audit", "/vms/audit")
        wait_text("Audit log", 15000)
        page.evaluate("localStorage.setItem('token', 'bad.token.value')")
        page.locator(".head-actions .el-button", has_text="Refresh").first.click()
        page.wait_for_function("() => location.pathname === '/login' && new URLSearchParams(location.search).get('expired') === '1'", timeout=20000)
        wait_text("Your session has expired. Please sign in again.", 10000)
        redirect = page.evaluate("new URLSearchParams(location.search).get('redirect')")
        assert redirect == "/vms/audit", "redirect target not preserved: " + str(redirect)
        shot(page, "10-login-expired")
        login(NEW_PASS)
        wait_path("/vms/audit", 20000)
        wait_text("Audit log", 15000)
        wait_function("() => document.querySelectorAll('.audit-table .el-table__body-wrapper tr.el-table__row').length > 0", timeout=15000)
    step("Expired session: 401 -> /login?expired=1&redirect=/vms/audit, expired notice, re-login returns to preserved route", s_expired)

    # ---------- 7b. Chinese locale sweep (zh/en i18n) -----------------------
    def s_zh():
        page.locator(".language-select select").first.select_option("zh")
        page.wait_for_function("() => [...document.querySelectorAll('.menu-item')].some(e => e.innerText.trim() === '引擎')", timeout=10000)
        labels = page.evaluate("() => [...document.querySelectorAll('.menu-item')].map(e => e.innerText.trim())")
        for need in ["首页", "引擎", "扫描", "标签", "上传", "设置", "审计", "用户", "关于"]:
            assert need in labels, "zh nav missing " + need + ": " + str(labels)
        wait_text("审计日志")
        # Engines page (zh title/headers/buttons/banner)
        page.locator(".menu-item", has_text="引擎").first.click()
        wait_path("/vms/ffservers", 15000)
        wait_text("状态", 10000)
        wait_text("内存 / CPU")
        wait_text("刷新")
        body = page.locator("body").inner_text()
        for bad in ["FFservers", "Start", "Stop", "Refresh"]:
            assert bad not in body, "en label leaked on zh engines page: " + bad
        if page.locator(".system-banner-alert").count() > 0:
            zh_banner = page.evaluate("() => [...document.querySelectorAll('.system-banner-alert')].map(e => e.innerText).join(' || ')")
            assert any(k in zh_banner for k in ["使用率", "引擎容量", "观察模式", "指标", "Agent", "资源"]), "banner not localized: " + zh_banner[:200]
        # Scan page
        page.locator(".menu-item", has_text="扫描").first.click()
        wait_path("/vms/scan", 15000)
        wait_text("自动扫描", 15000)
        wait_text("下次运行")
        wait_text("上次自动扫描")
        wait_text("根目录标记")
        wait_function("() => [...document.querySelectorAll('.el-table__body-wrapper tr.el-table__row')].some(r => r.innerText.includes('自动') && r.innerText.includes('成功'))", timeout=15000)
        scan_txt = page.locator("body").inner_text()
        for bad in ["Auto-scan", "Start scan", "Refresh", "Next run"]:
            assert bad not in scan_txt, "en label leaked on zh scan page: " + bad
        # Settings page groups/labels + advanced toggle in zh
        page.locator(".menu-item", has_text="设置").first.click()
        wait_path("/vms/setting", 15000)
        wait_text("网络与 RTSP", 15000)
        wait_text("引擎容量")
        wait_text("自动扫描")
        wait_text("启用上传")
        wait_text("显示高级设置（12 项）")
        page.locator(".advanced-toggle .el-button").click()
        wait_text("起始状态端口")
        wait_text("采样间隔")
        wait_text("默认:")
        page.locator(".advanced-toggle .el-button").click()
        # Upload page (zh, ingested history item)
        page.locator(".menu-item", has_text="上传").first.click()
        wait_path("/vms/upload", 15000)
        wait_text("上传视频", 15000)
        wait_text("上传队列")
        wait_text("选择文件")
        wait_function("() => document.body.innerText.includes('已入库')", timeout=15000)
        # Video page zh headers
        page.locator(".menu-item", has_text="首页").first.click()
        wait_path("/vms", 15000)
        wait_function("() => [...document.querySelectorAll('.el-table__body-wrapper tr.el-table__row')].some(r => r.innerText.includes('upload-clip.mp4'))", timeout=20000)
        home_txt = page.locator("body").inner_text()
        for need in ["批量", "文件", "RTSP", "标签", "执行"]:
            assert need in home_txt, "zh video header missing: " + need
        # Users page zh
        page.locator(".menu-item", has_text="用户").first.click()
        wait_path("/admin/user", 15000)
        wait_text("新增用户", 15000)
        wait_text("当前账号")
        wait_until(lambda: user_row("admin") is not None, 15000, "zh users row")
        # back to English for the remaining steps
        page.locator(".language-select select").first.select_option("en")
        page.wait_for_function("() => [...document.querySelectorAll('.menu-item')].some(e => e.innerText.trim() === 'Engines')", timeout=10000)
    step("Chinese locale: nav, Engines, Scan auto, Settings groups/labels/advanced, Upload, Video headers, Users localized (zh banner when present)", s_zh)

    # ---------- 8. Mobile viewport checks ---------------------------------
    def s_mobile():
        page.set_viewport_size({"width": 375, "height": 812})
        nav("Home", "/vms")
        wait_function("() => [...document.querySelectorAll('.el-table__body-wrapper tr.el-table__row')].some(r => r.innerText.includes('auto-clip.mp4'))", timeout=20000)
        time.sleep(0.5)
        check_overflow("home")
        shot(page, "11-home-mobile")
        nav("Scan", "/vms/scan")
        wait_text("Auto-scan", 15000)
        time.sleep(0.4)
        check_overflow("scan")
        nav("Upload", "/vms/upload")
        wait_text("Upload videos", 15000)
        check_overflow("upload")
        nav("Settings", "/vms/setting")
        wait_text("Engine capacity", 20000)
        time.sleep(0.4)
        check_overflow("settings")
        widths = page.evaluate("() => [...document.querySelectorAll('.field-item .field-control input')].filter(e => e.offsetParent !== null).map(e => Math.round(e.getBoundingClientRect().width))")
        assert widths and max(widths) <= 355, "settings inputs too wide on mobile: " + str(widths[:8])
        shot(page, "12-settings-mobile")
        nav("Users", "/admin/user")
        wait_until(lambda: user_row("admin") is not None, 20000, "users mobile")
        time.sleep(0.4)
        check_overflow("users")
    step("Mobile 375px: home/scan/upload/settings/users no horizontal overflow; settings inputs stack", s_mobile)

    # ---------- 9. Logout revokes; mobile login; 429 throttle UI ------------
    def s_logout_throttle():
        tok_before = page.evaluate("localStorage.getItem('token')")
        page.locator(".avatar-initials").click()
        page.locator(".menu-row", has_text="Sign out").first.click()
        wait_path("/login", 15000)
        wait_function("() => localStorage.getItem('token') === null", timeout=5000)
        status = wait_until(
            lambda: (lambda s: s if s == 401 else None)(
                page.evaluate("async (t) => { const r = await fetch('/me', {headers: {Authorization: 'Bearer ' + t}}); return r.status; }", tok_before)
            ),
            6000,
            "logout revocation",
        )
        assert status == 401
        check_overflow("login")
        shot(page, "13-login-mobile")
        # throttle UI: 5 wrong attempts for a non-existent username then 429 message
        page.wait_for_selector(".login-form", timeout=10000)
        page.locator(".login-form input").nth(0).fill("ghost")
        page.locator(".login-form input").nth(1).fill("WrongPass!2026")
        last = ""
        for i in range(6):
            page.locator(".login-button").click()
            time.sleep(0.45)
            page.wait_for_function("() => { const b = document.querySelector('.login-button'); return b && !b.classList.contains('is-loading'); }", timeout=10000)
            last = page.locator(".login-form .el-alert").first.inner_text() if page.locator(".login-form .el-alert").count() else ""
            if "Too many failed attempts" in last:
                break
            time.sleep(0.15)
        assert "Too many failed attempts" in last, "throttle message not shown: " + last
        assert page.evaluate("location.pathname") == "/login"
    step("Logout calls API (jti revoked, old token 401); mobile login fits; 6th failed login shows throttled message", s_logout_throttle)

    # ---------- console/page error summary --------------------------------
    unexpected = [e for e in console_errors if not EXPECTED_CONSOLE.search(e)]
    print("--- JS page errors: " + str(len(js_errors)) + " ---", flush=True)
    for e in js_errors[:10]:
        print("  " + e[:400], flush=True)
    print("--- console errors: " + str(len(console_errors)) + " (expected network 401/403/429: " + str(len(console_errors) - len(unexpected)) + ") ---", flush=True)
    for e in unexpected[:10]:
        print("  UNEXPECTED: " + e[:400], flush=True)
    ok = not js_errors and not unexpected
    if not ok:
        print("CONSOLE_CHECK=FAIL", flush=True)
    else:
        print("CONSOLE_CHECK=PASS", flush=True)
    browser.close()
    print("ARTIFACTS=" + ARTIFACT_DIR, flush=True)
    print("E2E2_RESULT=" + ("PASS" if ok else "FAIL"), flush=True)
    sys.exit(0 if ok else 1)

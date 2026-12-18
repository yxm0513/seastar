#!/usr/bin/env python3
"""Standalone zh/en locale smoke for fresh-install and login (optional; NOT collected by pytest).

Checks the install wizard labels in Chinese and English, creates the admin through
the API, then checks the Chinese login page and the invalid-credential message.
Expects a fresh web process (run via scripts/ui-e2e.sh zh-smoke or
`make ui-zh-smoke`, which provisions the temp env; see tests/ui/README.md).

Required env: UI_BASE_URL, UI_ADMIN_PASSWORD
Optional env: UI_SETUP_TOKEN (default: smoke-token), UI_ARTIFACT_DIR
Exit codes: 0 pass, 1 UI failures, 2 missing env/Playwright.
"""
import json, os, sys, tempfile, urllib.request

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
            "run via 'make ui-zh-smoke').\n" % name
        )
        sys.exit(2)
    return value


BASE = (os.environ.get("UI_BASE_URL") or "http://127.0.0.1:13860").rstrip("/")
ADMIN_PASS = _need("UI_ADMIN_PASSWORD")
SETUP_TOKEN = os.environ.get("UI_SETUP_TOKEN") or "smoke-token"
ARTIFACT_DIR = os.environ.get("UI_ARTIFACT_DIR") or tempfile.mkdtemp(prefix="seastart-ui-artifacts-")
os.makedirs(ARTIFACT_DIR, exist_ok=True)
js_errors = []
console_errors = []
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.add_init_script("try { if (!localStorage.getItem('lang')) localStorage.setItem('lang', 'zh'); } catch (e) {}")
    page = ctx.new_page()
    page.on("pageerror", lambda e: js_errors.append(str(e)))
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.goto(BASE + "/", wait_until="domcontentloaded")
    page.wait_for_function("() => location.pathname === '/install'", timeout=15000)
    for s in ["创建首个管理员", "安装令牌", "用户名", "密码", "确认密码", "创建管理员并继续", "管理员"]:
        page.wait_for_function("t => document.body.innerText.includes(t)", arg=s, timeout=10000)
    print("PASS install zh labels", flush=True)
    page.screenshot(path=os.path.join(ARTIFACT_DIR, "14-install-zh.png"))
    # switch to en by reloading with lang=en
    page.evaluate("localStorage.setItem('lang','en'); location.reload(); 'x'")
    page.wait_for_function("() => document.body.innerText.includes('Create the first administrator')", timeout=15000)
    page.wait_for_function("() => document.body.innerText.includes('Setup token')", timeout=5000)
    assert "创建首个管理员" not in page.locator("body").inner_text()
    print("PASS install en labels", flush=True)
    # create admin + finish via API
    def call(method, path, body=None, token=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode())
    resp = call("POST", "/user", {"install": True, "setup_token": SETUP_TOKEN, "username": "admin", "password": ADMIN_PASS})
    tok = resp["data"]["token"]
    call("POST", "/finish", {}, tok)
    # login page in zh: wrong password inline message
    page.evaluate("localStorage.setItem('lang','zh'); location.href = '/login'; 'x'")
    page.wait_for_selector(".login-form", timeout=15000)
    for s in ["登录", "用户名", "密码"]:
        page.wait_for_function("t => document.body.innerText.includes(t) || [...document.querySelectorAll('input')].some(i => (i.placeholder||'').includes(t))", arg=s, timeout=10000)
    page.locator(".login-form input").nth(0).fill("admin")
    page.locator(".login-form input").nth(1).fill("WrongPass!2026")
    page.locator(".login-button").click()
    page.wait_for_function("() => document.body.innerText.includes('用户名或密码错误。')", timeout=15000)
    assert page.evaluate("location.pathname") == "/login"
    print("PASS login zh + invalid-credential message", flush=True)
    page.screenshot(path=os.path.join(ARTIFACT_DIR, "15-login-zh.png"))
    browser.close()
print("JS_ERRORS:", len(js_errors), js_errors[:3], flush=True)
unexpected = [e for e in console_errors if "401" not in e]
print("CONSOLE_UNEXPECTED:", len(unexpected), unexpected[:3], flush=True)
ok = not js_errors and not unexpected
print("ARTIFACTS=" + ARTIFACT_DIR, flush=True)
print("ZH_SMOKE=" + ("PASS" if ok else "FAIL"), flush=True)
sys.exit(0 if ok else 1)

#!/usr/bin/env node
/**
 * SeaStar End-to-End Verification & Visual Report Generator
 *
 * Zero external dependencies: uses Node 22 built-ins + Chrome DevTools Protocol.
 * Prerequisites:
 *   1. Backend running:  .venv/bin/python run.py   (http://127.0.0.1:3700)
 *   2. Chrome installed (override with CHROME_PATH)
 *
 * Usage:  node tests/e2e.mjs [--artifacts]
 * By default no files are written; pass --artifacts to save
 * reports/*.png, reports/e2e-report.pdf and reports/e2e-results.json.
 */
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const reports = path.join(root, 'reports');
const WITH_ARTIFACTS = process.argv.includes('--artifacts');
if (WITH_ARTIFACTS) fs.mkdirSync(reports, { recursive: true });

const BASE = process.env.STREAMIFY_URL || 'http://127.0.0.1:3700';
const CHROME =
  process.env.CHROME_PATH ||
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const PORT = 9223;
const USERNAME = process.env.STREAMIFY_USER || 'admin';
const PASSWORD = process.env.STREAMIFY_PASSWORD || 'admin';

const results = [];
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

function check(name, ok, detail = '') {
  results.push({ name, ok: Boolean(ok), detail });
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? ' — ' + detail : ''}`);
  return ok;
}

/* ---------------------------------------------------------------- API tests */
async function apiTests() {
  const installed = await fetch(`${BASE}/installed`).then((r) => r.json());
  check('GET /installed', installed.status === 'ok' && installed.installed === true, JSON.stringify(installed));

  const login = await fetch(`${BASE}/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: USERNAME, password: PASSWORD }),
  }).then((r) => r.json());
  const token = login.data?.token;
  check('POST /login', Boolean(token), `user=${login.data?.username || 'none'}`);
  if (!token) return null;

  const auth = { Authorization: `Bearer ${token}` };
  const sys = await fetch(`${BASE}/sysinfo`, { headers: auth }).then((r) => r.json());
  check('GET /sysinfo', sys.status === 'ok' && (sys.config || sys.data), JSON.stringify(sys.config || sys.data || {}));
  const stats = await fetch(`${BASE}/stats`, { headers: auth }).then((r) => r.json());
  check(
    'GET /stats',
    stats.status === 'ok' && typeof stats.data?.rtsp === 'number',
    `rtsp=${stats.data?.rtsp}, tags=${stats.data?.tags}, engines=${stats.data?.engines_live}/${stats.data?.engines_all}`
  );

  const rtsps = await fetch(`${BASE}/rtsps/1`, { headers: auth }).then((r) => r.json());
  check('GET /rtsps/1', rtsps.status === 'ok' && Array.isArray(rtsps.data?.items), `items=${rtsps.data?.items?.length}`);

  const tags = await fetch(`${BASE}/tags`, { headers: auth }).then((r) => r.json());
  check('GET /tags', tags.status === 'ok' && Array.isArray(tags.data), `groups=${tags.data?.length}`);

  const scans = await fetch(`${BASE}/scans`, { headers: auth }).then((r) => r.json());
  check('GET /scans', scans.status === 'ok' && Array.isArray(scans.data), `scans=${scans.data?.length}`);

  const engines = await fetch(`${BASE}/engine-instances`, { headers: auth }).then((r) => r.json());
  check('GET /engine-instances', engines.status === 'ok' && Array.isArray(engines.items || engines.data), `instances=${(engines.items || engines.data)?.length}`);
  const legacyEngines = await fetch(`${BASE}/ffservers`, { headers: auth }).then((r) => r.json());
  check('GET /ffservers alias', legacyEngines.status === 'ok' && Array.isArray(legacyEngines.items || legacyEngines.data));

  return token;
}

/* --------------------------------------------------------------- CDP client */
class CDP {
  constructor(wsUrl) {
    this.ws = new WebSocket(wsUrl);
    this.id = 0;
    this.pending = new Map();
    this.ready = new Promise((resolve, reject) => {
      this.ws.addEventListener('open', resolve, { once: true });
      this.ws.addEventListener('error', reject, { once: true });
    });
    this.ws.addEventListener('message', (event) => {
      const msg = JSON.parse(event.data);
      if (msg.method === 'Runtime.exceptionThrown') {
        const d = msg.params.exceptionDetails;
        console.error('[browser exception]', d.text, d.exception?.description || '');
      }
      if (msg.method === 'Runtime.consoleAPICalled' && ['error', 'warning'].includes(msg.params.type)) {
        console.error('[browser console]', msg.params.args.map((a) => a.value || a.description).join(' '));
      }
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        if (msg.error) reject(new Error(JSON.stringify(msg.error)));
        else resolve(msg.result);
      }
    });
  }
  send(method, params = {}) {
    const id = ++this.id;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
  async run(expression) {
    const res = await this.send('Runtime.evaluate', {
      expression,
      returnByValue: true,
      awaitPromise: true,
    });
    if (res.exceptionDetails) {
      throw new Error(res.exceptionDetails.text + ' ' + (res.exceptionDetails.exception?.description || ''));
    }
    return res.result?.value;
  }
  async waitFor(selector, timeout = 12000) {
    const start = Date.now();
    while (Date.now() - start < timeout) {
      const found = await this.run(`Boolean(document.querySelector(${JSON.stringify(selector)}))`);
      if (found) return true;
      await wait(150);
    }
    return false;
  }
  async navigate(url) {
    await this.send('Page.navigate', { url });
    for (let i = 0; i < 60; i++) {
      if ((await this.run('document.readyState')) === 'complete') break;
      await wait(150);
    }
    await wait(450);
  }
  async screenshot(name) {
    if (!WITH_ARTIFACTS) return null;
    const res = await this.send('Page.captureScreenshot', { format: 'png', fromSurface: true });
    const file = path.join(reports, name);
    fs.writeFileSync(file, Buffer.from(res.data, 'base64'));
    return file;
  }
  async pdf(name) {
    if (!WITH_ARTIFACTS) return null;
    const res = await this.send('Page.printToPDF', {
      printBackground: true,
      landscape: true,
      paperWidth: 11.69,
      paperHeight: 8.27,
      marginTop: 0.3,
      marginBottom: 0.3,
      marginLeft: 0.3,
      marginRight: 0.3,
    });
    const file = path.join(reports, name);
    fs.writeFileSync(file, Buffer.from(res.data, 'base64'));
    return file;
  }
  close() {
    this.ws.close();
  }
}

async function main() {
  console.log(`SeaStar UI smoke →  ${BASE}\n`);
  await apiTests();

  const profile = `/tmp/seastart-ui-${process.pid}`;
  const chrome = spawn(
    CHROME,
    [
      '--headless=new',
      '--no-sandbox',
      '--disable-setuid-sandbox',
      '--disable-gpu',
      '--no-first-run',
      '--no-default-browser-check',
      '--disable-dev-shm-usage',
      `--remote-debugging-port=${PORT}`,
      `--user-data-dir=${profile}`,
      '--window-size=1440,900',
      'about:blank',
    ],
    { stdio: 'ignore' }
  );

  let cdp;
  try {
    let target;
    for (let i = 0; i < 60; i++) {
      try {
        const res = await fetch(`http://127.0.0.1:${PORT}/json`);
        const list = await res.json();
        target = list.find((t) => t.type === 'page');
        if (target) break;
      } catch {}
      await wait(250);
    }
    if (!target) throw new Error('Chrome CDP endpoint did not become available');

    cdp = new CDP(target.webSocketDebuggerUrl);
    await cdp.ready;
    await cdp.send('Page.enable');
    await cdp.send('Runtime.enable');
    await cdp.send('Emulation.setDeviceMetricsOverride', {
      width: 1440,
      height: 900,
      deviceScaleFactor: 1,
      mobile: false,
    });

    const shots = [];

    // 1. Login page
    await cdp.navigate(`${BASE}/login`);
    check('UI login page rendered', await cdp.waitFor('.login-card'));
    shots.push(await cdp.screenshot('01-login.png'));

    // 2. Sign in
    await cdp.run(`
      (() => {
        const inputs = [...document.querySelectorAll('.login-form input')];
        const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
        setter.call(inputs[0], ${JSON.stringify(USERNAME)});
        inputs[0].dispatchEvent(new Event('input', { bubbles: true }));
        setter.call(inputs[1], ${JSON.stringify(PASSWORD)});
        inputs[1].dispatchEvent(new Event('input', { bubbles: true }));
        return true;
      })()
    `);
    await wait(150);
    await cdp.run(`document.querySelector('.login-button').click()`);
    check('UI login succeeded & dashboard loaded', await cdp.waitFor('.stat-card', 15000));
    check('UI top navigation rendered', await cdp.waitFor('.sf-topnav-item.is-active'));
    check('UI top nav groups rendered', (await cdp.run(`document.querySelectorAll('.sf-topnav-trigger').length`)) === 3);
    await cdp.run(`document.querySelectorAll('.sf-topnav-trigger')[0].click()`);
    const dropdownOpen = await cdp.waitFor('.sf-nav-pop .el-dropdown-menu__item', 4000);
    check('Desktop nav dropdown opens', dropdownOpen);
    if (dropdownOpen) {
      shots.push(await cdp.screenshot('02b-nav-dropdown.png'));
    }
    await cdp.run(`document.querySelectorAll('.sf-topnav-trigger')[0].click()`);
    await wait(250);
    // Theme switcher: Prisma <-> Grafbase
    await cdp.run(`document.querySelector('.sf-theme-btn').click()`);
    const themeMenu = await cdp.waitFor('.sf-theme-pop .el-dropdown-menu__item', 4000);
    check('Theme switcher opens', themeMenu);
    if (themeMenu) {
      await cdp.run(`document.querySelector('.sf-theme-pop .el-dropdown-menu__item:nth-child(2)').click()`);
      await wait(200);
      check('Grafbase theme applies', (await cdp.run(`document.documentElement.getAttribute('data-theme')`)) === 'grafbase');
      await cdp.run(`document.querySelector('.sf-theme-btn').click()`);
      await cdp.waitFor('.sf-theme-pop .el-dropdown-menu__item', 4000);
      await cdp.run(`document.querySelector('.sf-theme-pop .el-dropdown-menu__item:nth-child(1)').click()`);
      await wait(200);
      check('Prisma theme applies', (await cdp.run(`document.documentElement.getAttribute('data-theme')`)) === 'prisma');
    }
    // Language switcher: Simplified (default) / Traditional / English
    const langOptions = await cdp.run(`[...document.querySelectorAll('.language-selector option')].map((o) => o.textContent.trim())`);
    check('Language selector offers Simplified, Traditional and English',
      JSON.stringify(langOptions) === JSON.stringify(['简体', '繁体', 'EN']), JSON.stringify(langOptions));
    await cdp.run(`(() => {
      const sel = document.querySelector('.language-selector select');
      const setter = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value').set;
      setter.call(sel, 'zh-TW');
      sel.dispatchEvent(new Event('change', { bubbles: true }));
    })()`);
    await wait(200);
    const twState = await cdp.run(`({ text: document.body.innerText, lang: document.querySelector('.language-selector select').value })`);
    check('Traditional Chinese applies', twState.lang === 'zh-TW' && twState.text.includes('概覽'), 'zh-TW');
    await cdp.navigate(`${BASE}/about`);
    await cdp.waitFor('.markdown-body', 6000);
    check('Traditional Chinese About page applies', (await cdp.run(`document.body.innerText`)).includes('你可以做什麼'), 'zh-TW about');
    await cdp.navigate(`${BASE}/`);
    await cdp.waitFor('.language-selector select', 6000);
    await cdp.run(`(() => {
      const sel = document.querySelector('.language-selector select');
      const setter = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value').set;
      setter.call(sel, 'zh');
      sel.dispatchEvent(new Event('change', { bubbles: true }));
    })()`);
    await wait(200);
    check('Simplified Chinese applies', (await cdp.run(`document.body.innerText`)).includes('概览'), 'zh');
    await cdp.navigate(`${BASE}/about`);
    await cdp.waitFor('.markdown-body', 6000);
    const zhAbout = await cdp.run(`document.body.innerText`);
    check('Simplified Chinese About page has no traditional text',
      zhAbout.includes('简体中文、繁体中文') && !zhAbout.includes('繁體'), 'zh about');
    await cdp.navigate(`${BASE}/`);
    await cdp.waitFor('.stat-card', 6000);
    check('UI KPI cards rendered', (await cdp.run(`document.querySelectorAll('.stat-card').length`)) === 6);
    check('UI alert bell rendered', await cdp.waitFor('.sf-alert-bell'));
    // /stats samples CPU with interval=1s, wait until real metrics arrive
    for (let i = 0; i < 25; i++) {
      const firstKpi = await cdp.run(`document.querySelector('.stat-card .stat-value').textContent.trim()`);
      if (firstKpi !== '0') break;
      await wait(200);
    }
    await wait(300);
    shots.push(await cdp.screenshot('02-dashboard.png'));

    // 3. Dashboard quick link → Engines
    check('UI dashboard quick links rendered', (await cdp.run(`document.querySelectorAll('.quick-item').length`)) >= 5);
    await cdp.navigate(`${BASE}/engines`);
    check('UI Engines page works', await cdp.waitFor('.el-table'));
    shots.push(await cdp.screenshot('03-engines.png'));

    // 4. Media page (separate from dashboard)
    await cdp.navigate(`${BASE}/media`);
    check('UI media page works', await cdp.waitFor('.el-table'));
    shots.push(await cdp.screenshot('04-media-library.png'));

    // 5. Scan page
    await cdp.navigate(`${BASE}/scanner`);
    check('UI scan page rendered', await cdp.waitFor('.el-table'));
    shots.push(await cdp.screenshot('05-scan.png'));

    // 6. Tags page
    await cdp.navigate(`${BASE}/labels`);
    check('UI tags page rendered', await cdp.waitFor('.el-table'));
    shots.push(await cdp.screenshot('06-tags.png'));

    // 7. Settings page
    await cdp.navigate(`${BASE}/setting`);
    check('UI settings page rendered', await cdp.waitFor('.setting-page'));
    check('UI public IP selector rendered', await cdp.waitFor('.host-ip-select', 6000));
    await cdp.run(`document.querySelector('.host-ip-select .el-select__wrapper').click()`);
    const ipOptionsReady = await cdp.waitFor('.el-select-dropdown__item', 4000);
    const ipOptionCount = ipOptionsReady ? await cdp.run(`document.querySelectorAll('.el-select-dropdown__item').length`) : 0;
    check('UI public IP selector loads detected addresses', ipOptionCount >= 2, `options=${ipOptionCount}`);
    await cdp.run(`document.body.click()`);
    await wait(200);
    shots.push(await cdp.screenshot('07-settings.png'));

    // 8. Tag editor dialog (Vue 3 tags-input compatibility)
    await cdp.navigate(`${BASE}/media`);
    const hasRows = await cdp.waitFor('.sf-action', 4000);
    if (hasRows) {
      await cdp.run(`document.querySelector('.sf-action').click()`);
      check('UI tag editor dialog opens', await cdp.waitFor('.el-dialog__body .ti-input', 6000));
      await wait(400);
      shots.push(await cdp.screenshot('08-tag-editor.png'));
      await cdp.run(`document.querySelector('.el-dialog__headerbtn').click()`);
    } else {
      check('UI media table renders empty state', await cdp.waitFor('.el-table', 4000), 'no media rows to edit');
    }

    // 9. Secondary routes
    for (const [route, selector, label] of [
      ['/about', '.markdown-body', 'About'],
      ['/api', '.markdown-body', 'API docs'],
      ['/users', '.el-table', 'Admin users'],
      ['/alert-center', '.summary-row', 'Alert center'],
    ]) {
      await cdp.navigate(`${BASE}${route}`);
      check(`UI ${label} page rendered`, await cdp.waitFor(selector, 6000));
    }

    // 9a. Legacy route compatibility and brand link back to Home
    for (const [legacy, expected] of [
      ['/vms', '/'],
      ['/vms/media', '/media'],
      ['/vms/alerts', '/alert-center'],
      ['/vms/setting', '/setting'],
      ['/admin/user', '/users'],
    ]) {
      await cdp.navigate(`${BASE}${legacy}`);
      await wait(400);
      const pathname = await cdp.run('location.pathname');
      check(`Legacy route ${legacy} redirects to ${expected}`, pathname === expected, `path=${pathname}`);
    }
    await cdp.navigate(`${BASE}/media`);
    await cdp.waitFor('.sf-brand', 6000);
    await cdp.run(`document.querySelector('.sf-brand').click()`);
    await wait(400);
    check('Brand logo returns to Home', (await cdp.run('location.pathname')) === '/');

    // 9b. Consistent button sizing on primary pages
    for (const route of ['/', '/alert-center']) {
      await cdp.navigate(`${BASE}${route}`);
      await cdp.waitFor('.page-title, .stat-card', 8000);
      await wait(400);
      const heights = await cdp.run(`(() => [...new Set([...document.querySelectorAll('.el-button')]
        .filter((b) => { const r = b.getBoundingClientRect(); return r.width > 0 && r.height > 0; })
        .map((b) => Math.round(b.getBoundingClientRect().height)))])()`);
      check(`Buttons use one height on ${route}`, heights.every((h) => h === 32), `heights=${JSON.stringify(heights)}`);
    }

    // 10. PDF report from dashboard
    await cdp.navigate(`${BASE}/`);
    await cdp.waitFor('.stat-card');
    await wait(800);
    const pdfFile = await cdp.pdf('e2e-report.pdf');
    if (pdfFile) {
      shots.push(pdfFile);
      check('PDF report generated', fs.statSync(pdfFile).size > 1000, path.basename(pdfFile));
    }

    // 11. Mobile layout & navigation drawer
    await cdp.send('Emulation.setDeviceMetricsOverride', {
      width: 390,
      height: 844,
      deviceScaleFactor: 1,
      mobile: true,
    });
    for (const [route, selector] of [
      ['/', '.stat-card'],
      ['/media', '.media-card'],
      ['/scanner', '.el-table'],
      ['/setting', '.setting-page'],
      ['/alert-center', '.summary-row'],
    ]) {
      await cdp.navigate(`${BASE}${route}`);
      await cdp.waitFor(selector, 8000);
      await wait(300);
      const overflow = await cdp.run('document.documentElement.scrollWidth - window.innerWidth');
      check(`Mobile layout has no horizontal overflow on ${route}`, overflow <= 1, `overflow=${overflow}px`);
    }
    // Media cards replace the wide table on small screens
    await cdp.navigate(`${BASE}/media`);
    await cdp.waitFor('.media-card', 8000);
    const cardState = await cdp.run(`(() => {
      const table = document.querySelector('.table-container > .el-table');
      const cards = document.querySelectorAll('.media-card');
      const copy = document.querySelector('.media-card-copy');
      return {
        tableHidden: !table || getComputedStyle(table).display === 'none',
        cards: cards.length,
        copyVisible: Boolean(copy && copy.getBoundingClientRect().width > 0),
      };
    })()`);
    check('Mobile media cards replace table with copy action', cardState.tableHidden && cardState.cards > 0 && cardState.copyVisible, JSON.stringify(cardState));
    if (cardState.cards > 0) {
      await cdp.run(`document.querySelector('.media-card-btn').click()`);
      check('Mobile media preview expands', await cdp.waitFor('.media-card-video', 4000));
      shots.push(await cdp.screenshot('11-mobile-media.png'));
    }
    await cdp.navigate(`${BASE}/`);
    await cdp.waitFor('.stat-card');
    const menuVisible = await cdp.run(`(() => {
      const b = document.querySelector('.sf-menu-btn');
      if (!b) return false;
      const r = b.getBoundingClientRect();
      return getComputedStyle(b).display !== 'none' && r.width > 0;
    })()`);
    check('Mobile menu button visible', menuVisible);
    if (menuVisible) {
      await cdp.run(`document.querySelector('.sf-menu-btn').click()`);
      await wait(350);
      const drawerOpen = await cdp.run(`(() => {
        const s = document.querySelector('.sf-mobile-nav');
        return Boolean(s && s.classList.contains('is-open'));
      })()`);
      check('Mobile nav drawer opens', drawerOpen);
      shots.push(await cdp.screenshot('09-mobile-nav.png'));
      await cdp.run(`(() => {
        const head = document.querySelector('.sf-mobile-group-head');
        if (head) head.click();
      })()`);
      await wait(250);
      await cdp.run(`(() => {
        const item = [...document.querySelectorAll('.sf-mobile-nav .sf-nav-item')].find((a) => a.getAttribute('href') === '/scanner');
        if (item) item.click();
      })()`);
      await wait(600);
      const navClosed = await cdp.run(`(() => {
        const s = document.querySelector('.sf-mobile-nav');
        return Boolean(s && !s.classList.contains('is-open')) && location.pathname === '/scanner';
      })()`);
      check('Mobile nav drawer closes after navigation', navClosed);
      shots.push(await cdp.screenshot('10-mobile-scan.png'));
    }

    if (WITH_ARTIFACTS) {
      fs.writeFileSync(
        path.join(reports, 'e2e-results.json'),
        JSON.stringify({ url: BASE, timestamp: new Date().toISOString(), results, artifacts: shots.filter(Boolean) }, null, 2)
      );
    }

    const failed = results.filter((r) => !r.ok);
    console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
    if (WITH_ARTIFACTS) console.log(`Screenshots & PDF: ${reports}`);
    if (failed.length) process.exitCode = 1;
  } finally {
    if (cdp) cdp.close();
    chrome.kill('SIGTERM');
  }
}

main().catch((err) => {
  console.error('E2E ERROR:', err);
  process.exitCode = 1;
});

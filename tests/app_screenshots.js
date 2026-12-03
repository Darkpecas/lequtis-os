// Evidence run for the phone app: real server, sample kernel DB, iPhone viewport.
// Usage: node tests/app_screenshots.js   (needs Playwright; run from repo root)
const { chromium } = require('playwright');
const { spawn, execFileSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const OUT = path.join(ROOT, 'docs', 'evidence', 'app');
const PORT = 8791;
const PIN = '482916';
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'lq-app-'));
const env = {
  ...process.env,
  LEQUTIS_DB: path.join(tmp, 'sample.db'),
  LEQUTIS_ARTIFACT_ROOT: path.join(tmp, 'artifacts'),
  LEQUTIS_APP_PIN_FILE: path.join(tmp, 'pin'),
};
const py = (args, opts = {}) => execFileSync('python3', args, { cwd: ROOT, env, ...opts });

function seed() {
  py(['core/lequtis.py', 'init']);
  py(['core/lequtis.py', 'remember', 'Client prefers matt white stretch ceilings in the Dublin 1 apartment.']);
  py(['core/lequtis.py', 'remember', 'Margin target is 100% cost recovery plus 22% on supply.']);
  py(['core/lequtis.py', 'remember', '<img src=x onerror=alert(1)> must render as plain text']);
  py(['core/lequtis.py', 'goal', 'Draft the quote template for stretch ceiling jobs']);
  py(['core/lequtis.py', 'goal', 'Review supplier price list for Q1']);
  py(['core/lequtis.py', 'heartbeat']);
  py(['-c', `from app.auth import set_pin; set_pin("${env.LEQUTIS_APP_PIN_FILE}", "${PIN}")`]);
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  seed();
  const server = spawn('python3', ['-m', 'app.server', '--port', String(PORT)], { cwd: ROOT, env, stdio: 'inherit' });
  await new Promise((r) => setTimeout(r, 1500));
  const browser = await chromium.launch();
  const failures = [];
  try {
    for (const scheme of ['light', 'dark']) {
      const ctx = await browser.newContext({
        viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, colorScheme: scheme,
        isMobile: true, hasTouch: true,
      });
      const page = await ctx.newPage();
      const errors = [];
      page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
      page.on('pageerror', (e) => errors.push(String(e)));
      await page.goto(`http://127.0.0.1:${PORT}/`);
      await page.waitForSelector('#pin-input');
      await page.screenshot({ path: path.join(OUT, `pin-${scheme}.png`) });

      await page.fill('#pin-input', '000000');
      await page.click('#pin-submit');
      await page.waitForSelector('#pin-error:not([hidden])');
      errors.length = 0; // the browser logs the deliberate wrong-PIN 401 as a console error

      await page.fill('#pin-input', PIN);
      await page.click('#pin-submit');
      await page.waitForSelector('[data-tab="today"]');
      for (const tab of ['today', 'memory', 'evidence', 'status']) {
        await page.click(`[data-tab="${tab}"]`);
        if (tab === 'memory') {
          await page.fill('#memory-q', '100%');
          await page.waitForSelector('#memory-results .card');
        }
        await page.waitForSelector(`#view-${tab}:not([hidden]) .card`);
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
        if (overflow) failures.push(`${scheme}/${tab}: horizontal scroll`);
        const small = await page.evaluate(() =>
          [...document.querySelectorAll('button, input')].filter((e) => e.offsetParent && e.getBoundingClientRect().height < 44).length);
        if (small) failures.push(`${scheme}/${tab}: ${small} touch targets under 44px`);
        await page.screenshot({ path: path.join(OUT, `${tab}-${scheme}.png`) });
      }
      await page.click('[data-tab="evidence"]');
      const chain = await page.textContent('#chain-badge');
      if (!/verified/i.test(chain)) failures.push(`${scheme}: chain badge says "${chain}"`);
      const memText = await page.evaluate(() => document.body.innerHTML.includes('<img'));
      if (memText) failures.push(`${scheme}: unexpected <img> injected`);
      if (errors.length) failures.push(`${scheme}: console errors: ${errors.join(' | ')}`);
      await ctx.close();
    }
  } catch (e) {
    failures.push(String(e).split('\n')[0]);
  } finally {
    await browser.close();
    server.kill();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  if (failures.length) { console.error('FAIL\n' + failures.join('\n')); process.exit(1); }
  console.log('PASS: 5 screens x light/dark, no overflow, no console errors, targets >= 44px');
})();

// Browser smoke test of the ESP8266 web pages against test/mock_device.py.
// Run: python3 test/mock_device.py 8266 &  then  node test/smoke.mjs
// Uses the system Chrome (CHROME env var to override).
import { chromium } from 'playwright-core';

const BASE = process.env.BASE || 'http://127.0.0.1:8266';
const results = [];
const check = (name, ok, extra = '') => { results.push({ name, ok }); console.log((ok ? 'PASS ' : 'FAIL ') + name + (extra ? ' — ' + extra : '')); };

const browser = await chromium.launch({ executablePath: process.env.CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
try {
  // ---------- desktop ----------
  const page = await browser.newPage({ viewport: { width: 1280, height: 860 } });
  const errors = [];
  page.on('pageerror', e => errors.push(String(e)));
  page.on('console', m => { if (m.type() === 'error' && !/404|Failed to load resource/.test(m.text())) errors.push(m.text()); });
  await fetch(BASE + '/mock/inverter?online=1');
  await page.goto(BASE + '/#spotvalues');
  await page.waitForSelector('#navbar', { timeout: 15000 });
  await page.waitForTimeout(2500);

  const nav = await page.$$eval('#navbar nav .tablink, #navbar nav button', els => els.map(e => e.textContent.trim()).filter(Boolean));
  check('app loads with navbar', nav.length > 5, nav.join(', '));
  check('Plot tab hidden (no Chart.js)', !nav.some(t => /^Plot$/.test(t)));
  check('Spot values tab present', nav.some(t => /Spot Values/.test(t)));

  const body = await page.textContent('body');
  check('status bitmask shown as several flags', /UdcBelowUdcSw/.test(body) && /EmcyStop/.test(body) && /MProt/.test(body));
  check('no comms-error bar while inverter answers', !(await page.isVisible('#communication-error-bar')));

  // Parameters: search and set a value
  await page.goto(BASE + '/#parameters');
  await page.waitForSelector('input[placeholder="Search parameters..."]', { timeout: 10000 });
  await page.fill('input[placeholder="Search parameters..."]', 'fweak');
  await page.waitForTimeout(500);
  const ptext = await page.textContent('#content-wrapper');
  check('parameter search finds fweak', /fweak/.test(ptext) && !/udcmin/.test(ptext));
  const input = await page.$('input[type="number"]');
  if (input) {
    await input.fill('70');
    await input.press('Enter');
    await page.waitForTimeout(1200);
    const log = await (await fetch(BASE + '/mock/log')).json();
    check('editing a parameter sends "set fweak 70"', log.some(c => /^set fweak 70/.test(c)), JSON.stringify(log));
  } else check('editing a parameter sends set', false, 'no number input found');

  // Settings: CAN, users, MQTT hidden; ESP8266 UART presets offered
  await page.goto(BASE + '/#settings');
  await page.waitForTimeout(1500);
  const stext = await page.textContent('#content-wrapper');
  check('settings: no CAN Bus option', !(await page.$('#iface-seg button:has-text("CAN Bus")')));
  check('settings: no Users & Access tab', !(await page.$('#settings-users-tab')));
  check('settings: no MQTT card', !/MQTT/.test(stext));
  const presets = await page.$$eval('#uart-board-preset option', o => o.map(x => x.textContent));
  check('settings: ESP8266 UART presets', presets.some(p => /ESP8266 UART0 swapped/.test(p)), presets.join(' | '));

  // Update: ESP8266 buttons, no GitHub OTA images
  await page.goto(BASE + '/#update');
  await page.waitForTimeout(800);
  const utext = await page.textContent('#content-wrapper');
  check('update: firmware and littlefs buttons', /Install firmware_\*\.bin/.test(utext) && /Install littlefs_\*\.bin/.test(utext));
  check('update: no ESP32 GitHub release box', !/Install OTA image from file/.test(utext) && !/Get releases/.test(utext));

  // Inverter firmware update over UART: upload, then one request per 1 KB page
  await fetch(BASE + '/mock/clearlog');
  const [chooser] = await Promise.all([page.waitForEvent('filechooser'), page.click('label[for="update-firmware-file"]')]);
  page.once('dialog', d => d.accept());
  await chooser.setFiles({ name: 'stm32_foc.bin', mimeType: 'application/octet-stream', buffer: Buffer.alloc(3000, 0x5a) });
  let fwlog = [];
  for (let i = 0; i < 20; i++) {
    await page.waitForTimeout(500);
    fwlog = (await (await fetch(BASE + '/mock/log')).json()).filter(c => c.startsWith('fwupdate'));
    if (fwlog.includes('fwupdate 2/3')) break;
  }
  check('inverter update walks reset + 3 pages', ['fwupdate -1/3', 'fwupdate 0/3', 'fwupdate 1/3', 'fwupdate 2/3'].every(x => fwlog.includes(x)), fwlog.join(', '));
  await page.waitForTimeout(800);
  check('inverter update reports Done', /Done!/.test(await page.textContent('#content-wrapper')));

  // Dashboard: no CAN sender, module named correctly
  await page.goto(BASE + '/#dashboard');
  await page.waitForTimeout(1500);
  const dtext = await page.textContent('#content-wrapper');
  check('dashboard: no CAN frame sender', !/CAN Message/i.test(dtext));
  check('dashboard: "Reboot Wi-Fi module" button', /Reboot Wi-Fi module/.test(dtext) && !/Reboot ESP32/.test(dtext));

  // Support credits
  await page.goto(BASE + '/#support');
  await page.waitForTimeout(500);
  const sup = await page.textContent('#content-wrapper');
  check('support: credits both projects', /jsphuebner|Johannes Huebner/.test(sup) && /wjcloudy/.test(sup));

  // Comms error indicator when the inverter stops answering
  await page.goto(BASE + '/#spotvalues');
  await page.waitForTimeout(1500);
  await fetch(BASE + '/mock/inverter?online=0');
  let shown = false;
  for (let i = 0; i < 20 && !shown; i++) { await page.waitForTimeout(1000); shown = await page.isVisible('#communication-error-bar'); }
  check('comms-error bar appears when the inverter is silent', shown);
  await fetch(BASE + '/mock/inverter?online=1');
  let cleared = false;
  for (let i = 0; i < 15 && !cleared; i++) { await page.waitForTimeout(1000); cleared = !(await page.isVisible('#communication-error-bar')); }
  check('comms-error bar clears when it answers again', cleared);

  check('no JavaScript errors (desktop)', errors.length === 0, errors.slice(0, 3).join(' / '));

  // ---------- no inverter (USB power, serial unplugged) ----------
  // Damien's first bench test: the STM is not on the UART. The old Johannes
  // pages leave a "New CAN Mapping" overlay in the HTML, and with no reply
  // it can sit open over the page. Ours must load cleanly without it.
  await fetch(BASE + '/mock/inverter?online=0');
  const offline = await browser.newPage({ viewport: { width: 1280, height: 860 } });
  const oerr = [];
  offline.on('pageerror', e => oerr.push(String(e)));
  await offline.goto(BASE + '/');
  await offline.waitForSelector('#navbar', { timeout: 15000 });
  let bar = false;
  for (let i = 0; i < 20 && !bar; i++) { await offline.waitForTimeout(1000); bar = await offline.isVisible('#communication-error-bar'); }
  check('no-STM: comms-error bar shown on load', bar);
  const overlayVisible = await offline.evaluate(() => {
    const els = [...document.querySelectorAll('.modal-overlay, #can-mapping-modal-overlay')];
    return els.some(el => {
      const s = getComputedStyle(el);
      const r = el.getBoundingClientRect();
      return s.display !== 'none' && s.visibility !== 'hidden' && r.width > 0 && r.height > 0;
    });
  });
  check('no-STM: no modal overlay on load', !overlayVisible);
  const otext = await offline.textContent('body');
  check('no-STM: not the old New CAN Mapping popup', !/Save CAN mapping/i.test(otext) && !/New CAN Mapping/i.test(otext));
  // Change tab in-page so the comms-error state is kept (a full reload would hide the bar until two more failed fetches).
  await offline.evaluate(() => { location.hash = 'settings'; });
  await offline.waitForTimeout(800);
  check('no-STM: Settings / Wi-Fi reachable with no STM', /Save AP settings/.test(await offline.textContent('#content-wrapper')));
  const navClear = await offline.evaluate(() => {
    const nav = document.querySelector('#navbar');
    const barEl = document.getElementById('communication-error-bar');
    if (!nav || !barEl || getComputedStyle(barEl).display === 'none') return false;
    const nr = nav.getBoundingClientRect(), br = barEl.getBoundingClientRect();
    return nr.width > 0 && br.left >= nr.right - 2;
  });
  check('no-STM: comms bar does not cover the navbar', navClear);
  await offline.evaluate(() => { location.hash = 'update'; });
  await offline.waitForTimeout(800);
  const uoff = await offline.textContent('#content-wrapper');
  check('no-STM: Update page reachable with no STM', /Install firmware_\*\.bin/.test(uoff) && /Install littlefs_\*\.bin/.test(uoff));
  check('no-STM: no JavaScript errors', oerr.length === 0, oerr.slice(0, 3).join(' / '));
  await offline.close();
  await fetch(BASE + '/mock/inverter?online=1');

  // ---------- phone ----------
  const phone = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const perr = [];
  phone.on('pageerror', e => perr.push(String(e)));
  await phone.goto(BASE + '/#spotvalues');
  await phone.waitForSelector('#bottombar', { timeout: 15000 });
  await phone.waitForTimeout(2000);
  check('phone: bottom bar visible', await phone.isVisible('#bottombar'));
  const overflow = await phone.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  check('phone: no sideways scrolling', overflow <= 1, 'overflow ' + overflow + 'px');
  await phone.click('#bottombar-more');
  await phone.waitForTimeout(500);
  check('phone: More opens the menu', await phone.evaluate(() => document.body.classList.contains('nav-open')));
  await phone.screenshot({ path: new URL('./phone-spotvalues.png', import.meta.url).pathname });
  check('no JavaScript errors (phone)', perr.length === 0, perr.slice(0, 3).join(' / '));
  await page.goto(BASE + '/#dashboard');
  await page.waitForTimeout(2500);
  await page.screenshot({ path: new URL('./desktop-dashboard.png', import.meta.url).pathname });
} finally {
  await browser.close();
}
const failed = results.filter(r => !r.ok).length;
console.log(`\n${results.length - failed}/${results.length} checks passed`);
process.exit(failed ? 1 : 0);

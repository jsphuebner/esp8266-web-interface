#!/usr/bin/env python3
"""
Make the ESP8266 web pages from wjcloudy's ESP32 web interface.

Plain-English summary
---------------------
The ESP32 interface (https://github.com/wjcloudy/esp32-web-interface) is a
Preact app in data/. It already copes well with "missing" features: if the
device has no sign-in, no live stream port and no CAN, it falls back to the
plain UART behaviour. So we keep it almost word for word and only:

  * leave out the heavy files (fonts, Chart.js, example pictures, big icon),
  * hide the controls that make no sense on an ESP8266 (CAN, users, MQTT),
  * swap the ESP32 "update from GitHub" box for the ESP8266 /update page,
  * hide the Plot tab unless chart.min.js.gz has been uploaded,
  * add ESP8266 UART pin presets and a clearer comms-error message,
  * credit both projects on the Support page.

Every edit below is an exact text replacement. If the upstream file changes
and a replacement no longer matches, the script stops instead of guessing.

Usage:  python3 tools/patch_ui.py <path to wjcloudy esp32-web-interface/data>
Output: ui/  (plain sources; tools/build_data.py gzips them into data/)

Copyright (C) 2026 contributors to this ESP8266 port.
Derived from esp32-web-interface by Johannes Huebner and wjcloudy.
GPL-3.0-or-later, see LICENSE.
"""
import gzip
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "ui")

# Files copied unchanged (raw source, or the .gz when upstream only ships that)
COPY = [
    "preact.umd.js", "preact-hooks.umd.js", "htm.umd.js",
    "docstrings.js", "nosleep.js", "inverter.js",
    "favicon.svg", "icon-180.png", "sw.js",
    "gauges-sample.json", "syncofs.html", "remote.html",
]

# Upstream ships these two only as .gz. We keep them as plain text in ui/ so
# the repository holds no compressed files; tools/build_data.py gzips them again.
UNZIP = ["gridstack-all.js.gz", "gridstack.min.css.gz"]


def patch(text, old, new, name, count=1):
    n = text.count(old)
    if n != count:
        sys.exit("patch_ui: '%s' expected %d match(es), found %d:\n%s" % (name, count, n, old[:200]))
    return text.replace(old, new)


def main(src):
    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    for f in COPY:
        shutil.copy2(os.path.join(src, f), os.path.join(OUT, f))
    for f in UNZIP:
        with gzip.open(os.path.join(src, f), "rb") as zin, open(os.path.join(OUT, f[:-3]), "wb") as out:
            shutil.copyfileobj(zin, out)

    # ---------- index.html: drop nothing that breaks if missing ----------
    # chart.min.js stays referenced on purpose: upload chart.min.js.gz from
    # the Files page and the Plot tab comes back. A missing file is just a 404.
    with open(os.path.join(src, "index.html"), encoding="utf-8") as fh:
        idx = fh.read()
    idx = patch(idx, "<title>OI Web Interface</title>",
                "<title>OI Web Interface (ESP8266)</title>", "title")
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(idx)

    # ---------- manifest.json: no 512 px icon on the ESP8266 ----------
    with open(os.path.join(src, "manifest.json"), encoding="utf-8") as fh:
        man = fh.read()
    man = patch(man, ',\n    { "src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable" }',
                "", "manifest icon-512")
    with open(os.path.join(OUT, "manifest.json"), "w", encoding="utf-8") as fh:
        fh.write(man)

    # ---------- style.css: system fonts instead of 85 KB of web fonts ----------
    with open(os.path.join(src, "style.css"), encoding="utf-8") as fh:
        css = fh.read()
    css = patch(css, '''@font-face {
  font-family: "Inter Tight"; font-style: normal; font-weight: 100 900; font-display: swap;
  src: url("fonts/intertight.woff2") format("woff2");
}
@font-face {
  font-family: "JetBrains Mono"; font-style: normal; font-weight: 100 800; font-display: swap;
  src: url("fonts/jbmono.woff2") format("woff2");
}
''', "/* ESP8266 build: the bundled web fonts are left out to save space; the\n   font stacks below fall back to the system fonts. */\n", "fonts")
    css = patch(css, """  background: rgba(0,0,0,.5); backdrop-filter: blur(4px);
  display: flex; align-items: center; justify-content: center;
""", """  background: rgba(0,0,0,.5); backdrop-filter: blur(4px);
  /* Hidden until a Modal sets display:flex inline. Leave this as none so
     any leftover overlay markup cannot sit open over the page. */
  display: none; align-items: center; justify-content: center;
""", "modal overlay hidden")
    with open(os.path.join(OUT, "style.css"), "w", encoding="utf-8") as fh:
        fh.write(css)

    # ---------- app.js ----------
    with open(os.path.join(src, "app.js"), encoding="utf-8") as fh:
        js = fh.read()

    js = patch(js, "const html = htm.bind(h);\n",
               "const html = htm.bind(h);\n\n"
               "// ESP8266 build (UART only). Hides what this chip can't do: CAN bus,\n"
               "// user accounts, MQTT and the ESP32 update-from-GitHub images.\n"
               "const OI_LITE = true;\n", "lite flag")

    js = patch(js, "return { version: '', repo: '', target: 'esp32' };",
               "return { version: '', repo: '', target: 'esp8266' };", "otainfo default")

    # No daily GitHub release check: wjcloudy's releases are ESP32 images
    js = patch(js, "function refreshUpdateTag(dispatch, force) {\n",
               "function refreshUpdateTag(dispatch, force) {\n"
               "  if (OI_LITE) return Promise.resolve(); // ESP8266: no ESP32 release images to offer\n",
               "update check")

    # Plot needs Chart.js, which isn't shipped: hide the tab unless it's been uploaded
    js = patch(js, "const tabGroupOf = (id) =>",
               "// Plot needs Chart.js. The ESP8266 image leaves it out to save space;\n"
               "// upload chart.min.js.gz on the Files page and the tab appears.\n"
               "const tabAvailable = (t) => !!t && (t.id !== 'plot' || typeof Chart !== 'undefined');\n"
               "const tabGroupOf = (id) =>", "tabAvailable")
    js = patch(js, "${ids.map(id => tabs.find(t => t.id === id)).filter(Boolean).map(t => html`",
               "${ids.map(id => tabs.find(t => t.id === id)).filter(tabAvailable).map(t => html`",
               "nav filter")

    # Clearer comms-error bar (issue #23 on the old ESP8266 interface)
    js = patch(js, "<p>Communication problem between ESP and STM</p>",
               "<p>No reply from the inverter/VCU. Check the serial wiring (TX to RX, RX to TX, GND) and that the board is powered.</p>",
               "comms bar")

    # ESP8266 UART pin presets (UART0, or UART0 swapped onto GPIO15/13)
    js = patch(js, "  { id: 'esp32-uart0', name: 'ESP32 default UART0 (TX1 / RX3)', arch: 'esp32', rx: 3, tx: 1 },\n",
               "  { id: 'esp32-uart0', name: 'ESP32 default UART0 (TX1 / RX3)', arch: 'esp32', rx: 3, tx: 1 },\n"
               "  { id: 'esp8266-uart0', name: 'ESP8266 UART0 (TX GPIO1 / RX GPIO3)', arch: 'esp8266', rx: 3, tx: 1 },\n"
               "  { id: 'esp8266-swap', name: 'ESP8266 UART0 swapped (TX GPIO15 / RX GPIO13)', arch: 'esp8266', rx: 13, tx: 15 },\n",
               "uart presets")
    js = patch(js, "Serial pins to the inverter/VCU. Wemos + OpenInverter/ZombieVerter use TX=3, RX=1. Press <b>Save</b> to apply.",
               "${OI_LITE ? html`Serial pins to the inverter/VCU at 115200 baud. The ESP8266 offers two choices only: the normal UART0 pins (TX GPIO1, RX GPIO3) or the swapped pair (TX GPIO15, RX GPIO13). Press <b>Save</b> to apply.` : html`Serial pins to the inverter/VCU. Wemos + OpenInverter/ZombieVerter use TX=3, RX=1. Press <b>Save</b> to apply.`}",
               "uart help")

    # Settings: no CAN, no users, no MQTT
    js = patch(js, "<button class=${canMode ? 'sel' : ''} onclick=${() => setCanMode(true)}>CAN Bus</button>",
               "${!OI_LITE && html`<button class=${canMode ? 'sel' : ''} onclick=${() => setCanMode(true)}>CAN Bus</button>`}",
               "can button")
    js = patch(js, "<button id=\"settings-users-tab\" class=\"page-pill ${subTab === 'users' ? 'active' : ''}\" onclick=${() => pickSubTab('users')}>Users & Access</button>",
               "${!OI_LITE && html`<button id=\"settings-users-tab\" class=\"page-pill ${subTab === 'users' ? 'active' : ''}\" onclick=${() => pickSubTab('users')}>Users & Access</button>`}",
               "users tab")
    js = patch(js, "${subTab === 'users' && html`<${UsersPanel} />`}",
               "${subTab === 'users' && !OI_LITE && html`<${UsersPanel} />`}", "users panel")
    js = patch(js, "        <${MqttCard} />\n",
               "        ${!OI_LITE && html`<${MqttCard} />`}\n", "mqtt card")

    # Update page: ESP8266 firmware and web pages go through /update
    js = patch(js, "  const espOtaRef = useRef(null);\n",
               "  const espOtaRef = useRef(null);\n"
               "  const fsOtaRef = useRef(null); // ESP8266: web pages image (littlefs_*.bin)\n",
               "fs ref")
    js = patch(js, "  return html`\n    <div id=\"update\" class=\"tabdiv main-content\" style=\"display:flex\">",
               r'''  // ESP8266: send firmware_*.bin or littlefs_*.bin to the core's /update
  // page (ESP8266HTTPUpdateServer). The module reboots when it's done.
  const flash8266 = (file, field) => new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', '/update');
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) setProgress(Math.round(100 * e.loaded / e.total)); };
    xhr.onload = () => (xhr.status === 200 && /success/i.test(xhr.responseText)) ? resolve()
      : reject(new Error((xhr.responseText || '').replace(/<[^>]*>/g, ' ').trim() || ('HTTP ' + xhr.status)));
    xhr.onerror = () => reject(new Error('Connection lost during upload'));
    const fd = new FormData();
    fd.append(field, file, file.name);
    xhr.send(fd);
  });
  const install8266 = async (kind) => {
    const ref = kind === 'fs' ? fsOtaRef : espOtaRef;
    const file = ref.current?.files?.[0];
    if (ref.current) ref.current.value = '';
    if (!file) return;
    const want = kind === 'fs' ? /littlefs/i : /firmware/i;
    const what = kind === 'fs' ? 'web pages (filesystem)' : 'ESP8266 firmware';
    const warn = want.test(file.name) ? '' : '\n\nWARNING: the file name does not look like ' + (kind === 'fs' ? 'littlefs_*.bin' : 'firmware_*.bin') + '.';
    const fsNote = kind === 'fs' ? '\n\nThis replaces every file on the module. Your layouts (gauges, presets, favourites) are backed up in this browser first and put back after the reboot.' : '';
    if (!confirm('Update the ' + what + ' from "' + file.name + '"?' + warn + fsNote + '\n\nThe module reboots when done.')) return;
    setUpdating(true); setProgress(0);
    if (kind === 'fs') {
      setUpdateMsg('Backing up your layouts...');
      if (await stashFilesForUpdate() < 0 && !confirm('Could not back up your layouts in this browser. Continue anyway?')) { setUpdating(false); return; }
    }
    setUpdateMsg('Uploading ' + what + '...');
    dispatch({ type: 'SET_LOGGING', payload: true }); // pause polling during the upload
    try {
      await flash8266(file, kind === 'fs' ? 'filesystem' : 'firmware');
      setProgress(100);
      setUpdateMsg('Done — rebooting, reloading shortly...');
      setTimeout(() => location.reload(), 9000);
    } catch (e) {
      setUpdateMsg('Error: ' + e.message);
      dispatch({ type: 'SET_LOGGING', payload: false });
      setTimeout(() => setUpdating(false), 5000);
    }
  };

  return html`
    <div id="update" class="tabdiv main-content" style="display:flex">''', "flash8266")

    old_web = js[js.index('        <h3 class="underline">Web Interface</h3>\n        ${updateNewer && html`'):
                 js.index("        ${updating && html`\n          <div id=\"progress\" class=\"graph\">")]
    js = patch(js, old_web, r'''        <h3 class="underline">This ESP8266 module</h3>
        <button onclick=${exportUiSettings} title="Download a backup of your layouts and preferences"><${Icon} n="download" />Export settings (backup)</button>
        <div class="flex-break"></div>
        <form enctype="multipart/form-data">
          <input id="esp-fw-file" type="file" accept=".bin,.bin.gz" ref=${espOtaRef} hidden onchange=${() => install8266('fw')} />
          <label class="butt" for="esp-fw-file"><${Icon} n="upload" />Install firmware_*.bin</label>
        </form>
        <form enctype="multipart/form-data">
          <input id="esp-fs-file" type="file" accept=".bin" ref=${fsOtaRef} hidden onchange=${() => install8266('fs')} />
          <label class="butt" for="esp-fs-file"><${Icon} n="upload" />Install littlefs_*.bin (web pages)</label>
        </form>
        <form id="uploadform" enctype="multipart/form-data">
          <input id="updatefile" name="updatefile" type="file" ref=${webFileRef} hidden onchange=${uploadWebFile} />
          <label class="butt" for="updatefile"><${Icon} n="upload" />Upload single file</label>
        </form>
        <div class="flex-break"></div>
''', "web block")

    old_help = js[js.index('        <div class="dash-box compact">\n          <h3>Web Interface</h3>\n          <p>Updates <b>this ESP32 module</b>'):
                  js.index("// ==================== Plot ====================")]
    js = patch(js, old_help, r'''        <div class="dash-box compact">
          <h3>This ESP8266 module</h3>
          <p>Updates <b>this Wi-Fi module</b>. The firmware and the web pages are two separate files:
          <code>firmware_4mb.bin</code> / <code>littlefs_4mb.bin</code> for 4 MB boards (D1 mini, ESP-12E/F),
          <code>firmware_2mb.bin</code> / <code>littlefs_2mb.bin</code> for 2 MB boards. Use the pair for your board, and update the firmware first.</p>
          <p>Wi-Fi and device settings live outside the web-pages area, so they survive both updates. Your layouts are backed up in this browser before a web-pages update and put back afterwards; <b>Export settings (backup)</b> is still worth doing first.</p>
          <p>The same files can be sent from a computer with <code>curl -F "firmware=@firmware_4mb.bin" http://inverter.local/update</code> (or <code>filesystem=@littlefs_4mb.bin</code>). If an update fails, flash over USB again — see FLASHING.md.</p>
          <p style="font-size:.8rem;color:var(--text3);margin:0">Plotting is left out to save space. To turn the Plot tab on, upload <code>chart.min.js.gz</code> with <b>Upload single file</b> (about 66 KB).</p>
        </div>
      </div>
    </div>
  `;
};

''', "help block")

    # Dashboard: no CAN frame sender on a UART-only module; name the module right
    js = patch(js, "      { type: 'cansend', x: 0, y: 7, w: 10, h: 2 },\n",
               "      ...(OI_LITE ? [] : [{ type: 'cansend', x: 0, y: 7, w: 10, h: 2 }]),\n", "default dash")
    js = patch(js, "if (!state.canMode) return html`<h3>CAN Message</h3><p class=\"widget-note\">Sends a raw CAN frame. Available in CAN mode.</p>`;",
               "if (!state.canMode) return html`<h3>CAN Message</h3><p class=\"widget-note\">${OI_LITE ? 'Not available on the ESP8266 build (UART only).' : 'Sends a raw CAN frame. Available in CAN mode.'}</p>`;",
               "cansend note")
    js = patch(js, '<option value="cansend">CAN frame sender</option>',
               '${!OI_LITE && html`<option value="cansend">CAN frame sender</option>`}', "cansend option")
    js = patch(js, "{ id: 'reboot', label: 'Reboot ESP32', icon: 'power', need: 'admin' },",
               "{ id: 'reboot', label: OI_LITE ? 'Reboot Wi-Fi module' : 'Reboot ESP32', icon: 'power', need: 'admin' },", "reboot label")
    js = patch(js, "confirmAction === 'inverter' ? 'Reset inverter' : 'Reboot ESP32'",
               "confirmAction === 'inverter' ? 'Reset inverter' : (OI_LITE ? 'Reboot Wi-Fi module' : 'Reboot ESP32')", "reboot title")
    js = patch(js, "'This will reboot the ESP32 itself. You will temporarily lose connection to the web interface.'",
               "'This will reboot the ' + (OI_LITE ? 'ESP8266 Wi-Fi module' : 'ESP32') + ' itself. You will temporarily lose connection to the web interface.'", "reboot text")

    # Support: credits
    js = patch(js, '''        <p style="margin:0">A remote session opens in a new tab and lets a helper access your inverter through this device.
        Your device must be connected to both the inverter and the internet.</p>
      </div>
''', '''        <p style="margin:0">A remote session opens in a new tab and lets a helper access your inverter through this device.
        Your device must be connected to both the inverter and the internet.</p>
      </div>
      <div class="dash-box compact" style="margin-top:1rem">
        <h3>About this ESP8266 build</h3>
        <p style="margin:0">A slim, UART-only port. The firmware is based on Johannes Huebner's
        <a href="https://github.com/jsphuebner/esp8266-web-interface">esp8266-web-interface</a>; the web pages are
        wjcloudy's <a href="https://github.com/wjcloudy/esp32-web-interface">esp32-web-interface</a> (itself a fork of Johannes's
        esp32-web-interface), trimmed to fit. Free software under the GNU GPL v3 or later.</p>
      </div>
''', "credits")

    js = patch(js, """const Modal = ({ id, size, title, children, onClose }) => {
  const elRef = useRef(null);
  if (!elRef.current) {
    const el = document.createElement('div');
    el.id = id + '-modal-root';
    document.body.appendChild(el);
    elRef.current = el;
  }
  // Tear the root down only on unmount — recreating it per render flickers
  useEffect(() => () => {
    if (elRef.current) { preact.render(null, elRef.current); document.body.removeChild(elRef.current); elRef.current = null; }
  }, []);
  preact.render(html`
    <div id="${id}-modal-overlay" class="modal-overlay" style="display:flex">
""", """const Modal = ({ id, size, title, children, onClose }) => {
  const elRef = useRef(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  if (!elRef.current) {
    const el = document.createElement('div');
    el.id = id + '-modal-root';
    document.body.appendChild(el);
    elRef.current = el;
  }
  // Tear the root down only on unmount — recreating it per render flickers.
  // Escape and a click on the dimmed backdrop also close it.
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape' && onCloseRef.current) onCloseRef.current(); };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
      if (elRef.current) { preact.render(null, elRef.current); document.body.removeChild(elRef.current); elRef.current = null; }
    };
  }, []);
  const onBackdrop = (e) => { if (e.target === e.currentTarget && onCloseRef.current) onCloseRef.current(); };
  preact.render(html`
    <div id="${id}-modal-overlay" class="modal-overlay" style="display:flex" onclick=${onBackdrop}>
""", "modal close")

    with open(os.path.join(OUT, "app.js"), "w", encoding="utf-8") as fh:
        fh.write(js)
    print("patch_ui: wrote", OUT)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])

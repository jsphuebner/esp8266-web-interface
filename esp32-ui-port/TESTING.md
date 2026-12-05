# Testing

There are two parts. Part 1 is what has been checked on a PC, without hardware. Part 2 is a checklist for the first bench test on a real ESP8266 and inverter, which **has not been done yet**.

## Part 1: checks done without hardware (1–2 December 2026)

### Builds

| Check | Result |
|---|---|
| `pio run -e esp8266_4mb` (espressif8266 4.2.1, Arduino core 3.x) | Builds with no errors. App 379,927 of 1,044,464 bytes (36.4 %), static RAM 32,048 of 81,920 bytes (39.1 %) |
| `pio run -e esp8266_2mb` | Same figures |
| `buildfs` for both | `littlefs_4mb.bin` 2,072,576 bytes, `littlefs_2mb.bin` 499,712 bytes. `mklittlefs -l` lists all 19 files in each |
| Image headers | Both firmware files start with magic `0xE9` and are marked DIO. The flash-size field is 4 MB and 2 MB respectively |
| `sha256sum -c release/SHA256SUMS` (after `python3 tools/release.py`) | All four OK |

### Browser smoke test against a simulated device

`test/mock_device.py` acts like the ESP8266 firmware and a ZombieVerter-style inverter. It serves `data/` gzip-encoded the way the firmware does, and answers `/cmd`, `/settings`, `/wifi`, `/wifi-status`, `/list`, `/edit`, `/fwupdate` and `/update`. Its status parameter has three bits set at once (`4|16|32`), which is the case that hung the old ESP8266 dashboard. `test/smoke.mjs` drives Chrome through the pages.

To run it:

```
cd test && npm install && cd ..
```

```
python3 test/mock_device.py 8266 &
```

```
node test/smoke.mjs
```

The last run gave **25/25 checks passed**:

- The app loads with its navigation bar. Plot is hidden (no Chart.js), and Spot Values is present.
- The status bitmask shows as `UdcBelowUdcSw|EmcyStop|MProt`, on both Spot Values and the dashboard status card.
- There is no comms-error bar while the inverter answers.
- Parameter search finds `fweak`. Editing it sends `set fweak 70` to the inverter.
- Settings has no CAN Bus option, no Users & Access tab and no MQTT card. It does have the two ESP8266 UART presets.
- The Update page has the ESP8266 firmware and web pages buttons, and no ESP32 GitHub release box.
- Inverter update: uploading a 3,000-byte `.bin` walks the bootloader through reset and 3 pages, then shows "Done!".
- The dashboard has no CAN frame sender, and the button is labelled "Reboot Wi-Fi module".
- The Support page credits both projects.
- The comms-error bar appears when the simulated inverter goes silent, and clears when it answers again.
- With the inverter silent from the first load (USB power, no STM): the comms-error bar is shown, no modal overlay is open, the old "New CAN Mapping" popup is not present, Settings (Wi-Fi) and the Update page are reachable, and the bar does not cover the navbar.
- There are no JavaScript errors on desktop or phone.
- On a phone (390 px wide): the bottom tab bar shows, there is no sideways scrolling, and "More" opens the menu.

Screenshots: `test/desktop-dashboard.png` and `test/phone-spotvalues.png`.

### What Part 1 does *not* prove

The simulated device copies the firmware's replies; it does not run the firmware. Everything below involving real timing, real serial data, Wi-Fi or flash writes still needs hardware.

## Part 2: bench checklist for the first hardware test

You need a D1 mini (4 MB) or an Olimex module (2 MB), an OpenInverter board or ZombieVerter you don't mind reflashing, and a second USB-serial adapter on GPIO2 for the debug log (see FLASHING.md, step 9). Tick each item and write down anything odd.

### A. Flashing and first boot

- [ ] Flash as in FLASHING.md step 8. The debug log shows `OpenInverter ESP8266 web interface v0.1.0-esp8266 (4mb)` (or `(2mb)`).
- [ ] The `ESP-xxxxxx` access point appears. `http://192.168.4.1/` loads the dashboard in under about 5 s on first load, and faster on reload thanks to caching.
- [ ] `http://192.168.4.1/wifi-status`: write down `heap_free`, `heap_max_block` and `heap_frag` at idle. Expect `heap_free` of about 38–42 KB.

### B. Serial link to the inverter (115200)

- [ ] With the STM32 connected and powered, Spot Values fill in within one refresh.
- [ ] A multi-bit status shows as several flags, and the dashboard does not hang. To test it, raise more than one condition, for example with low DC voltage and the emergency stop open.
- [ ] Parameters page: change a value. The inverter accepts it (check with a terminal `get`, or by reloading the page).
- [ ] Save to flash (`save`), power-cycle the inverter, and confirm the value stayed.
- [ ] Dashboard terminal: `json`, `errors` and `serial` return complete replies with nothing cut off and no extra echo.
- [ ] Time a full `json` on a ZombieVerter. The README estimates about 2.6 s. Note whether a 3 s refresh keeps up.
- [ ] `/wifi-status` heap during polling: `heap_free` should not keep falling over 10 minutes.
- [ ] Unplug the STM32 TX wire. The red "No reply from the inverter/VCU" bar appears within a refresh or two. Plug it back in and the bar clears by itself.
- [ ] Boards wired to GPIO15/13: choose the swapped preset in Settings, then check the link works after the reboot.

### C. Inverter (STM32) firmware update over serial

Use a known-good inverter firmware `.bin` that you can always reflash by other means.

- [ ] On the Update page, choose the `.bin`. It uploads, the progress bar walks through every page, and the page reports "Done!".
- [ ] The inverter boots the new firmware: the version on the sidebar changes.
- [ ] Try a deliberately wrong file, such as a text file renamed `.bin`. You get a clear error, and the serial link still works afterwards (the port goes back to 8N1).
- [ ] During the update, polling pauses and no stray commands corrupt it.

### D. ESP8266 update over Wi-Fi

- [ ] Update page, "This ESP8266 module": install `firmware_4mb.bin` (or `_2mb`). It reboots and the version still shows.
- [ ] Install `littlefs_…bin` from the same page. Before you do, change a gauge layout and add a favourite. Afterwards both are back.
- [ ] `curl -F "firmware=@firmware_4mb.bin" http://inverter.local/update` works.
- [ ] `curl -F "filesystem=@littlefs_4mb.bin" http://inverter.local/update` works.
- [ ] Settings (device name, UART preset, access point fallback) and Wi-Fi survive both kinds of update.
- [ ] `pio run -e esp8266_4mb -t upload --upload-port inverter.local` (ArduinoOTA) works.

### E. Wi-Fi

- [ ] Settings, Wi-Fi: join your home network. The module gets an IP and `http://inverter.local/` works. After renaming the device, `http://<new-name>.local/` works.
- [ ] Set an access point password of 8 characters or more. The `ESP-xxxxxx` network now asks for it. A password of 1–7 characters is refused with a message.
- [ ] Turn off the home router. Within about 15 s the access point is reachable, and once the router is back, the module rejoins within about 2 minutes.
- [ ] With "Access point only as fallback" on: the access point disappears while on the home network, and comes back if the home network is lost.

### F. Phone

- [ ] On a real phone (iOS Safari and Android Chrome): the bottom tab bar works, no sideways scrolling, gauges are readable, and the screen stays awake on the dashboard if that option is on.

### G. Optional: Plot

- [ ] Upload `chart.min.js.gz` (from wjcloudy's `data/`) on the Files page and reload. The Plot tab appears and plots two values. Watch `heap_free` while it runs.

Report anything that fails with the debug log from GPIO2 and the `/wifi-status` output.

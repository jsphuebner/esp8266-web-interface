# OpenInverter web interface: slim ESP8266 build (UART only)

> This folder sits beside the existing ESP8266 interface in this repository and does not change it. It has its own `platformio.ini`, so build it from inside this folder (`cd esp32-ui-port`). The only edit outside it is one line in the root `platformio.ini` that keeps this folder out of the root build.

This is a web interface for OpenInverter boards (inverters, ZombieVerter VCU and other STM32 boards running OpenInverter firmware) that runs on an **ESP8266** Wi-Fi module. The module talks to the STM32 over its serial port.

It puts the modern interface from **wjcloudy's [esp32-web-interface](https://github.com/wjcloudy/esp32-web-interface)** (v4.29) on top of the proven ESP8266 firmware from **Johannes Huebner's [esp8266-web-interface](https://github.com/jsphuebner/esp8266-web-interface)**. The interface is cut down to what fits and makes sense on an ESP8266.

> Status: **v0.1.0-esp8266, early.** It builds cleanly for both boards and passes a browser test against a simulated device (see `TESTING.md`). It has been flashed to a real ESP8266 module, but the serial link to a real inverter or ZombieVerter has not been confirmed in this write-up yet. `TESTING.md` has the bench checklist.

## What you get

- **Dashboard, Gauges, Spot Values, Data Logger, Parameters, CAN Mapping, Files, Update, Settings, Support**: wjcloudy's pages, nearly unchanged.
- **Serial link at 115200 baud**, 8N1, polled from the browser (default every 3 s, adjustable).
- **Streamed `/cmd` replies.** The ESP8266 forwards the inverter's reply as it arrives instead of holding it in memory. A large `json` reply works without running out of RAM. Brace counting knows when a JSON reply is finished, so it ends early instead of waiting for a timeout.
- **Bitmask status shown properly.** A status like `4|16|32` appears as `UdcBelowUdcSw|EmcyStop|MProt` instead of hanging the dashboard (issues #27 and #29 on the old interface).
- **Parameter search, favourites and a change log**, from wjcloudy's UI.
- **Comms-error indicator.** A red bar says "No reply from the inverter/VCU…" when the STM32 goes quiet, and clears itself when it answers (issue #23 on the old interface).
- **Phone layout** with a bottom tab bar, and no sideways scrolling.
- **Inverter (STM32) firmware update over the serial port**, using Johannes's bootloader protocol: upload a `.bin` on the Update page and it is written page by page.
- **ESP8266 update over Wi-Fi** at `/update` (firmware or web pages). The Update page's "This ESP8266 module" box does the same and keeps your layouts.
- **Wi-Fi**: its own access point (`ESP-xxxxxx`), optionally joining your network as well, with automatic fallback to the access point. Reachable at `http://inverter.local/` through mDNS.
- **Settings survive web-page updates.** They are kept in the EEPROM sector, not in the filesystem.

## What was left out, and why

| Dropped | Why |
|---|---|
| CAN (TWAI) transport and the CAN frame sender | The ESP8266 has no CAN controller. **CAN Mapping stays**, because it configures the inverter's own CAN over the serial link. |
| SD card logging | Not on these modules; too much RAM. |
| MQTT | RAM and code size; not part of the brief. |
| Update from GitHub releases | Needs TLS, which is too heavy for the ESP8266 heap. Use `/update` instead. |
| Users, sign-in and roles | RAM and flash; not part of the brief. |
| Live stream (SSE on port 81) | The UI polls instead. It already falls back to polling when there is no stream port. |
| Plot tab (Chart.js, 200 KB) | It would not fit the 512 KB filesystem with room to spare. **To bring Plot back, upload `chart.min.js.gz` on the Files page.** The tab then reappears. |
| Web fonts, example images, 512 px icon | Size. System fonts are used instead. |
| SWD flashing of the STM32 | ESP32-only hardware feature. Serial bootloader flashing stays. |
| Fast UART (above 115200) | Kept at 115200 for reliability with all STM32 firmware. |

## Files

```
esp32-ui-port/
├── src/main.cpp            the ESP8266 firmware (one file, commented in plain English)
├── platformio.ini          two build environments: esp8266_4mb and esp8266_2mb
├── tools/patch_ui.py       makes ui/ from wjcloudy's data/ with exact, checked edits
├── tools/build_data.py     gzips ui/ into data/ before each PlatformIO build
├── tools/release.py        builds both boards and fills release/
├── ui/                     the patched web pages (plain source, no compressed files)
├── data/                   made by the build: the gzipped pages for the filesystem image (not in git)
├── release/                made by tools/release.py: firmware_4mb.bin, littlefs_4mb.bin,
│                           firmware_2mb.bin, littlefs_2mb.bin, SHA256SUMS, SIZES.txt (not in git)
├── test/                   simulated device and browser smoke test
├── FLASHING.md             full step-by-step flashing guide for Ubuntu
├── TESTING.md              what has been tested, and a bench checklist for hardware
├── LICENSE                 GPL-3.0
└── THIRD_PARTY_NOTICES.md  licences of the bundled JavaScript libraries
```

## Boards and sizes

| | `esp8266_4mb` | `esp8266_2mb` |
|---|---|---|
| Boards | Wemos D1 mini, NodeMCU, ESP-12E/F | Olimex MOD-WIFI-ESP8266 (official OpenInverter module) |
| Flash layout | `eagle.flash.4m2m.ld`: 1 MB app, 2 MB LittleFS | `eagle.flash.2m512.ld`: 1 MB app, 512 KB LittleFS |
| Firmware file | `firmware_4mb.bin`, 384,080 bytes, at `0x0` | `firmware_2mb.bin`, 384,080 bytes, at `0x0` |
| Web pages file | `littlefs_4mb.bin`, 2,072,576 bytes, at `0x200000` | `littlefs_2mb.bin`, 499,712 bytes, at `0x180000` |
| Program size | 379,927 of 1,044,464 bytes (36.4 %) | same |
| Static RAM | 32,048 of 81,920 bytes (39.1 %) | same |
| Web pages content | 19 files, 204 KB gzipped | same (about 40 % of the 512 KB filesystem) |

**Free heap** can only be measured on a device. From the build: about 48 KB is left after static RAM. Expect roughly **38–42 KB free** once Wi-Fi and the web server are running. A real board reports `heap_free`, `heap_max_block` and `heap_frag` at `http://inverter.local/wifi-status`. The `/cmd` streaming means a `json` reply does not use extra heap however large it is. (The ESP32 build has hundreds of KB and buffers the reply.)

## Building

You need Python 3 and PlatformIO (`pipx install platformio`). The ESP8266 toolchain downloads itself on the first build.

1. (Only when updating the UI from upstream.) Regenerate `ui/` from a checkout of wjcloudy's repo:

   ```
   python3 tools/patch_ui.py ../upstream-wjcloudy/data
   ```

   If upstream has changed a line that the script edits, it stops and names the edit rather than producing a broken page.

2. Build the firmware for one board:

   ```
   pio run -e esp8266_4mb
   ```

3. Build its web pages image:

   ```
   pio run -e esp8266_4mb -t buildfs
   ```

4. Or build everything for both boards into `release/`:

   ```
   python3 tools/release.py
   ```

Optional build flag: `-D OI_OTA_PASSWORD=\"secret\"` in `platformio.ini` protects PlatformIO network uploads (ArduinoOTA) with a password.

## Quick start on Ubuntu (build and flash)

No binaries are stored in this repository, so you build them yourself. From the `esp32-ui-port` folder:

1. Install the tools once:

   ```
   sudo apt install pipx python3
   ```

   ```
   pipx ensurepath
   ```

   ```
   pipx install platformio
   ```

   ```
   pipx install esptool
   ```

   ```
   sudo usermod -aG dialout $USER
   ```

   Log out and back in so the `dialout` group applies.

2. Build both boards. This writes `release/` with the firmware, the web pages image, `SHA256SUMS` and `SIZES.txt`:

   ```
   python3 tools/release.py
   ```

3. Put the board in flash mode (a D1 mini does it by itself) and find its port, usually `/dev/ttyUSB0`.

4. **Write both files**, the firmware and the web pages. The firmware alone leaves the old pages on the module.

   4 MB board (D1 mini, NodeMCU, ESP-12E/F): firmware at `0x0`, web pages at `0x200000`:

   ```
   esptool.py --port /dev/ttyUSB0 --baud 460800 write_flash --flash_mode dio --flash_size 4MB 0x0 release/firmware_4mb.bin 0x200000 release/littlefs_4mb.bin
   ```

   2 MB board (Olimex MOD-WIFI-ESP8266, the official OpenInverter module): firmware at `0x0`, web pages at `0x180000`:

   ```
   esptool.py --port /dev/ttyUSB0 --baud 460800 write_flash --flash_mode dio --flash_size 2MB 0x0 release/firmware_2mb.bin 0x180000 release/littlefs_2mb.bin
   ```

   Coming from the original SPIFFS interface? Run `esptool.py --port /dev/ttyUSB0 erase_flash` first. The old SPIFFS image is not compatible.

5. Join the open `ESP-xxxxxx` Wi-Fi network and browse to `http://192.168.4.1/`. With no inverter attached, the red "No reply from the inverter/VCU" bar is expected.

Later updates can go over Wi-Fi from the Update page (firmware and web pages are separate files). `FLASHING.md` has the full guide: flash mode for bare modules, checking the flash size, the PlatformIO upload route, debug log wiring and the OTA options.

## Wiring

- **Inverter link:** UART0. ESP TX (GPIO1) to STM32 RX, ESP RX (GPIO3) to STM32 TX, plus a common GND. This is what the official module uses. If your board is wired to GPIO15 (TX) / GPIO13 (RX), choose "ESP8266 UART0 swapped" under Settings.
- **Debug log:** transmit-only on GPIO2 (D4 on a D1 mini) at 115200. Nothing but inverter commands is ever written to UART0.

## HTTP endpoints (for scripts)

| Endpoint | What it does |
|---|---|
| `GET /cmd?cmd=json` | Send one command to the inverter and stream the reply. `repeat=N` repeats it (at most 100). |
| `GET /fwupdate?step=N&file=NAME` | STM32 serial bootloader, one step per call (`step=-1` resets and starts). |
| `GET /list`, `PUT/POST/DELETE /edit` | List, create, upload and delete files. |
| `GET/POST /settings` | Device name, access point fallback, UART pins. |
| `GET/POST /wifi`, `GET /wifi-status` | Wi-Fi settings, and status including heap and filesystem use. |
| `GET/POST /update` | ESP8266 firmware (`firmware=`) or web pages (`filesystem=`) over Wi-Fi. |
| `/version`, `/reboot`, `/reset-inverter` | Version, reboot the ESP8266, send `reset` to the inverter. |

## Known gaps

- **Little hardware testing so far.** The pages have been flashed to a real module, but the serial link to a real inverter, STM32 flashing over serial and `/update` are written from Johannes's working code and the ESP8266 core's documented behaviour, and tested against a simulated device. `TESTING.md` has the bench checklist; please report what you find.
- **The access point is open by default** (as on Johannes's firmware). Set a password in Settings on first use.
- **No sign-in.** Anyone who can join the network can change parameters and flash firmware. ArduinoOTA has no password unless one is built in.
- **Slow polling with big parameter sets.** A ZombieVerter `json` at 115200 takes about 2.6 s, close to the 3 s refresh. Pick a 5 s refresh if the UI feels sluggish.
- **Plot is off** unless `chart.min.js.gz` is uploaded.
- **First boot** (or any time the settings block is blank) sets the access point name back to `ESP-xxxxxx`.

## Credits and licence

- **wjcloudy**, esp32-web-interface: the web UI (Preact/htm app, dashboards, gauges, parameter tools). GPL-3.0-or-later.
- **Johannes Huebner**, esp8266-web-interface: the ESP8266 firmware design, the STM32 serial bootloader protocol and the original interface. GPL-3.0. Streamed `/cmd` with JSON brace tracking is from PR #28 by Jamie Jones.
- **Hristo Gochkov**, FSWebServer example: the file server roots of both projects. LGPL-2.1.
- Bundled libraries (Preact, htm, GridStack, NoSleep.js) and the ESP8266 Arduino core are listed in `THIRD_PARTY_NOTICES.md`.

This port is distributed under the **GNU General Public License v3.0 or later**. See `LICENSE`.

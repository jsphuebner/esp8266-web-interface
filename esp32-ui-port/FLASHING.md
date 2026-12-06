# Flashing the ESP8266 web interface on Ubuntu

This guide flashes the slim, UART-only ESP8266 port of wjcloudy's OpenInverter web interface (this folder, `esp32-ui-port`). The images are not stored in the repository. Build them first with `python3 tools/release.py` (see the README); they are written to `release/`:

| File | What it is | Board |
|---|---|---|
| `firmware_4mb.bin` | Firmware (the program) | 4 MB flash: Wemos D1 mini, NodeMCU, ESP-12E/F |
| `littlefs_4mb.bin` | Web pages (filesystem image, 2 MB) | 4 MB flash |
| `firmware_2mb.bin` | Firmware | 2 MB flash: official Olimex MOD-WIFI-ESP8266 / OpenInverter module |
| `littlefs_2mb.bin` | Web pages (filesystem image, 512 KB) | 2 MB flash |
| `SHA256SUMS` | Checksums for the four files, written by the build | |

Use the two files that match your board's flash size. Do not mix them: a `_4mb` filesystem on a 2 MB board (or the other way round) will not be found.

The commands were checked against esptool and the ESP8266 Arduino core's flash layouts. **They have not yet been run on real hardware.**

## 1. Install esptool

On Ubuntu 23.04 and later, plain `pip install` is blocked system-wide, so use pipx.

```
sudo apt install pipx
```

```
pipx ensurepath
```

```
pipx install esptool
```

Close the terminal and open a new one, then check it works:

```
esptool.py version
```

(On older Ubuntu, `pip3 install --user esptool` also works. Newer esptool releases also accept `esptool` without `.py`.)

## 2. Let your user open serial ports

```
sudo usermod -aG dialout $USER
```

Log out and back in (or reboot) for this to take effect.

On Ubuntu 22.04 and later, the `brltty` braille service grabs the CH340 USB-serial chips used on most D1 minis and NodeMCUs. If the port appears and then disappears, remove it:

```
sudo apt remove brltty
```

## 3. Check the files

From the `release/` folder:

```
sha256sum -c SHA256SUMS
```

All four lines should say `OK`.

## 4. Find the serial port

Plug the board in, then run:

```
ls /dev/ttyUSB* /dev/ttyACM*
```

It is usually `/dev/ttyUSB0`. If you are unsure, unplug the board, run the command again, and see which entry disappeared. To see which chip it is:

```
sudo dmesg | tail -n 20
```

The rest of this guide uses `/dev/ttyUSB0`.

## 5. Put the ESP8266 into flash mode

- **Wemos D1 mini, NodeMCU and similar boards with USB:** nothing to do. esptool toggles DTR and RTS to reset the board into the bootloader.
- **Bare ESP-12 / ESP-01 module, or an official OpenInverter / Olimex module on a USB-serial adapter:**
  1. Connect the adapter's TX to the module's RX and RX to TX, plus GND. Use **3.3 V only**.
  2. Hold **GPIO0 to GND** (with EN/CH_PD high and GPIO15 low, which most modules already do).
  3. Power-cycle or reset the module while GPIO0 is held low.
  4. Release GPIO0 once esptool says "Connecting… Connected", or leave it held until flashing finishes and then remove it.
  5. After flashing, power-cycle **without** GPIO0 grounded so it boots normally.

If the module is fitted to an inverter or ZombieVerter board, unplug it or power it from the adapter. Its UART pins are shared with the STM32.

## 6. Check the board and its flash size

```
esptool.py --port /dev/ttyUSB0 flash_id
```

Look for `Detected flash size: 4MB` or `2MB`. D1 minis and most ESP-12E/F modules are 4 MB. Official Olimex MOD-WIFI-ESP8266 modules are 2 MB.

## 7. Erase the flash (first install only)

This wipes everything, including saved Wi-Fi settings and the module's own settings:

```
esptool.py --port /dev/ttyUSB0 erase_flash
```

For a bare module, re-enter flash mode (step 5) before the next command.

## 8. Write the firmware and web pages

Run these from the `release/` folder (made by `python3 tools/release.py`). The firmware always goes at `0x0`. The web pages go at an offset set by the board's flash layout:

| Board | Build environment | Flash layout | Firmware at | Web pages at |
|---|---|---|---|---|
| 4 MB (D1 mini, ESP-12E/F) | `esp8266_4mb` | `eagle.flash.4m2m.ld` (1 MB app, 2 MB filesystem) | `firmware_4mb.bin` at `0x0` | `littlefs_4mb.bin` at `0x200000` |
| 2 MB (Olimex / OpenInverter module) | `esp8266_2mb` | `eagle.flash.2m512.ld` (1 MB app, 512 KB filesystem) | `firmware_2mb.bin` at `0x0` | `littlefs_2mb.bin` at `0x180000` |

### 4 MB board

```
esptool.py --port /dev/ttyUSB0 --baud 460800 write_flash --flash_mode dio --flash_size 4MB 0x0 firmware_4mb.bin 0x200000 littlefs_4mb.bin
```

### 2 MB board

```
esptool.py --port /dev/ttyUSB0 --baud 460800 write_flash --flash_mode dio --flash_size 2MB 0x0 firmware_2mb.bin 0x180000 littlefs_2mb.bin
```

Notes:

- `dio` works on nearly all modules, and both images are built for it.
- If 460800 fails partway, drop to `--baud 115200`. Long jumper wires to a bare module often need that.
- To flash only new web pages, write just the `littlefs_…` file at its offset. To flash only new firmware, write just the `firmware_…` file at `0x0`. Do not erase in either case, so your settings are kept.
- Coming from Johannes's original ESP8266 interface (SPIFFS)? Erase first (step 7). The old `spiffs.bin` is not compatible with these images.
- You must write **both** files. The firmware at `0x0` is only the program. The web pages live in the `littlefs_*.bin` image at the offset above. If you flash only the firmware, the module may still serve the old Johannes pages (a "New CAN Mapping" popup and a red bar saying "Communication problem between ESP and STM").

## 9. The PlatformIO alternative

From the `esp32-ui-port` folder, with the board in flash mode, PlatformIO builds and writes both parts at the right offsets for you. Install it with pipx:

```
pipx install platformio
```

Build and flash the firmware on a 4 MB board (use `esp8266_2mb` for a 2 MB board):

```
pio run -e esp8266_4mb -t upload --upload-port /dev/ttyUSB0
```

Build and flash the web pages:

```
pio run -e esp8266_4mb -t uploadfs --upload-port /dev/ttyUSB0
```

### Watching the debug log

The main serial port (the one on USB) is reserved for the inverter, so this firmware writes nothing on it except inverter commands. Debug messages go out on **GPIO2** (pin D4 on a D1 mini) at 115200 baud. To read them, connect a second USB-serial adapter's RX to GPIO2 and GND to GND, then (if it is `/dev/ttyUSB1`):

```
pio device monitor -p /dev/ttyUSB1 -b 115200
```

## 10. First boot

After flashing, reset or power-cycle the board normally (GPIO0 **not** grounded).

- It starts its own Wi-Fi access point called **`ESP-xxxxxx`** (the last six hex digits of the chip ID). It is **open, with no password**, the same as Johannes's firmware.
- Join that network and open **http://192.168.4.1/** in a browser.
- Open **Settings** and, under Wi-Fi:
  - join your own network, and
  - set an access point password (8 characters or more) so the open network goes away.
- After that, reach it at **http://inverter.local/** (mDNS), or at the IP address your router gives it. If you change the device name in Settings, the `.local` name follows it (for example "My Leaf" becomes `my-leaf.local`).
- If it cannot reach your Wi-Fi within about 15 seconds, the `ESP-xxxxxx` access point stays on, so you can always get back in.
- If the board is not connected to an inverter or VCU yet, the pages load and a red bar says "No reply from the inverter/VCU". That is expected. You can still open Settings (Wi-Fi) and Update. There is no popup in the way.
- How to tell you have these new pages, not the old Johannes ones: the browser tab title is **OI Web Interface (ESP8266)**, the Support page mentions this slim port, and the red bar uses the wording above. If instead you see "Communication problem between ESP and STM" and a "New CAN Mapping" form you cannot close, the old web pages are still on the module. Erase (step 7) and flash both files again (step 8).

When fitted to the inverter or ZombieVerter, the ESP8266 talks to the STM32 on its UART at 115200 (GPIO1 TX / GPIO3 RX). Boards wired to the alternate pins (GPIO15 TX / GPIO13 RX) can choose that under Settings.

## 11. Updating later builds over Wi-Fi (OTA)

Once a working build is on the board, later updates do not need USB. All three methods keep your Wi-Fi and module settings.

### From the web interface

Open the **Update** page. Under **This ESP8266 module**, choose the firmware file (`firmware_4mb.bin` or `firmware_2mb.bin`) or the web pages file (`littlefs_4mb.bin` or `littlefs_2mb.bin`). Before replacing the web pages, the page saves a copy of your dashboard and gauge layouts in the browser and puts them back afterwards.

The plain update form is also at **http://inverter.local/update** (or `http://192.168.4.1/update`).

### From the command line

Firmware (4 MB board shown; use the `_2mb` files on a 2 MB board):

```
curl -F "firmware=@firmware_4mb.bin" http://inverter.local/update
```

Web pages:

```
curl -F "filesystem=@littlefs_4mb.bin" http://inverter.local/update
```

### From PlatformIO (ArduinoOTA)

```
pio run -e esp8266_4mb -t upload --upload-port inverter.local
```

```
pio run -e esp8266_4mb -t uploadfs --upload-port inverter.local
```

OTA rules of thumb:

- An over-the-air firmware update needs free space equal to the new firmware. This firmware is about 375 KB and the app area is about 1 MB on both layouts, so there is room.
- A filesystem image built for the other layout will not load. Always use the `_4mb` or `_2mb` pair that matches the board.
- Replacing the web pages wipes every file on the module. The Update page backs up your layouts (gauges, plots, presets, favourites) and uploaded images in the browser and puts them back, but anything else you uploaded (for example an inverter `.bin`) is lost. Download it from the **Files** page first if you need it.
- If an OTA update fails or the board will not boot, flash it again over USB (steps 7–8).

## 12. Troubleshooting

**`Permission denied: '/dev/ttyUSB0'`**: you are not in `dialout` yet. Log out and back in after step 2. As a quick check:

```
groups
```

**No `/dev/ttyUSB0`, or it appears and vanishes**: remove `brltty` (step 2). Try another USB cable; many are power-only.

**`Failed to connect to ESP8266: Timed out waiting for packet header`**: the board is not in flash mode. On a bare module, hold GPIO0 to GND and reset again. On a D1 mini, hold FLASH (if present) while pressing RESET. Check that TX and RX are crossed. Try:

```
esptool.py --port /dev/ttyUSB0 --baud 115200 --before default_reset flash_id
```

**Flashing stops partway, or the module resets during flashing**: power. A bare ESP8266 can draw over 300 mA on Wi-Fi. Many USB-serial adapters cannot supply that from their 3.3 V pin. Use a separate 3.3 V supply with a common GND.

**Boots in a loop**: erase and flash again with `--flash_mode dio` and the correct `--flash_size` and file pair. A few lines of garbage at boot are normal (the ROM prints at 74880 baud).

**The access point appears but the page is blank or says "Not found"**: the web pages are missing or at the wrong offset. Flash the matching `littlefs_…` file again at the offset for your board (step 8).

**Red "No reply from the inverter/VCU" bar**: the ESP8266 is not hearing the inverter. Possible causes are TX and RX swapped, no common GND, the STM32 not powered, or the wrong UART pins under Settings. The bar clears by itself as soon as replies come back.

**`inverter.local` does not resolve**: use the IP shown in your router, or install mDNS support:

```
sudo apt install avahi-daemon libnss-mdns
```

/*
 * OpenInverter web interface — slim ESP8266 build (UART only)
 *
 * What this is, in plain English
 * ------------------------------
 * A Wi-Fi bridge between a browser and an OpenInverter board (stm32-sine /
 * FOC, ZombieVerter VCU, chargers, BMS). The ESP8266 serves the modern web
 * pages from its own flash, and passes the pages' commands (json, get, set,
 * save, stream, ...) to the inverter over the serial port at 115200 baud.
 *
 * Where it comes from
 *   - Firmware: based on Johannes Huebner's esp8266-web-interface
 *     (https://github.com/jsphuebner/esp8266-web-interface), including its
 *     streamed /cmd replies and its STM32 bootloader update code (as fixed
 *     by Jamie Jones in PR #28). That in turn grew from Hristo Gochkov's
 *     FSWebServer example (LGPL 2.1 or later).
 *   - Web pages: wjcloudy's esp32-web-interface
 *     (https://github.com/wjcloudy/esp32-web-interface), a fork of Johannes
 *     Huebner's esp32-web-interface, trimmed for the ESP8266 by
 *     tools/patch_ui.py. This file answers the same HTTP requests the ESP32
 *     firmware does, for the features kept here.
 *
 * Deliberately left out (no room or no hardware): CAN bus, SD card, MQTT,
 * update-from-GitHub, user accounts, the live-value stream on port 81 (the
 * pages fall back to polling) and fast 921600 baud UART.
 *
 * Copyright (C) 2015 Hristo Gochkov (FSWebServer example, LGPL-2.1-or-later)
 * Copyright (C) 2018 Johannes Huebner <dev@johanneshuebner.com>
 * Copyright (C) 2026 contributors to this ESP8266 port
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program.  If not, see <http://www.gnu.org/licenses/>.
 */
#include <Arduino.h>
#include <ESP8266WiFi.h>
#include <WiFiClient.h>
#include <ESP8266WebServer.h>
#include <ESP8266HTTPUpdateServer.h>
#include <ESP8266mDNS.h>
#include <ArduinoOTA.h>
#include <LittleFS.h>
#include <EEPROM.h>

// ---------------------------------------------------------------- build info
#ifndef OI_VERSION
#define OI_VERSION "v0.1.0-esp8266"
#endif
#ifndef OI_BOARD          // "4mb" or "2mb": which release files suit this build
#define OI_BOARD "4mb"
#endif
#ifndef OI_OTA_PASSWORD   // optional: -D OI_OTA_PASSWORD=\"secret\" protects ArduinoOTA
#define OI_OTA_PASSWORD ""
#endif

// Debug messages go to Serial1, which is transmit-only on GPIO2 (the blue LED
// on a D1 mini). Serial (UART0) belongs to the inverter, so nothing but
// inverter commands may ever be written there.
#define DBG Serial1

static const uint32_t UART_BAUD = 115200;   // stay at 115200: see PR #28
static const size_t   UART_RX_BUFFER = 8192; // holds a burst while Wi-Fi is busy
static const size_t   CMD_MAX = 128;         // longest command we pass on

ESP8266WebServer server(80);
ESP8266HTTPUpdateServer updater;
static File uploadFile;          // file being uploaded through /edit
static bool uploadOk = false;
static String host = "inverter"; // network name, from the device name
static String fsBuild = "0";     // from fs-manifest.json, for browser caching

// ------------------------------------------------------------ saved settings
// Kept in the small EEPROM sector at the end of flash, so neither a
// firmware update nor a web-pages update wipes them. Wi-Fi network names and
// passwords are kept separately by the ESP8266 SDK itself.
struct Settings {
  uint32_t magic;        // SETTINGS_MAGIC once written
  uint8_t  version;
  uint8_t  apFallback;   // 1 = turn the access point off while on your Wi-Fi
  uint8_t  uartSwap;     // 1 = UART0 on GPIO15 (TX) / GPIO13 (RX)
  uint8_t  reserved;
  char     devName[33];  // friendly name, also the hostname
};
static const uint32_t SETTINGS_MAGIC = 0x4F493832; // "OI82"
static Settings settings;
static bool firstBoot = false;

static void loadSettings() {
  EEPROM.begin(sizeof(Settings));
  EEPROM.get(0, settings);
  if (settings.magic != SETTINGS_MAGIC || settings.version != 1) {
    memset(&settings, 0, sizeof(settings));
    settings.magic = SETTINGS_MAGIC;
    settings.version = 1;
    firstBoot = true;
  }
  settings.devName[sizeof(settings.devName) - 1] = 0;
}

static void saveSettings() {
  EEPROM.put(0, settings);
  EEPROM.commit();
}

// The device name as a hostname: lower case, letters, digits and dashes
static String hostnameFrom(const char* name) {
  String out;
  for (const char* p = name; *p && out.length() < 32; p++) {
    char c = tolower((unsigned char)*p);
    if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9')) out += c;
    else if ((c == ' ' || c == '-' || c == '_') && out.length() && !out.endsWith("-")) out += '-';
  }
  while (out.endsWith("-")) out.remove(out.length() - 1);
  return out.length() ? out : String("inverter");
}

// ----------------------------------------------------------------- helpers
static String jsonEscape(const String& s) {
  String out;
  out.reserve(s.length() + 4);
  for (size_t i = 0; i < s.length(); i++) {
    char c = s[i];
    if (c == '"' || c == '\\') { out += '\\'; out += c; }
    else if ((uint8_t)c < 0x20) { char b[7]; snprintf(b, sizeof b, "\\u%04x", c); out += b; }
    else out += c;
  }
  return out;
}

static String htmlEscape(const String& s) {
  String out;
  for (size_t i = 0; i < s.length(); i++) {
    char c = s[i];
    if (c == '"') out += "&quot;";
    else if (c == '<') out += "&lt;";
    else if (c == '>') out += "&gt;";
    else if (c == '&') out += "&amp;";
    else out += c;
  }
  return out;
}

static void sendJson(int code, const String& body) {
  server.sendHeader("Cache-Control", "no-store");
  server.send(code, "application/json", body);
}

// File names from the pages come without a leading '/', or with one. Refuse
// anything that tries to climb out of the root or has control characters.
static String fsPath(String p) {
  p.trim();
  if (!p.startsWith("/")) p = "/" + p;
  if (p.indexOf("..") >= 0) return "";
  for (size_t i = 0; i < p.length(); i++) if ((uint8_t)p[i] < 0x20) return "";
  return p;
}

// ---------------------------------------------------------------- UART link
static void uartBegin(SerialConfig config = SERIAL_8N1) {
  Serial.setRxBufferSize(UART_RX_BUFFER);
  Serial.begin(UART_BAUD, config);
  if (settings.uartSwap) Serial.swap(); // GPIO15 TX / GPIO13 RX
  Serial.setTimeout(100);
}

// Send one command line and swallow the inverter's echo of it.
// (Johannes Huebner's original, unchanged in spirit.)
static void sendCommand(const String& cmd) {
  Serial.print("\n");
  delay(1);
  while (Serial.available()) Serial.read(); // drop anything left over
  Serial.print(cmd);
  Serial.print("\n");
  Serial.readStringUntil('\n');             // consume the echo
}

// /cmd?cmd=...&repeat=N
// The reply is passed straight from the serial port to the browser in
// Wi-Fi-packet-sized pieces, so even a 50 KB ZombieVerter "json" never has
// to fit in RAM. For "json", we count braces and stop as soon as the
// top-level object closes. Ported from esp8266-web-interface (PR #28).
static void handleCommand() {
  if (!server.hasArg("cmd")) { server.send(400, "text/plain", "BAD ARGS"); return; }
  String cmd = server.arg("cmd").substring(0, CMD_MAX);
  cmd.replace("\r", " ");
  cmd.replace("\n", " ");
  int repeat = server.hasArg("repeat") ? server.arg("repeat").toInt() : 0;
  if (repeat < 0) repeat = 0;
  if (repeat > 100) repeat = 100; // a runaway repeat would block everything else

  WiFiClient client = server.client();
  client.print(
    "HTTP/1.1 200 OK\r\n"
    "Content-Type: application/json\r\n"
    "Access-Control-Allow-Origin: *\r\n"
    "Cache-Control: no-store\r\n"
    "Connection: close\r\n"
    "\r\n");

  sendCommand(cmd);

  const size_t TX_BUF_SIZE = 1460; // one TCP segment
  char txBuffer[TX_BUF_SIZE];
  size_t txLen = 0;

  const bool isJson = cmd.startsWith("json");
  bool jsonStarted = false, inQuotes = false, escapeNext = false, complete = false;
  int jsonDepth = 0;

  // Wait up to 1.5 s for the first byte (a big json can take a moment to start)
  unsigned long startWait = millis();
  while (!Serial.available() && millis() - startWait < 1500) delay(1);

  unsigned long lastDataTime = millis();
  bool done = false;
  while (!done) {
    int avail = Serial.available();
    if (avail > 0) {
      size_t space = TX_BUF_SIZE - txLen;
      int toRead = avail < (int)space ? avail : (int)space;
      int bytesRead = Serial.readBytes(&txBuffer[txLen], toRead);
      if (bytesRead > 0) {
        lastDataTime = millis();
        if (isJson && !complete) {
          for (int i = 0; i < bytesRead; i++) {
            char c = txBuffer[txLen + i];
            if (escapeNext) escapeNext = false;
            else if (c == '\\') { if (inQuotes) escapeNext = true; }
            else if (c == '"') inQuotes = !inQuotes;
            else if (!inQuotes) {
              if (c == '{') { jsonDepth++; jsonStarted = true; }
              else if (c == '}') {
                jsonDepth--;
                if (jsonStarted && jsonDepth == 0) { complete = true; break; }
              }
            }
          }
        }
        txLen += bytesRead;
        if (txLen >= TX_BUF_SIZE) {
          client.write((const uint8_t*)txBuffer, txLen);
          txLen = 0;
          yield();
        }
      }
    } else {
      // Serial is quiet: send what we have after 10 ms
      if (txLen > 0 && millis() - lastDataTime >= 10) {
        client.write((const uint8_t*)txBuffer, txLen);
        txLen = 0;
        yield();
      }
      if (repeat > 0) {
        // Repeated commands: the inverter repeats the last one on '!'
        if (millis() - lastDataTime >= 20) {
          repeat--;
          Serial.print("!");
          char discard[1];
          Serial.readBytes(discard, 1); // consume the echoed '!'
          lastDataTime = millis();
        }
      } else if (complete) {
        if (millis() - lastDataTime >= 20) done = true; // drain the trailing newline
      } else {
        // Slow parameter lists need a longer pause before we give up
        unsigned long timeout = isJson ? 800 : 250;
        if (millis() - lastDataTime >= timeout) done = true;
      }
      delay(1);
    }
    if (!client.connected()) break; // the browser gave up
  }
  if (txLen > 0) client.write((const uint8_t*)txBuffer, txLen);
  client.flush();
  client.stop();
}

// ------------------------------------------------- STM32 update over UART
// The OpenInverter bootloader protocol, ported unchanged from
// esp8266-web-interface (with Jamie Jones's PR #28 fixes):
//   step -1: send "reset", switch to 8N2, wait for '2' (v2) or 'S' (v1),
//            v2 wants the magic byte 0xAA then 'S'; send the page count,
//            wait for 'P'.
//   step n : send 1 KB page n, wait for 'C', send its CRC32, wait for
//            'P' (next page), 'D' (done), 'E' (CRC error) or 'T' (timeout).
// The pages call /fwupdate once per step, about every 50 ms.
static uint32_t crc32_word(uint32_t crc, uint32_t data) {
  crc = crc ^ data;
  for (int i = 0; i < 32; i++)
    crc = (crc & 0x80000000) ? (crc << 1) ^ 0x04C11DB7 : (crc << 1); // STM32 CRC unit polynomial
  return crc;
}

static uint32_t crc32(const uint32_t* data, uint32_t len, uint32_t crc) {
  for (uint32_t i = 0; i < len; i++) crc = crc32_word(crc, data[i]);
  return crc;
}

static int waitForBootloaderChar(const char* targetChars, unsigned long timeoutMs) {
  unsigned long start = millis();
  while (millis() - start < timeoutMs) {
    if (Serial.available() > 0) {
      int c = Serial.read();
      if (strchr(targetChars, c)) return c;
    }
    yield();
  }
  return -1;
}

static void fwError(int code, const String& msg, int pages, File& file) {
  file.close();
  uartBegin(SERIAL_8N1); // back to normal so the inverter link works again
  sendJson(code, "{\"error\":\"" + jsonEscape(msg) + "\",\"message\":\"" + jsonEscape(msg) +
                 "\",\"pages\":" + String(pages) + "}");
}

static void handleUpdate() {
  if (!server.hasArg("step") || !server.hasArg("file")) { sendJson(400, "{\"error\":\"BAD ARGS\",\"message\":\"BAD ARGS\"}"); return; }

  size_t pageSize = 1024;
  if (server.hasArg("pagesize")) {
    long ps = server.arg("pagesize").toInt();
    if (ps >= 64 && ps <= 1024 && ps % 4 == 0) pageSize = ps;
  }
  int step = server.arg("step").toInt();
  String filepath = fsPath(server.arg("file"));
  File file = filepath.length() ? LittleFS.open(filepath, "r") : File();
  if (!file) { sendJson(404, "{\"error\":\"File not found on device\",\"message\":\"File not found on device\",\"pages\":0}"); return; }

  int pages = (file.size() + pageSize - 1) / pageSize;
  String message;

  if (step == -1) {
    uartBegin(SERIAL_8N2);  // the STM32 bootloader UART is 115200 8N2
    delay(10);
    while (Serial.available()) Serial.read();
    Serial.print("reset\r\n"); // not sendCommand(): there is no echo to wait for
    int ver = waitForBootloaderChar("2S", 3000);
    if (ver < 0) { fwError(500, "Bootloader did not respond after reset (no '2' or 'S' received)", 0, file); return; }
    if (ver == '2') {
      Serial.write(0xAA); // magic byte
      if (waitForBootloaderChar("S", 1500) < 0) { fwError(500, "Timeout waiting for 'S' after sending magic byte", 0, file); return; }
    }
    Serial.write((uint8_t)pages);
    if (waitForBootloaderChar("P", 2000) < 0) { fwError(500, "Timeout waiting for 'P' after sending page count", 0, file); return; }
    message = "reset";
  } else {
    if (step < 0 || step >= pages) { fwError(400, "Page out of range", pages, file); return; }
    file.seek(step * pageSize);
    uint8_t buffer[1024] __attribute__((aligned(4)));
    size_t bytesRead = file.read(buffer, pageSize);
    while (bytesRead < pageSize) buffer[bytesRead++] = 0xff; // pad the last page
    uint32_t crc = crc32((const uint32_t*)buffer, pageSize / 4, 0xffffffff);

    while (Serial.available()) Serial.read();
    Serial.write(buffer, pageSize);
    int res = waitForBootloaderChar("CTE", 2500);
    if (res == 'C') {
      Serial.write((const uint8_t*)&crc, sizeof(crc)); // little endian, as the bootloader expects
      res = waitForBootloaderChar("PDET", 3000);
    }
    if (res == 'P') message = "Page write success";
    else if (res == 'D') { message = "Update Done"; uartBegin(SERIAL_8N1); }
    else if (res == 'E') { fwError(500, "CRC verification error on page " + String(step), pages, file); return; }
    else { fwError(500, "Timeout or sync error on page " + String(step) + " (code: " + String((char)(res > 0 ? res : '?')) + ")", pages, file); return; }
  }
  file.close();
  sendJson(200, "{\"message\":\"" + message + "\",\"pages\":" + String(pages) + ",\"step\":" + String(step) + "}");
}

// ----------------------------------------------------------------- files
static String contentType(const String& name) {
  if (server.hasArg("download")) return "application/octet-stream";
  if (name.endsWith(".html") || name.endsWith(".htm")) return "text/html";
  if (name.endsWith(".css")) return "text/css";
  if (name.endsWith(".js")) return "application/javascript";
  if (name.endsWith(".json")) return "application/json";
  if (name.endsWith(".svg")) return "image/svg+xml";
  if (name.endsWith(".png")) return "image/png";
  if (name.endsWith(".jpg") || name.endsWith(".jpeg")) return "image/jpeg";
  if (name.endsWith(".webp")) return "image/webp";
  if (name.endsWith(".gif")) return "image/gif";
  if (name.endsWith(".ico")) return "image/x-icon";
  if (name.endsWith(".woff2")) return "font/woff2";
  if (name.endsWith(".bin")) return "application/octet-stream";
  if (name.endsWith(".gz")) return "application/x-gzip";
  return "text/plain";
}

// Built-in page files may be cached by the browser until the web pages are
// updated (the ETag carries the filesystem build id). Your own files
// (layouts, favourites, presets) are never cached.
static bool isUiAsset(const String& p) {
  return p.endsWith(".js") || p.endsWith(".css") || p.endsWith(".svg") || p.endsWith(".png") || p == "/index.html";
}

static bool handleFileRead(String path) {
  if (path.endsWith("/")) path += "index.html";
  path = fsPath(path);
  if (!path.length()) return false;
  String type = contentType(path);
  String gz = path + ".gz";
  String real = LittleFS.exists(gz) ? gz : path;
  if (!LittleFS.exists(real)) return false;
  File file = LittleFS.open(real, "r");
  if (!file) return false;

  if (isUiAsset(path)) {
    String etag = "\"" + fsBuild + "-" + String((unsigned long)file.size(), 16) + "\"";
    if (server.header("If-None-Match") == etag) { file.close(); server.send(304); return true; }
    server.sendHeader("ETag", etag);
    server.sendHeader("Cache-Control", "no-cache"); // revalidate: cheap 304 when nothing changed
  } else {
    server.sendHeader("Cache-Control", "no-store");
  }
  // streamFile adds "Content-Encoding: gzip" itself for .gz files
  server.streamFile(file, type);
  file.close();
  return true;
}

static void handleFileUpload() {
  if (server.uri() != "/edit") return;
  HTTPUpload& upload = server.upload();
  if (upload.status == UPLOAD_FILE_START) {
    String path = fsPath(upload.filename);
    uploadOk = path.length() > 1;
    if (uploadOk) uploadFile = LittleFS.open(path, "w");
    uploadOk = uploadOk && uploadFile;
    DBG.printf("upload %s\n", path.c_str());
  } else if (upload.status == UPLOAD_FILE_WRITE) {
    if (uploadFile && uploadFile.write(upload.buf, upload.currentSize) != upload.currentSize) uploadOk = false; // flash full
  } else if (upload.status == UPLOAD_FILE_END || upload.status == UPLOAD_FILE_ABORTED) {
    if (uploadFile) uploadFile.close();
    if (upload.status == UPLOAD_FILE_ABORTED) uploadOk = false;
  }
}

static void handleFileDelete() {
  String path = fsPath(server.hasArg("f") ? server.arg("f") : (server.args() ? server.arg(0) : String()));
  if (path.length() <= 1) { server.send(400, "text/plain", "BAD PATH"); return; }
  if (!LittleFS.exists(path)) { server.send(404, "text/plain", "FileNotFound"); return; }
  LittleFS.remove(path);
  server.send(200, "text/plain", "");
}

static void handleFileCreate() {
  String path = fsPath(server.args() ? server.arg(0) : String());
  if (path.length() <= 1) { server.send(400, "text/plain", "BAD PATH"); return; }
  if (LittleFS.exists(path)) { server.send(409, "text/plain", "FILE EXISTS"); return; }
  File f = LittleFS.open(path, "w");
  if (!f) { server.send(500, "text/plain", "CREATE FAILED"); return; }
  f.close();
  server.send(200, "text/plain", "");
}

static void listDir(const String& dir, String& out) {
  Dir d = LittleFS.openDir(dir);
  while (d.next()) {
    String name = dir + d.fileName();
    if (d.isDirectory()) { listDir(name + "/", out); continue; }
    if (out.length() > 1) out += ',';
    out += "{\"type\":\"file\",\"name\":\"" + jsonEscape(name.substring(1)) + "\",\"size\":" + String((unsigned long)d.fileSize()) + "}";
  }
}

static void handleFileList() {
  String out = "[";
  listDir("/", out);
  out += "]";
  sendJson(200, out);
}

// ------------------------------------------------------------- settings
static void handleSettings() {
  if (server.method() == HTTP_POST) {
    bool uartChanged = false;
    if (server.hasArg("dev_name")) {
      String n = server.arg("dev_name");
      n.trim();
      strlcpy(settings.devName, n.c_str(), sizeof(settings.devName));
    }
    if (server.hasArg("ap_fallback")) settings.apFallback = server.arg("ap_fallback") == "1";
    if (server.hasArg("uart_rx_pin") && server.hasArg("uart_tx_pin")) {
      int rx = server.arg("uart_rx_pin").toInt(), tx = server.arg("uart_tx_pin").toInt();
      uint8_t swap = settings.uartSwap;
      if (rx == 3 && tx == 1) swap = 0;          // normal UART0
      else if (rx == 13 && tx == 15) swap = 1;   // UART0 swapped
      // Any other pair isn't possible on the ESP8266: keep what we had
      uartChanged = swap != settings.uartSwap;
      settings.uartSwap = swap;
    }
    saveSettings();
    if (uartChanged) uartBegin();
    sendJson(200, "{\"result\":\"ok\"}");
    return;
  }
  String j = "{\"can_mode\":false,\"can_node_id\":1,\"sse_port\":0,\"arch\":\"esp8266\",\"board\":\"" OI_BOARD "\"";
  j += ",\"dev_name\":\"" + jsonEscape(settings.devName) + "\"";
  j += ",\"uart_rx_pin\":" + String(settings.uartSwap ? 13 : 3);
  j += ",\"uart_tx_pin\":" + String(settings.uartSwap ? 15 : 1);
  j += ",\"ap_fallback\":" + String(settings.apFallback ? "true" : "false");
  j += "}";
  sendJson(200, j);
}

// ----------------------------------------------------------------- Wi-Fi
// Station (your network) and access point run together. If the station
// can't connect within 15 s we stop it trying, because a station searching
// for a network makes the access point unusable on the ESP8266. It tries
// again every 2 minutes while nobody is connected to the access point.
static unsigned long staAttemptStart = 0;
static unsigned long staNextRetry = 0;
static bool staTrying = false;
static bool haveStaConfig = false;

static void startStation() {
  WiFi.mode(WIFI_AP_STA);
  WiFi.begin(); // the network saved by the SDK
  staTrying = true;
  staAttemptStart = millis();
}

static void wifiTick() {
  unsigned long now = millis();
  bool up = WiFi.status() == WL_CONNECTED;
  if (staTrying && up) {
    staTrying = false;
    DBG.printf("Wi-Fi: connected to %s as %s\n", WiFi.SSID().c_str(), WiFi.localIP().toString().c_str());
  }
  if (staTrying && now - staAttemptStart > 15000) {
    staTrying = false;
    WiFi.mode(WIFI_AP);  // stop searching so the access point stays usable
    staNextRetry = now + 120000;
    DBG.println("Wi-Fi: station not found, access point only for now");
  }
  if (!staTrying && !up && haveStaConfig && staNextRetry && (long)(now - staNextRetry) >= 0) {
    if (WiFi.softAPgetStationNum() == 0) startStation();
    else staNextRetry = now + 120000;
  }
  // Optional: hide the access point while the station link is up, and bring
  // it back as soon as the link drops.
  WiFiMode_t m = WiFi.getMode();
  if (settings.apFallback && up && m == WIFI_AP_STA && WiFi.softAPgetStationNum() == 0) WiFi.mode(WIFI_STA);
  if (!up && m == WIFI_STA) { WiFi.mode(WIFI_AP_STA); staNextRetry = now + 120000; }
}

// GET: a small HTML fragment the Settings page reads the SSIDs from.
// POST/GET with apSSID+apPW or staSSID+staPW: save new Wi-Fi settings.
static void handleWifi() {
  if (server.hasArg("apSSID") && server.hasArg("apPW")) {
    String ssid = server.arg("apSSID"), pw = server.arg("apPW");
    if (pw.length() > 0 && pw.length() < 8) { server.send(400, "text/plain", "AP update failed: the password must be 8 or more characters (or empty for an open AP)"); return; }
    if (!ssid.length()) { server.send(400, "text/plain", "AP update failed: the name can't be empty"); return; }
    server.send(200, "text/plain", "AP settings saved");
    delay(50);
    WiFi.persistent(true);
    bool ok = WiFi.softAP(ssid.c_str(), pw.c_str());
    WiFi.persistent(false);
    DBG.printf("Wi-Fi: access point now %s (%s)\n", ssid.c_str(), ok ? "ok" : "failed");
    return;
  }
  if (server.hasArg("staSSID") && server.hasArg("staPW")) {
    server.send(200, "text/plain", "Station settings saved");
    delay(50);
    WiFi.persistent(true);
    WiFi.mode(WIFI_AP_STA);
    WiFi.begin(server.arg("staSSID").c_str(), server.arg("staPW").c_str());
    WiFi.persistent(false);
    haveStaConfig = server.arg("staSSID").length() > 0;
    staTrying = true;
    staAttemptStart = millis();
    return;
  }
  String html = "<div id=\"wifiInner\"><p><input id=\"apSSID\" name=\"apSSID\" type=\"text\" value=\"" +
                htmlEscape(WiFi.softAPSSID()) + "\"/></p><p><input id=\"staSSID\" name=\"staSSID\" type=\"text\" value=\"" +
                htmlEscape(WiFi.SSID()) + "\"/></p>Current IP Address: " +
                (WiFi.status() == WL_CONNECTED ? WiFi.localIP().toString() : String("")) + "</div>";
  server.sendHeader("Cache-Control", "no-store");
  server.send(200, "text/html", html);
}

static void handleWifiStatus() {
  bool up = WiFi.status() == WL_CONNECTED;
  WiFiMode_t m = WiFi.getMode();
  FSInfo fs;
  LittleFS.info(fs);
  String j = "{\"sta_connected\":";
  j += up ? "true" : "false";
  j += ",\"rssi\":" + String(up ? WiFi.RSSI() : 0);
  j += ",\"ssid\":\"" + jsonEscape(WiFi.SSID()) + "\"";
  j += ",\"ip\":\"" + (up ? WiFi.localIP().toString() : String("")) + "\"";
  j += ",\"ap_active\":" + String((m == WIFI_AP || m == WIFI_AP_STA) ? "true" : "false");
  j += ",\"ap_clients\":" + String(WiFi.softAPgetStationNum());
  j += ",\"ap_fallback\":" + String(settings.apFallback ? "true" : "false");
  // Extras for troubleshooting (not used by the pages themselves)
  j += ",\"heap_free\":" + String(ESP.getFreeHeap());
  j += ",\"heap_max_block\":" + String(ESP.getMaxFreeBlockSize());
  j += ",\"heap_frag\":" + String(ESP.getHeapFragmentation());
  j += ",\"fs_used\":" + String((unsigned long)fs.usedBytes);
  j += ",\"fs_total\":" + String((unsigned long)fs.totalBytes);
  j += ",\"uptime_s\":" + String(millis() / 1000);
  j += "}";
  sendJson(200, j);
}

static void handleNotFound() {
  if (handleFileRead(server.uri())) return;
  server.send(404, "text/plain", "FileNotFound");
}

// Read the build id out of fs-manifest.json ("build":"...") for ETags
static void readFsBuild() {
  File f = LittleFS.open("/fs-manifest.json", "r");
  if (!f) return;
  String s = f.readStringUntil('}');
  f.close();
  int i = s.indexOf("\"build\":\"");
  if (i < 0) return;
  i += 9;
  int e = s.indexOf('"', i);
  if (e > i && e - i < 24) fsBuild = s.substring(i, e);
}

// ----------------------------------------------------------- setup / loop
void setup() {
  DBG.begin(115200);
  DBG.println();
  DBG.println("OpenInverter ESP8266 web interface " OI_VERSION " (" OI_BOARD ")");

  loadSettings();
  uartBegin();

  if (!LittleFS.begin()) DBG.println("LittleFS: mount failed - flash littlefs_" OI_BOARD ".bin");
  readFsBuild();

  host = hostnameFrom(settings.devName);

  // Wi-Fi. Mode changes are not written to flash every boot (persistent off);
  // only the Wi-Fi page saves new network settings.
  WiFi.persistent(false);
  WiFi.hostname(host);
  if (firstBoot) {
    // First boot of this firmware: a predictable open access point
    // "ESP-XXXXXX" (chip id). Set a password on the Settings page.
    char ssid[16];
    snprintf(ssid, sizeof ssid, "ESP-%06X", ESP.getChipId());
    WiFi.persistent(true);
    WiFi.mode(WIFI_AP);
    WiFi.softAP(ssid, "");
    WiFi.persistent(false);
    saveSettings();
  }
  struct station_config conf;
  wifi_station_get_config_default(&conf);
  haveStaConfig = conf.ssid[0] != 0;
  if (haveStaConfig) startStation();
  else WiFi.mode(WIFI_AP);

  // Over-the-air updates from PlatformIO / espota.py (also starts mDNS)
  ArduinoOTA.setHostname(host.c_str());
  if (strlen(OI_OTA_PASSWORD)) ArduinoOTA.setPassword(OI_OTA_PASSWORD);
  ArduinoOTA.begin(true);
  MDNS.addService("http", "tcp", 80);

  // /update: firmware_*.bin or littlefs_*.bin from a browser or curl
  updater.setup(&server);

  // The requests the web pages make (same names as the ESP32 firmware)
  server.on("/cmd", handleCommand);
  server.on("/fwupdate", handleUpdate);
  server.on("/list", HTTP_GET, handleFileList);
  server.on("/edit", HTTP_GET, []() { server.send(404, "text/plain", "No file editor on the ESP8266 build"); });
  server.on("/edit", HTTP_PUT, handleFileCreate);
  server.on("/edit", HTTP_DELETE, handleFileDelete);
  server.on("/edit", HTTP_POST, []() {
    if (uploadOk) server.send(200, "text/plain", "");
    else server.send(500, "text/plain", "Upload failed (filesystem full?)");
  }, handleFileUpload);
  server.on("/settings", handleSettings);
  server.on("/wifi", handleWifi);
  server.on("/wifi-status", HTTP_GET, handleWifiStatus);
  server.on("/baud", []() { server.send(200, "text/plain", "fastUart off"); });
  server.on("/version", []() { server.send(200, "text/plain", OI_VERSION); });
  server.on("/otainfo", []() {
    sendJson(200, "{\"version\":\"" OI_VERSION "\",\"repo\":\"\",\"target\":\"esp8266_" OI_BOARD "\"}");
  });
  server.on("/auth/state", []() { sendJson(200, "{\"enabled\":false}"); }); // no user accounts here
  server.on("/reboot", []() { server.send(200, "text/plain", "Rebooting..."); delay(200); ESP.restart(); });
  server.on("/reset-inverter", []() {
    server.send(200, "text/plain", "Inverter reset sent");
    Serial.print("\nreset\n");
  });
  server.onNotFound(handleNotFound);
  server.collectHeaders("If-None-Match"); // for browser cache checks (ETag)
  server.begin();

  DBG.printf("Ready: http://%s.local/  free heap %u bytes\n", host.c_str(), ESP.getFreeHeap());
}

void loop() {
  server.handleClient();
  ArduinoOTA.handle(); // also keeps mDNS answering
  static unsigned long lastWifi = 0;
  if (millis() - lastWifi > 500) { lastWifi = millis(); wifiTick(); }
}

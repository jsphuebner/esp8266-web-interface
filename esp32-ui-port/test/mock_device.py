#!/usr/bin/env python3
"""
A pretend ESP8266 + inverter, for testing the web pages on a PC.

It serves data/ the way the firmware does (the .gz file, gzip-encoded) and
answers the same requests: /cmd (json, get, set, save, errors, stream...),
/settings, /wifi, /wifi-status, /list, /edit, /version, /otainfo, /update.
The fake inverter has a ZombieVerter-style status bitmask with several bits
set at once, which is what hung the old ESP8266 dashboard (issues #27, #29).

  python3 test/mock_device.py [port]        then open http://localhost:8266/
  GET /mock/inverter?online=0               pretend the serial link is dead

Copyright (C) 2026 contributors to this ESP8266 port. GPL-3.0-or-later.
"""
import json
import os
import sys
import urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
STATE = {"online": True, "settings": {"dev_name": "", "ap_fallback": False, "swap": False}, "files": {}, "log": []}

STATUS_ENUM = "0=None, 1=UdcLow, 2=UdcHigh, 4=UdcBelowUdcSw, 8=UdcLim, 16=EmcyStop, 32=MProt, 64=PotPressed, 128=TmpHs, 256=WaitStart"
PARAMS = {
    "fweak": {"unit": "Hz", "value": 67.0, "isparam": True, "minimum": 0.0, "maximum": 400.0, "default": 67.0, "category": "Motor (sine)", "i": 8},
    "boost": {"unit": "dig", "value": 1700, "isparam": True, "minimum": 0, "maximum": 37813, "default": 1700, "category": "Motor (sine)", "i": 1},
    "udcmin": {"unit": "V", "value": 300, "isparam": True, "minimum": 0, "maximum": 1000, "default": 300, "category": "Battery", "i": 20},
    "idlemode": {"unit": "0=Always, 1=NoBrake, 2=Cruise, 3=Off", "value": 3, "isparam": True, "minimum": 0, "maximum": 3, "default": 3, "category": "Automation", "i": 30},
    "version": {"unit": "4=5.39.R-foc", "value": 4, "isparam": False},
    "opmode": {"unit": "0=Off, 1=Run, 2=ManualRun, 3=Boost, 4=Buck, 5=Sine, 6=AcHeat", "value": 0, "isparam": False},
    "status": {"unit": STATUS_ENUM, "value": 4 | 16 | 32, "isparam": False},
    "lasterr": {"unit": "0=NONE, 1=OVERCURRENT, 2=THROTTLE1", "value": 0, "isparam": False},
    "udc": {"unit": "V", "value": 12.3, "isparam": False},
    "tmphs": {"unit": "°C", "value": 21.5, "isparam": False},
    "speed": {"unit": "rpm", "value": 0, "isparam": False, "canid": 123, "canoffset": 0, "canlength": 32, "cangain": 5, "isrx": False},
}


def inverter(cmd):
    """What the inverter would print for one command (None = no reply)."""
    if not STATE["online"]:
        return None
    w = cmd.split()
    if not w:
        return ""
    if w[0] == "json":
        return json.dumps(PARAMS)
    if w[0] == "get":
        return "\n".join(str(PARAMS.get(n, {}).get("value", "Unknown parameter")) for n in w[1].split(","))
    if w[0] == "stream" and len(w) == 3:
        rows = []
        for _ in range(max(1, int(w[1]))):
            rows.append(",".join(str(PARAMS.get(n, {}).get("value", 0)) for n in w[2].split(",")))
        return "\n".join(rows)
    if w[0] == "set" and len(w) == 3:
        if w[1] in PARAMS and PARAMS[w[1]]["isparam"]:
            PARAMS[w[1]]["value"] = float(w[2])
            STATE["log"].append(cmd)
            return "Set OK"
        return "Unknown parameter " + w[1]
    if w[0] == "errors":
        return "No errors"
    if w[0] in ("save", "load"):
        return "Parameters stored" if w[0] == "save" else "Parameters loaded"
    if w[0] == "can" and len(w) > 1 and w[1] in ("list", "print"):
        return ""
    return "OK"


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="text/plain", extra=None):
        b = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def route(self, method):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[-1] for k, v in urllib.parse.parse_qs(u.query, keep_blank_values=True).items()}
        p = u.path
        if p == "/mock/inverter":
            STATE["online"] = q.get("online", "1") == "1"
            return self.send(200, "online" if STATE["online"] else "offline")
        if p == "/mock/clearlog":
            STATE["log"].clear()
            return self.send(200, "ok")
        if p == "/mock/log":
            return self.send(200, json.dumps(STATE["log"]), "application/json")
        if p == "/cmd":
            r = inverter(q.get("cmd", ""))
            return self.send(200, r or "", "application/json")
        if p == "/settings":
            s = STATE["settings"]
            if method == "POST":
                if "dev_name" in q: s["dev_name"] = q["dev_name"]
                if "ap_fallback" in q: s["ap_fallback"] = q["ap_fallback"] == "1"
                if "uart_rx_pin" in q: s["swap"] = q["uart_rx_pin"] == "13"
                return self.send(200, '{"result":"ok"}', "application/json")
            return self.send(200, json.dumps({"can_mode": False, "can_node_id": 1, "sse_port": 0, "arch": "esp8266", "board": "4mb",
                                              "dev_name": s["dev_name"], "uart_rx_pin": 13 if s["swap"] else 3,
                                              "uart_tx_pin": 15 if s["swap"] else 1, "ap_fallback": s["ap_fallback"]}), "application/json")
        if p == "/wifi":
            return self.send(200, '<div id="wifiInner"><p><input id="apSSID" type="text" value="ESP-ABC123"/></p>'
                                  '<p><input id="staSSID" type="text" value="home"/></p>Current IP Address: 192.168.1.50</div>', "text/html")
        if p == "/wifi-status":
            return self.send(200, json.dumps({"sta_connected": True, "rssi": -60, "ssid": "home", "ip": "192.168.1.50", "ap_active": True,
                                              "ap_clients": 0, "ap_fallback": False, "heap_free": 41000}), "application/json")
        if p == "/version":
            return self.send(200, "v0.1.0-esp8266")
        if p == "/otainfo":
            return self.send(200, '{"version":"v0.1.0-esp8266","repo":"","target":"esp8266_4mb"}', "application/json")
        if p == "/auth/state":
            return self.send(200, '{"enabled":false}', "application/json")
        if p == "/baud":
            return self.send(200, "fastUart off")
        if p == "/list":
            out = [{"type": "file", "name": n[:-3] if False else n, "size": os.path.getsize(os.path.join(DATA, n))} for n in sorted(os.listdir(DATA))]
            out += [{"type": "file", "name": n.lstrip("/"), "size": len(b)} for n, b in STATE["files"].items()]
            return self.send(200, json.dumps(out), "application/json")
        if p == "/edit" and method == "POST":
            raw = self.body()
            ct = self.headers.get("Content-Type", "")
            bnd = ct.split("boundary=")[-1].encode()
            for part in raw.split(b"--" + bnd):
                if b'filename="' in part:
                    name = part.split(b'filename="')[1].split(b'"')[0].decode()
                    content = part.split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n", 1)[0]
                    STATE["files"]["/" + name.lstrip("/")] = content
            return self.send(200, "")
        if p == "/edit" and method == "DELETE":
            STATE["files"].pop("/" + q.get("f", "").lstrip("/"), None)
            return self.send(200, "")
        if p == "/fwupdate":
            f = STATE["files"].get("/" + q.get("file", "").lstrip("/"))
            if f is None:
                return self.send(404, '{"error":"File not found on device","message":"File not found on device","pages":0}', "application/json")
            pages = (len(f) + 1023) // 1024
            step = int(q.get("step", "-1"))
            STATE["log"].append("fwupdate %d/%d" % (step, pages))
            msg = "reset" if step < 0 else ("Update Done" if step == pages - 1 else "Page write success")
            return self.send(200, json.dumps({"message": msg, "pages": pages, "step": step}), "application/json")
        if p in ("/reboot", "/reset-inverter"):
            return self.send(200, "ok")
        if p == "/update" and method == "POST":
            self.body()
            return self.send(200, "Update Success! Rebooting...", "text/html")
        # static files: user files first, then data/ (prefer .gz)
        name = "/index.html" if p == "/" else p
        if name in STATE["files"]:
            return self.send(200, STATE["files"][name], "application/json" if name.endswith(".json") else "text/plain")
        types = {".html": "text/html", ".js": "application/javascript", ".css": "text/css", ".json": "application/json",
                 ".svg": "image/svg+xml", ".png": "image/png"}
        ext = os.path.splitext(name)[1]
        gz = os.path.join(DATA, name.lstrip("/") + ".gz")
        plain = os.path.join(DATA, name.lstrip("/"))
        if os.path.isfile(gz):
            return self.send(200, open(gz, "rb").read(), types.get(ext, "text/plain"), {"Content-Encoding": "gzip"})
        if os.path.isfile(plain) and ".." not in name:
            return self.send(200, open(plain, "rb").read(), types.get(ext, "application/octet-stream"))
        return self.send(404, "FileNotFound")

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def do_DELETE(self):
        self.route("DELETE")

    def do_PUT(self):
        self.route("PUT")


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8266
    print("mock ESP8266 on http://localhost:%d/" % port)
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()

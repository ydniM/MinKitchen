#!/usr/bin/env python3
"""
MinKitchen - the whole app lives in this one file.

Open it from the Start menu shortcut (made by Make Shortcut.bat), or double-click this file.
The app opens in its own Chrome window (or a normal browser tab if Chrome isn't installed),
with a small server running quietly behind it. Opening it again while it's running just
opens another app window. Your data is saved to kitchen_data.json next to this file. Your
phone can open it too, over the same WiFi, at the address shown under About & sync.

Each open app window (on the PC or a phone) keeps a connection open to the server. When
the last one closes, the server waits a few seconds (so a page reload doesn't count) and
then stops by itself.

The PC itself never needs a code. Another device (your phone) must enter the 6-digit code
shown under About & sync once; after that it's remembered (see KEY_FILE). Devices outside
your home network are always refused.

Needs Python 3 (from python.org - tick "Add Python to PATH" when installing).
"""
import base64
import hashlib
import hmac
import http.client
import http.cookies
import http.server
import ipaddress
import json
import os
import secrets
import socket
import shutil
import socketserver
import stat
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from urllib.parse import urlsplit, parse_qs

PORT = 8791              # if this ever clashes with another app, change this number and re-run
PHONE_PORT = 80          # the standard web port, so the phone's address has no ":8791" (an installed
                         # phone app opens in a Chrome tab instead of its own window on other ports).
                         # If another program already uses it, the phone just uses PORT instead.
CLOSE_AFTER = 15         # seconds the server waits, once every app window is closed, before stopping
FIRST_WINDOW_WAIT = 90   # seconds to wait for the first app window before giving up and stopping
LOST_WAIT = 2 * 60 * 60  # a window whose connection dropped without closing (sleep, phone locked)
                         # keeps MinKitchen running this long, so it can reconnect
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "kitchen_data.json")
KEYS = ("prepped", "inventory", "recipes")
MAX_UPLOAD = 25 * 1024 * 1024    # 25 MB - far more than a kitchen will ever need
KEY_FILE = os.path.join(HERE, "MinKitchen Phone Key.txt")   # delete it to unpair every phone
COOKIE = "mk_key"
COOKIE_AGE = 400 * 24 * 60 * 60  # Chrome's longest; renewed every time the phone opens the app
MAX_CODE_TRIES = 10              # wrong pairing codes allowed before pairing locks until a restart


class DataFileError(Exception):
    """kitchen_data.json exists but can't be read. Never replace it with an empty kitchen."""


def empty_data():
    return {k: [] for k in KEYS}


def looks_valid(obj):
    return isinstance(obj, dict) and all(isinstance(obj.get(k), list) for k in KEYS)


SAVE_LOCK = threading.Lock()     # one save at a time, so two devices can't interleave


def version_of(raw):
    return hashlib.sha1(raw).hexdigest()[:16]


def read_raw():
    """The data file's bytes, or None if it doesn't exist yet."""
    if not os.path.exists(DATA):
        return None
    try:
        with open(DATA, "rb") as f:
            return f.read()
    except OSError as e:
        raise DataFileError(str(e))


def load_data():
    """Returns (data, version). The version changes whenever the file's contents change."""
    raw = read_raw()
    if raw is None:
        return empty_data(), ""
    try:
        obj = json.loads(raw.decode("utf-8"))
    except ValueError as e:
        raise DataFileError(str(e))
    if not looks_valid(obj):
        raise DataFileError("it is missing the prepped / inventory / recipes lists")
    return obj, version_of(raw)


def save_data(obj):
    fd, tmp = tempfile.mkstemp(dir=HERE, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
        # Atomic write - never a half-saved file. Google Drive or antivirus can lock the data
        # file for a moment while they read it, so keep trying for a few seconds.
        # A read-only data file can't be replaced, and the app should always be able to save.
        if os.path.exists(DATA) and not os.access(DATA, os.W_OK):
            try:
                os.chmod(DATA, stat.S_IREAD | stat.S_IWRITE)
            except OSError:
                pass
        for attempt in range(40):
            try:
                os.replace(tmp, DATA)
                break
            except PermissionError:
                if attempt == 39:
                    raise
                time.sleep(0.25)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def ensure_data():
    if not os.path.exists(DATA):
        save_data(empty_data())


class Changes:
    """Tells every open window when the data changes, so it can show the new data right away
    instead of finding out (and losing an edit) when it next tries to save."""
    seq = 0
    version = ""

    @classmethod
    def saved(cls, version):
        cls.version = version
        cls.seq += 1


def phone_key():
    """The secret a paired phone keeps in a cookie. Made once, kept in KEY_FILE."""
    try:
        with open(KEY_FILE, encoding="utf-8") as f:
            key = f.read().strip()
        if len(key) >= 32 and key.isalnum():
            return key
    except OSError:
        pass
    key = secrets.token_hex(32)
    with open(KEY_FILE, "w", encoding="utf-8") as f:
        f.write(key + "\n")
    return key


class Pairing:
    """The 6-digit code a phone types in once. A new code each time MinKitchen starts."""
    lock = threading.Lock()
    code = "%06d" % secrets.randbelow(10 ** 6)
    wrong = 0

    @classmethod
    def check(cls, guess):
        with cls.lock:
            if cls.wrong >= MAX_CODE_TRIES:
                return "locked"
            if hmac.compare_digest(str(guess).strip(), cls.code):
                return "ok"
            cls.wrong += 1
            time.sleep(1)    # slows down guessing
            return "locked" if cls.wrong >= MAX_CODE_TRIES else "wrong"


def host_name_ok(host):
    """Only accept requests addressed to an IP address, "localhost" or this PC's own name.
    That blocks "DNS rebinding", where a website gets your browser to talk to MinKitchen
    by pretending its own web address points at your PC."""
    name = (urlsplit("//" + (host or "")).hostname or "").lower().rstrip(".")
    if not name:
        return False
    if name == "localhost":
        return True
    pc = socket.gethostname().lower()
    if name == pc or name in (pc + ".local", pc + ".lan", pc + ".home", pc + ".localdomain"):
        return True
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return False


class Handler(http.server.BaseHTTPRequestHandler):
    def _send(self, code, body, ctype, version=None, cookie=False):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        if version is not None:
            self.send_header("X-Data-Version", version)
        if cookie:
            self.send_header("Set-Cookie", "%s=%s; Max-Age=%d; Path=/; HttpOnly; SameSite=Lax"
                             % (COOKIE, self.server.key, COOKIE_AGE))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _route(self):
        return urlsplit(self.path).path.rstrip("/") or "/"

    def _same_origin(self):
        # Blocks other websites open in your browser from reading or overwriting your data.
        origin = self.headers.get("Origin")
        if not origin:
            return True
        return urlsplit(origin).netloc.lower() == (self.headers.get("Host") or "").lower()

    def _from_this_pc(self):
        ip = self.client_address[0]
        try:
            if ipaddress.ip_address(ip).is_loopback:
                return True
            return ip == self.connection.getsockname()[0]   # the PC using its own WiFi address
        except (ValueError, OSError):
            return False

    def _paired(self):
        jar = http.cookies.SimpleCookie()
        try:
            jar.load(self.headers.get("Cookie") or "")
        except http.cookies.CookieError:
            return False
        morsel = jar.get(COOKIE)
        return bool(morsel) and hmac.compare_digest(morsel.value, self.server.key)

    def _access(self):
        """"ok", "pair" (a home-network device that hasn't entered the code yet) or "no"."""
        if not host_name_ok(self.headers.get("Host")):
            return "no"
        if self._from_this_pc():
            return "ok"
        try:
            ip = ipaddress.ip_address(self.client_address[0])
        except ValueError:
            return "no"
        if not ip.is_private:
            return "no"      # not from your home network
        return "ok" if self._paired() else "pair"

    def do_GET(self):
        route, access = self._route(), self._access()
        if access == "no":
            self._send(403, "Not allowed", "text/plain")
        elif route in INSTALL_FILES:
            body, ctype = INSTALL_FILES[route]     # no data in these, so a phone can get them before pairing
            self._send(200, body, ctype)
        elif access == "pair":
            if route in ("/", "/index.html"):
                self._send(200, PAIR_HTML, "text/html; charset=utf-8")
            else:
                self._send(401, '{"ok":false,"pair":true}', "application/json")
        elif route in ("/", "/index.html"):
            # A phone's cookie is renewed each time it opens the app, so it never runs out.
            self._send(200, APP_HTML, "text/html; charset=utf-8", cookie=not self._from_this_pc())
        elif route == "/data":
            try:
                obj, version = load_data()
                self._send(200, json.dumps(obj, ensure_ascii=False), "application/json", version)
            except DataFileError as e:
                # There's no console window to print to, so the app shows the reason instead.
                self._send(500, json.dumps({"ok": False, "error": str(e)}), "application/json")
        elif route == "/phone":
            phone_port = getattr(self.server, "phone_port", PORT)
            info = {"url": "http://%s%s" % (lan_ip(), "" if phone_port == 80 else ":%d" % phone_port)}
            if self._from_this_pc():
                info["code"] = None if Pairing.wrong >= MAX_CODE_TRIES else Pairing.code
            self._send(200, json.dumps(info), "application/json")
        elif route == "/alive":
            self._stay_connected()
        else:
            self._send(404, "Not found", "text/plain")

    def _stay_connected(self):
        """An open app window holds this connection open. When the window closes, so does
        the connection, and once none are left the server stops (see Presence). It also
        tells the window whenever the data changes."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(("data: %s\n\n" % Changes.version).encode())   # catches a save made while it loaded
        self.wfile.flush()
        wid = window_id(self.path)
        self.server.presence.joined(wid)
        seen, quiet = Changes.seq, 0
        try:
            self.connection.settimeout(1)
            while True:
                try:
                    if self.connection.recv(1) == b"":
                        break                     # the window closed its connection
                except socket.timeout:
                    quiet += 1
                    if Changes.seq != seen:
                        seen = Changes.seq
                        self.wfile.write(("data: %s\n\n" % Changes.version).encode())
                        self.wfile.flush()
                        quiet = 0
                    elif quiet >= 20:
                        self.wfile.write(b": still here\n\n")   # also notices a dropped phone
                        self.wfile.flush()
                        quiet = 0
        except OSError:
            pass
        finally:
            self.server.presence.dropped(wid)

    def do_HEAD(self):
        if self._access() != "ok" or self._route() != "/data":
            self._send(404 if self._route() != "/data" else 401, b"", "text/plain")
            return
        try:
            raw = read_raw()
        except DataFileError:
            self._send(500, b"", "application/json")
            return
        self.send_response(200)
        self.send_header("X-Data-Version", version_of(raw) if raw is not None else "")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _read_json(self, limit):
        n = int(self.headers.get("Content-Length", 0))
        if n <= 0 or n > limit:
            raise ValueError("bad size")
        return json.loads(self.rfile.read(n))

    def do_POST(self):
        route, access = self._route(), self._access()
        if access == "no" or not self._same_origin():
            self._send(403, '{"ok":false}', "application/json")
            return
        if route == "/pair":
            try:
                guess = str(self._read_json(1024).get("code", ""))
            except (ValueError, AttributeError):
                guess = ""
            result = Pairing.check(guess)
            if result == "ok":
                self._send(200, '{"ok":true}', "application/json", cookie=True)
            else:
                self._send(403, json.dumps({"ok": False, "locked": result == "locked"}), "application/json")
            return
        if access != "ok":
            self._send(401, '{"ok":false,"pair":true}', "application/json")
            return
        if route == "/bye":
            try:
                n = int(self.headers.get("Content-Length", 0))
                if 0 < n <= 1024:
                    self.rfile.read(n)
            except ValueError:
                pass
            self.server.presence.closed(window_id(self.path))
            self._send(204, b"", "text/plain")
            return
        if route != "/data":
            self._send(404, "Not found", "text/plain")
            return
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype != "application/json":
            self._send(403, '{"ok":false}', "application/json")
            return
        try:
            obj = self._read_json(MAX_UPLOAD)
            if not looks_valid(obj):
                raise ValueError("bad shape")
            with SAVE_LOCK:
                raw = read_raw()
                current = version_of(raw) if raw is not None else ""
                if self.headers.get("X-Data-Version", "-") != current:
                    # Another device (or another tab) saved since this one loaded. Saving now
                    # would silently erase that change, so refuse and let the app reload.
                    self._send(409, '{"ok":false,"conflict":true}', "application/json", current)
                    return
                save_data(obj)
                new_version = version_of(read_raw())
                Changes.saved(new_version)
            self._send(200, json.dumps({"ok": True, "version": new_version}), "application/json", new_version)
        except OSError as e:
            # Usually Google Drive or antivirus holding the data file. The app tries again.
            self._send(500, json.dumps({"ok": False, "error": e.strerror or str(e)}), "application/json")
        except Exception:
            self._send(400, '{"ok":false}', "application/json")

    def log_message(self, *a):
        pass


def lan_ip():
    """This PC's address on your home WiFi. A VPN (like Cloudflare WARP) or virtual network
    adapters add other addresses, so home-network ones (192.168..., then 10...) win."""
    found = []
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))       # sends nothing; just asks which address the PC would use
        found.append(s.getsockname()[0])
    except OSError:
        pass
    finally:
        s.close()
    try:
        found += [a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass

    def rank(ip):
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            return 9
        if a.is_loopback or a.is_link_local:
            return 9
        if ip.startswith("192.168."):
            return 0
        if ip.startswith("10."):
            return 1
        return 2 if a.is_private else 3

    best = min(found, key=rank) if found else None    # ties keep the first (the PC's own pick)
    return best if best and rank(best) < 9 else "127.0.0.1"


class Presence:
    """Keeps track of open app windows, and stops the server once none are left.

    A window says goodbye when it really closes. If its connection just drops (the PC slept,
    the phone locked, Chrome paused the window), it counts as still open for LOST_WAIT, so
    MinKitchen keeps running and the window reconnects by itself."""

    def __init__(self, stop):
        self._stop = stop
        self._lock = threading.Lock()
        self._live = {}      # window id -> open connections
        self._lost = {}      # window id -> when its connection dropped without a goodbye
        self._closed = set() # windows that said goodbye
        self._empty_since = time.time()
        self._grace = FIRST_WINDOW_WAIT   # in case the app window never opens at all
        threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self):
        while True:
            time.sleep(3)
            with self._lock:
                now = time.time()
                for wid, t in list(self._lost.items()):
                    if now - t > LOST_WAIT:
                        del self._lost[wid]
                if self._live or self._lost:
                    self._empty_since = None
                    continue
                if self._empty_since is None:
                    self._empty_since, self._grace = now, CLOSE_AFTER
                if now - self._empty_since >= self._grace:
                    self._stop()
                    return

    def joined(self, wid):
        with self._lock:
            self._live[wid] = self._live.get(wid, 0) + 1
            self._lost.pop(wid, None)

    def dropped(self, wid):
        with self._lock:
            n = self._live.get(wid, 0) - 1
            if n > 0:
                self._live[wid] = n
                return
            self._live.pop(wid, None)
            if wid not in self._closed:
                self._lost[wid] = time.time()

    def closed(self, wid):
        with self._lock:
            self._closed.add(wid)
            self._lost.pop(wid, None)


def window_id(path):
    wid = (parse_qs(urlsplit(path).query).get("id") or [""])[0]
    return wid[:40] if wid.isalnum() else "unknown"


class Server(socketserver.ThreadingTCPServer):
    # On Windows, "reuse address" lets a SECOND copy share the port and silently split your
    # saves between two servers - so only turn it on elsewhere.
    allow_reuse_address = not sys.platform.startswith("win")
    daemon_threads = True


def show_message(text):
    """A Windows message box, since there's no console window to print to."""
    if sys.platform.startswith("win"):
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "MinKitchen", 0x40)
    else:
        print(text)


def find_chrome():
    """Chrome's location, or None. Checks where Windows records it, then the usual folders."""
    if sys.platform.startswith("win"):
        import winreg
        key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe"
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(root, key) as k:
                    path = winreg.QueryValue(k, None)
                if path and os.path.exists(path):
                    return path
            except OSError:
                pass
        for base in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            folder = os.environ.get(base)
            path = os.path.join(folder, "Google", "Chrome", "Application", "chrome.exe") if folder else ""
            if path and os.path.exists(path):
                return path
        return None
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        path = shutil.which(name)
        if path:
            return path
    return None


def open_app():
    """Opens the app in its own Chrome window (no tabs or address bar), or a normal tab."""
    url = "http://localhost:%d" % PORT
    chrome = find_chrome()
    if chrome:
        try:
            subprocess.Popen([chrome, "--app=" + url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except OSError:
            pass
    webbrowser.open(url)


def kitchen_already_running():
    """True if the program on our port is MinKitchen (not some other app)."""
    try:
        conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=3)
        conn.request("HEAD", "/data")
        resp = conn.getresponse()
        conn.close()
        return resp.status == 200 and resp.getheader("X-Data-Version") is not None
    except OSError:
        return False


def main():
    ensure_data()
    try:
        Changes.version = version_of(read_raw() or b"")
    except DataFileError:
        pass
    try:
        server = Server(("0.0.0.0", PORT), Handler)
    except OSError:
        if kitchen_already_running():
            # Opened again while it's running (say, from the Start menu): just show the app.
            open_app()
            return
        show_message("Port %d is already in use by another program.\n\n"
                     "Close that program, or change PORT near the top of MinKitchen.pyw, "
                     "then try again." % PORT)
        return
    try:
        server.key = phone_key()
    except OSError:
        server.key = secrets.token_hex(32)   # can't save it: phones just re-enter the code next time
    servers = [server]
    server.phone_port = PORT
    try:
        phone = Server(("0.0.0.0", PHONE_PORT), Handler)
        phone.key = server.key
        servers.append(phone)
        server.phone_port = phone.phone_port = PHONE_PORT
    except OSError:
        pass     # something else uses it; the phone uses PORT instead
    def stop():
        for s in servers:
            s.shutdown()
    # shutdown() waits for the server loop to finish, so it runs on its own thread.
    presence = Presence(lambda: threading.Thread(target=stop).start())
    for s in servers:
        s.presence = presence
    for s in servers[1:]:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    threading.Timer(1.0, open_app).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for s in servers:
            s.server_close()


# ---------------------------------------------------------------- the app (HTML/CSS/JS) ----
# Edit freely - it's plain HTML. (Must never contain three single quotes in a row.)
APP_HTML = r'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="theme-color" content="#dcc9f4">
<link rel="manifest" href="manifest.webmanifest">
<link rel="icon" href="data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%22%20viewBox%3D%220%200%2032%2032%22%3E%3Crect%20x%3D%221.4%22%20y%3D%221.4%22%20width%3D%2229.2%22%20height%3D%2229.2%22%20rx%3D%228%22%20fill%3D%22%236c6cf2%22%20stroke%3D%22%23241f19%22%20stroke-width%3D%222.4%22%2F%3E%3Cg%20fill%3D%22none%22%20stroke%3D%22%23fff%22%20stroke-width%3D%222.2%22%20stroke-linecap%3D%22round%22%20stroke-linejoin%3D%22round%22%3E%3Cpath%20d%3D%22M10%207.5c-.9%201.3%20.9%202.3%200%203.6%22%2F%3E%3Cpath%20d%3D%22M16%207c-.9%201.3%20.9%202.3%200%203.6%22%2F%3E%3Cpath%20d%3D%22M22%207.5c-.9%201.3%20.9%202.3%200%203.6%22%2F%3E%3Cpath%20d%3D%22M6.5%2017h19a9.5%209.5%200%200%201-19%200z%22%2F%3E%3C%2Fg%3E%3C%2Fsvg%3E">
<title>MinKitchen</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=Baloo+2:wght@500;600;700;800&family=Nunito:wght@400;500;600;700;800&display=swap');
  :root{
    --bg:#f4edd9; --card:#ffffff; --ink:#241f19; --muted:#5f5648; --line:#e7dcc6; --edge:#241f19;
    --accent:#6c6cf2; --accent-soft:#e5e5fd; --accent-ink:#463bcf; --lime:#c2e85c;
    --ok-bg:#c2e85c; --ok-ink:#4a8420; --low-bg:#ffd23d; --low-ink:#d19a00;
    --out-bg:#f78aa2; --out-ink:#b02a56;
    --shadow:2px 2px 0 var(--edge);
    --radius:16px;
  }
  *{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
  /* purple scrollbar thumb (otherwise default) */
  ::-webkit-scrollbar{width:14px;height:14px}
  ::-webkit-scrollbar-track{background:transparent}
  ::-webkit-scrollbar-thumb{background:var(--accent);border-radius:8px}
  *{scrollbar-color:var(--accent) transparent}
  body{margin:0;color:var(--ink);
    font-family:'Nunito','Segoe UI',-apple-system,BlinkMacSystemFont,Roboto,Helvetica,Arial,sans-serif;
    font-size:16px;line-height:1.5;padding-bottom:82px;font-weight:600;background:transparent;overflow-x:clip;max-width:100%}
  html{min-height:100%;background:linear-gradient(165deg,#d8eef4 0%,#e6e1fb 46%,#fbe2f0 100%) fixed;overflow-x:clip}
  h1,h2,h3{margin:0}
  button{font:inherit;cursor:pointer;border:none;background:none;color:inherit}
  input,select,textarea{font:inherit;color:var(--ink)}
  svg{display:block}
  h1,h2,h3,.viewhead h2,.sheet h3,header .title{font-family:'Baloo 2','Nunito',sans-serif;letter-spacing:.2px}
  ::selection{background:var(--accent-soft);color:var(--accent-ink)}
  input,textarea,select{accent-color:var(--accent)}
  select:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}
  option{background:var(--card);color:var(--ink)}
  option:checked{background:var(--accent-soft)}
  .chevsel{appearance:none;-webkit-appearance:none;-moz-appearance:none;
    background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%23241f19' stroke-width='2.6' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M6 9l6 6 6-6'/%3E%3C/svg%3E");
    background-repeat:no-repeat;background-position:right 11px center;padding-right:34px !important;cursor:pointer}
  header{position:sticky;top:0;z-index:20;color:var(--ink);
    background:linear-gradient(110deg,#c3d4f7 0%,#dcc9f4 55%,#f6cde3 100%);
    padding:13px 16px;display:flex;align-items:center;gap:11px;border-bottom:2px solid var(--edge)}
  header .title{font-size:21px;font-weight:800;letter-spacing:.4px;flex:1}
  header .brandicon{width:32px;height:32px;display:grid;place-items:center;background:#fff;border:1px solid var(--edge);border-radius:11px;flex:none}
  header .brandicon svg{width:19px;height:19px;color:var(--accent);stroke-width:2.4}
  header button{color:var(--ink);width:40px;height:40px;border-radius:12px;display:grid;place-items:center}
  header button:active{background:rgba(0,0,0,.07)}
  header button svg{width:22px;height:22px}
  main{max-width:820px;margin:0 auto;padding:14px 14px 30px}
  .viewhead{display:flex;align-items:center;gap:10px;margin:6px 2px 14px}
  .viewhead h2{font-size:23px;font-weight:800}
  .viewhead .count{color:var(--muted);font-size:14px;font-weight:600}
  .tools{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px}
  .search{flex:1;min-width:120px;display:flex;align-items:center;gap:8px;background:var(--card);
    border:1px solid var(--edge);border-radius:12px;padding:8px 12px}
  .search svg{width:18px;height:18px;color:var(--muted);flex:none}
  .search input{border:none;background:none;outline:none;flex:1;font-size:15px;min-width:0}
  .search .clearx{flex:none;width:26px;height:26px;display:grid;place-items:center;color:var(--muted);border-radius:50%}
  .search .clearx svg{width:15px;height:15px}
  .search .clearx:active{background:var(--accent-soft)}
  .dirbtn{display:inline-flex;align-items:center;justify-content:center;min-width:42px;min-height:38px;background-color:var(--card);border:1px solid var(--edge);border-radius:12px;color:var(--ink);font-size:16px;font-weight:800;cursor:pointer}
  .dirbtn:active{background:var(--accent-soft)}
  select.filter,.csel.filter{background-color:var(--card);border:1px solid var(--edge);border-radius:12px;padding:8px 12px;font-size:14px;font-weight:800;color:var(--ink)}
  .card{background:linear-gradient(155deg,#ffffff 0%,#f6f1ff 100%);border:1px solid var(--edge);border-radius:var(--radius);
    padding:14px 15px;margin-bottom:15px;box-shadow:var(--shadow)}
  .card .row1{display:flex;align-items:flex-start;gap:10px}
  .card .nm{font-size:17px;font-weight:700;flex:1;line-height:1.25}
  .card .sub{color:var(--muted);font-size:13.5px;margin-top:3px;display:flex;flex-wrap:wrap;gap:3px 0;align-items:center}
  .card .sub>span+span::before{content:"\2022";margin:0 9px;opacity:.5}
  .card .notes{color:var(--muted);font-size:13.5px;margin-top:8px;font-style:italic;white-space:pre-line}
  .chips{display:flex;gap:6px;flex-wrap:wrap;margin-top:9px;align-items:center}
  .chip{font-size:12px;font-weight:800;padding:2px 10px;border-radius:999px;background:var(--accent-soft);color:var(--accent-ink);white-space:nowrap;border:1px solid var(--edge);box-shadow:1px 1px 0 var(--edge)}
  .chip.ok{background:var(--ok-bg);color:#241f19} .chip.low{background:var(--low-bg);color:#241f19} .chip.out{background:var(--out-bg);color:#241f19}
  .badge-ok{width:27px;height:27px;border-radius:50%;background:var(--ok-bg);color:#241f19;display:grid;place-items:center;flex:none;border:1px solid var(--edge);box-shadow:1px 1px 0 var(--edge)}
  .badge-ok svg{width:16px;height:16px;stroke-width:3}
  .stepper{display:flex;align-items:center;gap:0;border:1px solid var(--edge);border-radius:10px;overflow:hidden;flex:none}
  .stepper button{width:38px;height:34px;font-size:20px;font-weight:700;color:var(--accent-ink);display:grid;place-items:center}
  .stepper button:active{background:var(--accent-soft)}
  .stepper .val{min-width:46px;text-align:center;font-weight:800;font-size:16px;border-left:1px solid var(--line);border-right:1px solid var(--line);height:34px;line-height:34px}

  .qval{border:1px solid var(--edge);border-radius:10px;padding:7px 15px;font-weight:800;font-size:16px;background:var(--card);color:var(--ink);min-width:44px;text-align:center}
  .qwrap{display:flex;align-items:center;gap:8px;flex:none}

  .linkbtn{color:var(--accent-ink);font-weight:700;font-size:13.5px}
  :focus-visible{outline:2px solid var(--accent-ink);outline-offset:2px}
  .card[role=button]{cursor:pointer}
  .cardactions{display:flex;gap:14px;margin-top:11px;padding-top:10px;border-top:1px solid rgba(60,50,35,.16)}
  .empty{text-align:center;color:var(--muted);padding:46px 20px}
  .empty .big{width:64px;height:64px;margin:0 auto 12px;color:#b7b7ee}
  .empty .big svg{width:64px;height:64px}
  .group-h{font-size:13px;font-weight:800;text-transform:uppercase;letter-spacing:.6px;color:var(--muted);margin:18px 4px 8px}
  .mk-yes{border-left:5px solid var(--ok-ink)} .mk-close{border-left:5px solid var(--low-ink)} .mk-no{border-left:5px solid var(--line)}
  .missing{margin-top:9px;font-size:13.5px}
  .missing b{color:var(--out-ink)}
  .rd-ing{display:flex;align-items:center;gap:10px;padding:9px 0;border-bottom:1px solid rgba(60,50,35,.16)}
  .rd-ing .mark{width:22px;height:22px;border-radius:50%;display:grid;place-items:center;flex:none}
  .rd-ing .mark svg{width:13px;height:13px;stroke-width:3}
  .rd-ing .mark.have{background:var(--ok-bg);color:#241f19} .rd-ing .mark.no{background:var(--out-bg);color:#241f19}
  .rd-steps{white-space:pre-wrap;margin-top:6px;line-height:1.6}
  .rd-steps code{background:var(--accent-soft);color:var(--accent-ink);padding:1px 7px;border-radius:6px;font-weight:800;word-break:break-all}
  .fab{position:fixed;right:18px;bottom:94px;width:58px;height:58px;border-radius:50%;background:var(--accent);color:#fff;
    display:grid;place-items:center;border:1px solid var(--edge);box-shadow:var(--shadow);z-index:25}
  .fab svg{width:26px;height:26px;stroke-width:2.4}
  .fab:active{transform:translate(2px,2px);box-shadow:none}
  nav{position:fixed;left:0;right:0;bottom:0;z-index:30;background:linear-gradient(110deg,#e0e8fb 0%,#ece0f8 55%,#fbe6f2 100%);border-top:2px solid var(--edge);
    display:flex;justify-content:space-around;padding:8px 6px calc(8px + env(safe-area-inset-bottom));gap:4px}
  nav button{flex:1;display:flex;flex-direction:column;align-items:center;gap:4px;padding:4px 2px;color:var(--muted);font-size:11px;font-weight:800;background:none;border:none}
  nav .navico{width:36px;height:36px;display:grid;place-items:center;background:#fff;border:1px solid var(--edge);border-radius:11px}
  nav .navico svg{width:20px;height:20px;color:var(--tab)}
  nav button.active{color:var(--ink)}
  nav button.active .navico{background:var(--tab);box-shadow:1.5px 1.5px 0 var(--edge)}
  nav button.active .navico svg{color:#fff}
  .scrim{position:fixed;inset:0;background:rgba(20,15,40,.5);z-index:40;display:none;align-items:flex-end;justify-content:center}
  .scrim.show{display:flex}
  .sheet{background:var(--card);width:100%;max-width:560px;max-height:92vh;overflow:hidden;border-radius:22px 22px 0 0;border:1px solid var(--edge);display:flex;flex-direction:column}
  .sheet-scroll{overflow-y:auto;min-height:0;padding:18px 18px calc(24px + env(safe-area-inset-bottom))}
  @media(min-width:560px){.scrim{align-items:center}.sheet{border-radius:22px}}
  .sheet h3{font-size:19px;margin-bottom:14px}
  .field{margin-bottom:12px}
  .field label{display:block;font-size:13px;font-weight:700;color:var(--muted);margin-bottom:5px}
  .field input,.field select,.field textarea,.field .csel,.field .cdate{width:100%;padding:11px 12px;border:1px solid var(--edge);border-radius:12px;background-color:#fff;outline:none;font-size:15px;font-weight:600}
  .field input:focus,.field select:focus,.field textarea:focus{border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}
  .field textarea{resize:vertical;min-height:70px}
  .field textarea::-webkit-resizer{background:transparent}
  .fieldhead{font-size:13px;font-weight:700;color:var(--muted);margin:16px 2px 6px}
  .partmeta{display:flex;gap:5px;margin:1px 0 7px}
  .partmeta .altprep{margin:0;flex:1;min-width:0;width:auto}
  .altprep{width:100%;margin:1px 0 7px;padding:7px 10px;border:1px dashed var(--line);border-radius:9px;background:var(--card);outline:none;font-size:12.5px;font-weight:600;color:var(--ink)}
  .altprep:focus{border-style:solid;border-color:var(--accent)}
  .reqctrls{flex:none;display:inline-flex;gap:3px;margin-left:2px}
  .reqctrls button,.altx{width:27px;height:31px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--muted);font-size:13px;font-weight:800;display:grid;place-items:center;flex:none;padding:0}
  .reqctrls button:active,.altx:active{background:var(--accent-soft)}
  .orsubline{margin:3px 0 7px;display:flex;align-items:center;gap:6px}
  .optchk{margin-left:auto;display:inline-flex;align-items:center;gap:5px;font-size:12.5px;font-weight:700;color:var(--muted)}
  .optchk input{width:15px;height:15px;accent-color:var(--accent)}
  .mark.opt{background:var(--line);color:var(--muted);font-weight:800}
  .optnote{color:var(--muted);font-weight:700;font-style:italic;font-size:12px;margin-left:6px}
  .shopitem{padding:9px 2px;border-bottom:1px solid rgba(60,50,35,.14);font-weight:700}
  .shopitem .optnote{font-style:normal}
  .ckopt{display:inline-flex;align-items:center;gap:8px;font-weight:700}
  .ckopt input{width:18px;height:18px;accent-color:var(--accent)}
  .grid2{display:grid;grid-template-columns:1fr 1fr;gap:10px}

  .btnrow{display:flex;gap:10px;margin-top:16px}
  .btn{flex:1;padding:12px;border-radius:12px;font-weight:800;font-size:15px;text-align:center;border:1px solid var(--edge);box-shadow:1.5px 1.5px 0 var(--edge)}
  .btn:active{transform:translate(1.5px,1.5px);box-shadow:none}
  .btn.primary{background:var(--lime);color:var(--ink)}
  .btn.ghost{background:#fff;color:var(--ink)}
  .btn.danger{background:var(--out-bg);color:#241f19;flex:none;padding:12px 16px}
  .addline{color:var(--accent-ink);font-weight:800;font-size:14px;margin-top:2px;display:block;padding:2px 0}
  .cookrow{display:flex;align-items:center;gap:10px;padding:9px 0;border-bottom:1px solid rgba(60,50,35,.16)}
  .cookrow .ck-nm{font-weight:700;font-size:15px}
  .cookrow .ck-in{width:52px;text-align:center;border:none;border-left:1px solid var(--line);border-right:1px solid var(--line);height:34px;font-weight:800;font-size:15px;background:var(--card);outline:none;-moz-appearance:textfield}
  .cookrow .ck-in::-webkit-outer-spin-button,.cookrow .ck-in::-webkit-inner-spin-button{-webkit-appearance:none;margin:0}
  .cookrow .ck-u{min-width:38px;font-size:13px;color:var(--muted)}
  .ckline{display:flex;align-items:center;gap:10px;font-size:15px;font-weight:600}
  .ckline input{width:20px;height:20px;accent-color:var(--accent)}
  .ckpick{padding:7px 9px;border:1px solid var(--edge);border-radius:9px;background-color:var(--card);font-weight:700;font-size:14px;color:var(--ink);max-width:190px}
  .sec{border:1px solid var(--edge);border-radius:12px;padding:10px 10px 6px;margin-bottom:10px;background:var(--card)}
  .sechead{display:flex;gap:8px;align-items:center;margin-bottom:8px}
  .sectitle{flex:1;padding:8px 10px;border:1px solid var(--edge);border-radius:9px;background:var(--card);font-weight:700;font-size:14px;outline:none}

  .req{border-left:3px solid var(--accent-soft);padding-left:8px;margin:6px 0 10px}
  .altrow{display:flex;gap:5px;align-items:center;margin-bottom:3px}
  .orlbl{flex:none;width:16px;font-size:11px;font-weight:800;color:var(--muted);text-align:center;text-transform:uppercase}
  .altname{flex:1;min-width:0;padding:9px 10px;border:1px solid var(--edge);border-radius:9px;background:var(--card);outline:none;font-size:14px;font-weight:600}
  .altnum{flex:none;width:46px;text-align:center;padding:9px 4px;border:1px solid var(--edge);border-radius:9px;background:var(--card);outline:none;font-size:14px;font-weight:600;-moz-appearance:textfield}
  .altnum::-webkit-outer-spin-button,.altnum::-webkit-inner-spin-button{-webkit-appearance:none;margin:0}
  .altunit{flex:none;width:70px;padding:9px 18px 9px 8px !important;border:1px solid var(--edge);border-radius:9px;background-color:var(--card);font-size:13px;font-weight:700;color:var(--ink);background-position:right 4px center;background-size:12px}
  .altname:focus,.altnum:focus,.altunit:focus{border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}
  .orsubline .linkbtn{font-size:12.5px}
  .addsec{color:var(--accent-ink);font-weight:800;font-size:14px;margin:2px 0 6px;display:block;padding:2px 0}
  .reqtext .alt{color:var(--muted)}
  .reqtext .alt-have{color:var(--ink);font-weight:600}
  .reqtext .orsep{margin:0 7px;font-size:11px;font-weight:800;color:var(--muted);text-transform:uppercase}
  .reqtext .amt2{color:var(--muted);font-weight:400}
  .reqtext .prepnote{color:var(--muted);font-weight:400;font-style:italic}
  .srclink{color:var(--accent-ink);font-weight:700;word-break:break-all}
  .reqtext .short{color:var(--out-ink);font-weight:700;font-size:12.5px;white-space:nowrap}
  .reqtext .noamt{color:var(--muted);font-style:italic;font-weight:400;font-size:12.5px}
  .needsamt{color:var(--accent-ink);font-weight:700}
  .servscale{display:flex;align-items:center;gap:9px;margin:12px 0 4px;font-weight:700;font-size:14px;color:var(--muted)}
  .servscale .stepper .val{min-width:40px}
  #toast{position:fixed;left:50%;bottom:96px;transform:translateX(-50%) translateY(20px);background:var(--ink);color:var(--bg);
    padding:11px 18px;border-radius:999px;font-weight:700;font-size:14px;opacity:0;transition:.25s;z-index:60;pointer-events:none;max-width:calc(100vw - 32px);text-align:center}
  #toast.show{opacity:1;transform:translateX(-50%) translateY(0)}
  .menuwrap{position:fixed;top:58px;right:12px;width:240px;background:#fff;border:1px solid var(--edge);border-radius:12px;box-shadow:var(--shadow);z-index:50;padding:5px;display:none}
  .menuwrap.show{display:block}
  .menuwrap button{display:block;width:100%;text-align:left;padding:10px 12px;border-radius:8px;font-size:14px;font-weight:700;color:var(--ink)}
  .menuwrap button:hover{background:var(--accent-soft)}
  .menuwrap .sep{height:1px;background:var(--line);margin:4px 6px}
  .hint{font-size:12.5px;color:var(--muted);margin:2px 2px 12px}
  .convrow{display:grid;grid-template-columns:1fr 82px 14px 1fr 82px;gap:6px;align-items:center}
  .convrow input{width:100%;padding:11px 10px;border:1px solid var(--edge);border-radius:12px;background:#fff;outline:none;font-size:15px;font-weight:600;text-align:center}
  .convrow .conveq{text-align:center;font-weight:800;color:var(--muted)}
  .subhint{font-size:11.5px;color:var(--muted);margin-top:6px;line-height:1.45}

  #cover{position:fixed;inset:0;background:var(--bg);z-index:80;display:grid;place-items:center;text-align:center;padding:30px}
  #cover .box{max-width:440px}
  #cover h2{font-size:20px;margin-bottom:10px}
  #cover p{color:var(--muted);line-height:1.6}
  #cover code{background:var(--accent-soft);color:var(--accent-ink);padding:2px 7px;border-radius:6px;font-size:14px}
  .spin{width:38px;height:38px;border:4px solid var(--line);border-top-color:var(--accent);border-radius:50%;animation:sp 1s linear infinite;margin:0 auto 16px}
  @keyframes sp{to{transform:rotate(360deg)}}

/* confirm dialog */
#confirm{align-items:center}
.cfsheet{max-width:360px;border-radius:20px;padding:20px}
.cfmsg{font-weight:800;font-size:16.5px;line-height:1.4;margin-bottom:4px;font-family:'Baloo 2','Nunito',sans-serif}
/* instruction timers */
.rd-steps .timer{color:var(--accent-ink);font-weight:700;text-decoration:underline dotted;text-underline-offset:2px;cursor:pointer}
#timerBar{position:fixed;left:12px;right:12px;bottom:calc(74px + env(safe-area-inset-bottom));z-index:55;display:none;align-items:center;gap:10px;padding:10px 14px;background:var(--accent);color:#fff;border:1px solid var(--edge);border-radius:12px;box-shadow:var(--shadow)}
#timerBar.show{display:flex}
body.timer-on .fab{bottom:146px}
#timerBar.done{background:var(--low-bg);color:var(--ink)}
#timerBar .tlabel{font-weight:700;flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#timerBar .tclock{font-family:'Baloo 2',sans-serif;font-weight:800;font-size:21px;min-width:62px;text-align:center;flex:none}
#timerBar .tbtn{flex:none;background:#fff;color:var(--ink);border:1px solid var(--edge);border-radius:9px;padding:6px 12px;font-weight:800;font-size:13px}

/* combination substitutions editor */
.reqbar{display:flex;align-items:center;margin-bottom:6px}
.reqbar .optchk{margin-left:0}
.reqbar .reqctrls{margin-left:auto}
.orline{display:flex;align-items:center;gap:8px;margin:5px 0}
.orline span{font-size:11px;font-weight:800;color:var(--muted);text-transform:uppercase}
.orline::before,.orline::after{content:"";flex:1;height:1px;background:var(--line)}
.andline{margin:1px 0 7px 20px}
.andline .linkbtn{font-size:12.5px}
.cookgroup{padding:9px 0;border-bottom:1px solid rgba(60,50,35,.12)}
.cookgroup.off{opacity:.5}
.ck-sub2{font-size:14px;font-weight:700;margin-bottom:2px}
.cookgroup .cookrow{border-bottom:none;padding:5px 0 0}

/* nutrition panel */
.nutrow{display:flex;gap:8px;margin:2px 0 4px}
.nutcell{flex:1;background:#fff;border:1px solid var(--edge);border-radius:12px;padding:10px 6px;text-align:center;box-shadow:1.5px 1.5px 0 var(--edge)}
.nutcell b{display:block;font-family:'Baloo 2',sans-serif;font-weight:800;font-size:18px;color:var(--ink);line-height:1.1}
.nutcell span{font-size:11px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.4px}
.nuthint{font-size:11.5px;color:var(--muted);margin-top:2px;font-style:italic}

.cfsave3{flex-wrap:wrap}
.cfsave3 button{flex:1;min-width:104px}

/* custom dropdown control + popup */
.csel{appearance:none;text-align:left;display:inline-flex;align-items:center;background-color:var(--card);border:1px solid var(--edge);border-radius:9px;color:var(--ink);font-weight:700;cursor:pointer;white-space:nowrap;overflow:hidden;min-height:38px}
.csel .csel-lab{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.csel:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}
.cselpop{position:fixed;z-index:100;max-width:calc(100vw - 16px);background:#fff;border:1px solid var(--edge);border-radius:12px;box-shadow:var(--shadow);max-height:262px;overflow-y:auto;overflow-x:hidden;padding:5px;-webkit-overflow-scrolling:touch}
.cselopt{padding:10px 12px;border-radius:8px;font-weight:700;font-size:14px;color:var(--ink);cursor:pointer;white-space:nowrap}
.cselopt:hover{background:var(--accent-soft)}
.cselopt.sel{background:var(--accent-soft);color:var(--accent-ink)}

/* custom calendar */
.cdate{appearance:none;display:flex;align-items:center;justify-content:space-between;gap:8px;cursor:pointer;text-align:left;background-color:#fff;color:var(--ink);font-weight:700}
.cdate .cdate-lab{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cdate .cdate-lab.ph{color:var(--muted);font-weight:600}
.cdate .cdate-ic{color:var(--muted);flex:none;display:inline-flex;align-items:center}
.cdate:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}
.calpop{position:fixed;z-index:100;max-width:calc(100vw - 16px);background:#fff;border:1px solid var(--edge);border-radius:12px;box-shadow:var(--shadow);padding:10px}
.calhead{display:flex;align-items:center;justify-content:space-between;margin-bottom:8px}
.caltitle{font-weight:800;font-family:'Baloo 2','Nunito',sans-serif;font-size:15px;background:none;color:var(--ink);cursor:pointer;padding:5px 12px;border-radius:8px}
.caltitle:hover{background:var(--accent-soft)}
.caltitle-static{cursor:default}
.caltitle-static:hover{background:none}
.calgrid3{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;margin-top:2px}
.calbig{height:46px;display:grid;place-items:center;border-radius:9px;font-weight:800;font-size:14px;color:var(--ink);cursor:pointer}
.calbig:hover{background:var(--accent-soft)}
.calbig.sel{background:var(--accent);color:#fff}
.calbig.today{box-shadow:inset 0 0 0 1.5px var(--edge)}
.calnav{width:32px;height:32px;border-radius:9px;border:1px solid var(--line);background:#fff;font-size:18px;font-weight:800;color:var(--accent-ink);display:grid;place-items:center}
.calnav:active{background:var(--accent-soft)}
.calgrid{display:grid;grid-template-columns:repeat(7,1fr);gap:2px;grid-auto-rows:34px;align-content:start}
.caldow{margin-bottom:2px}
.caldow-c{text-align:center;font-size:11px;font-weight:800;color:var(--muted);padding:2px 0}
.calcell{height:34px;display:grid;place-items:center;border-radius:9px;font-weight:700;font-size:14px;cursor:pointer;color:var(--ink)}
.calcell:hover{background:var(--accent-soft)}
.calcell.today{box-shadow:inset 0 0 0 1.5px var(--edge)}
.calcell.sel{background:var(--accent);color:#fff}
.calfoot{display:flex;justify-content:space-between;margin-top:8px;padding-top:8px;border-top:1px solid var(--line)}

.reqtext .ingnote{color:var(--muted);font-weight:600;font-size:12.5px}

/* ---- misc helpers, inventory amount lines, sources, share and print ---- */
.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0}
.lblhint{font-weight:600;color:var(--muted);font-size:12px}
.ingexp{color:var(--out-ink);font-weight:800;font-size:12.5px;white-space:nowrap}
/* keyboard highlight in the custom dropdown + calendar */
.cselopt.hl,.calcell.hl,.calbig.hl{outline:2px solid var(--accent);outline-offset:-2px}
/* inventory amount lines: [amount][unit] x [count][remove] */
.packrow{display:grid;grid-template-columns:minmax(0,1fr) 104px 14px 64px 30px;gap:6px;align-items:center;margin-bottom:6px}
.packrow .csel{width:100%;min-width:0}
.packrow .pk-count{text-align:center}
.unitghost{font-size:13px;font-weight:700;color:var(--muted);text-align:center;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.amtx{text-align:center;font-weight:800;color:var(--muted)}
.pk-rm,.pk-rm-sp{width:30px;height:34px}
.pk-rm{border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--muted);font-size:15px;font-weight:800;display:grid;place-items:center;padding:0}
.pk-rm:active{background:var(--accent-soft)}
.addpack{color:var(--accent-ink);font-weight:800;font-size:14px;margin:2px 0 4px;padding:4px 0}
/* recipe sources */
.srcrow{display:grid;grid-template-columns:minmax(0,1fr) 30px;gap:6px;align-items:center;margin-bottom:6px}
/* share dialog */
.sharecol{display:flex;flex-direction:column;gap:10px;margin-top:14px}
.sharecol .btn{flex:none}
/* printable recipe (Share > Print / Save as PDF) */
#printArea{display:none}
@media print{
  html,body{background:#fff !important;padding:0 !important;margin:0}
  body>*:not(#printArea){display:none !important}
  #printArea{display:block}
}
.psheet{font-family:'Nunito','Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#000;max-width:720px;margin:0 auto;padding:12px 4px;font-weight:500;line-height:1.5}
.psheet h1{font-family:'Baloo 2','Nunito',sans-serif;font-size:26px;margin:0 0 2px}
.psheet h2{font-family:'Baloo 2','Nunito',sans-serif;font-size:17px;margin:18px 0 6px;border-bottom:1px solid #999;padding-bottom:2px}
.pmeta{color:#444;font-size:14px}
.pnut{font-size:13px;color:#333;margin-top:6px}
.ping{margin:0;padding-left:20px}
.ping li{margin:3px 0}
.por{font-size:11px;font-weight:800;text-transform:uppercase;color:#555;margin:0 4px}
.popt,.pnote{color:#555;font-style:italic;font-size:13px}
.pinstr,.psrc{white-space:normal}
.psrc{word-break:break-all;font-size:13px}
.pfoot{margin-top:24px;font-size:11px;color:#777;text-align:right}

</style>
</head>
<body>
<div id="cover"><div class="box"><div class="spin"></div><div style="color:var(--muted);font-weight:600">Loading your kitchen…</div></div></div>

<header>
  <span class="brandicon" id="brandIcon"></span>
  <div class="title">MinKitchen</div>
  <button id="menuBtn" title="Menu" aria-label="Menu" aria-haspopup="true" aria-expanded="false"></button>
</header>
<div class="menuwrap" id="menu">
  <button data-act="export">Export my data (.json)</button>
  <button data-act="exporttxt">Export readable list (.txt)</button>
  <button data-act="import">Import data (.json)</button>
  <div class="sep"></div>
  <button data-act="about">About &amp; sync</button>
</div>
<input type="file" id="fileInput" accept="application/json" style="display:none">

<main id="view"></main>
<button class="fab" id="fab" aria-label="Add"></button>
<nav id="nav"></nav>

<div class="scrim" id="scrim"><div class="sheet" id="sheet"></div></div>
<div class="scrim" id="confirm"><div class="sheet cfsheet" id="confirmBox"></div></div>
<div id="timerBar"></div>
<div id="toast"></div>

<script>
/* ============================ ICONS (inline SVG) ============================ */
const SVG=(p,extra="")=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" ${extra}>${p}</svg>`;
const ICONS={
  prepped: SVG('<path d="M8.5 3.5c-.7 1 .7 1.8 0 2.8"/><path d="M12 3c-.7 1 .7 1.8 0 2.8"/><path d="M15.5 3.5c-.7 1 .7 1.8 0 2.8"/><path d="M3 10.5h18a9 9 0 0 1-18 0z"/>'),
  inventory: SVG('<rect x="6" y="2.5" width="12" height="19" rx="2.4"/><path d="M6 10.2h12"/><path d="M9 5.4v2"/><path d="M9 12.6v2.4"/>'),
  recipes: SVG('<path d="M12 6.6C10.4 5.5 8 5 5.4 5H3v13h2.4c2.6 0 5 .5 6.6 1.6"/><path d="M12 6.6C13.6 5.5 16 5 18.6 5H21v13h-2.4c-2.6 0-5 .5-6.6 1.6"/><path d="M12 6.6v13"/>'),
  restock: SVG('<circle cx="9.5" cy="20" r="1.3" fill="currentColor" stroke="none"/><circle cx="17" cy="20" r="1.3" fill="currentColor" stroke="none"/><path d="M3 4h2.2l2.3 11.1a1.2 1.2 0 0 0 1.2 1h8a1.2 1.2 0 0 0 1.2-.95L20.5 8H6.2"/>'),
  search: SVG('<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/>'),
  plus: SVG('<path d="M12 5v14M5 12h14"/>'),
  menu: SVG('<circle cx="12" cy="5" r="1.7" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.7" fill="currentColor" stroke="none"/><circle cx="12" cy="19" r="1.7" fill="currentColor" stroke="none"/>'),
  check: SVG('<path d="M20 6 9 17l-5-5"/>'),
  x: SVG('<path d="M18 6 6 18M6 6l12 12"/>'),
};

/* ============================ CONSTANTS ============================ */
const LOCATIONS = ["Fridge","Freezer","Pantry"];
const INV_CATS = ["Protein","Vegetable","Fruit","Dairy","Grain/Starch","Oils & Fats","Baking","Sauce/Condiment","Canned & Jarred","Frozen","Herbs & Spices","Nuts & Seeds","Beverage","Other"];
const REC_CATS = ["Main","Side","Rice/Grain","Pasta","Noodles","Curry","Soup","Salad","Breakfast","Snack","Dessert","Sauce","Other"];
const UNITS = ["","count","lb","oz","g","cup","fl oz","tbsp","tsp","can","jar","bag","box","bunch","package","mL"];
const GRAD={
  lavender:"linear-gradient(150deg,#ece7fb,#f4e6f8)", pink:"linear-gradient(150deg,#fce1ef,#fbe6f2)",
  rose:"linear-gradient(150deg,#fddfe4,#fce3ea)", peach:"linear-gradient(150deg,#fdead9,#fce4de)",
  amber:"linear-gradient(150deg,#f6ecc9,#f9efd4)", lime:"linear-gradient(150deg,#eef6d1,#f2f8db)",
  green:"linear-gradient(150deg,#dbf0d5,#e6f4e0)", mint:"linear-gradient(150deg,#d6f1ea,#e3f6ee)",
  teal:"linear-gradient(150deg,#d2eef2,#e0f3f5)", sky:"linear-gradient(150deg,#dcecfd,#e8f2fd)",
  blue:"linear-gradient(150deg,#dde3fb,#e7ecfd)", peri:"linear-gradient(150deg,#e4e3fc,#eee7fb)",
  tan:"linear-gradient(150deg,#efe5d4,#f4ecdf)", neutral:"linear-gradient(150deg,#eeeaf2,#f3eff5)"
};
const CAT_TINT={
  "Protein":GRAD.rose,"Vegetable":GRAD.green,"Fruit":GRAD.peach,"Dairy":GRAD.blue,"Grain/Starch":GRAD.amber,
  "Oils & Fats":GRAD.lime,"Baking":GRAD.pink,"Sauce/Condiment":GRAD.lavender,"Canned & Jarred":GRAD.teal,
  "Frozen":GRAD.sky,"Herbs & Spices":GRAD.mint,"Nuts & Seeds":GRAD.tan,"Beverage":GRAD.peri,"Other":GRAD.neutral,
  "Main":GRAD.peri,"Side":GRAD.mint,"Rice/Grain":GRAD.amber,"Pasta":GRAD.peach,"Noodles":GRAD.lime,
  "Curry":GRAD.rose,"Soup":GRAD.sky,"Salad":GRAD.green,"Breakfast":GRAD.peach,"Snack":GRAD.lavender,
  "Dessert":GRAD.pink,"Sauce":GRAD.teal,
  "Fridge":GRAD.sky,"Freezer":GRAD.teal,"Pantry":GRAD.amber
};
function tint(key){return CAT_TINT[key]||GRAD.neutral;}
/* Approx grams per US cup (236.6 ml) for common uncooked/dry ingredients, so the app can
   convert volume<->weight by name (e.g. rice in cups vs a bag logged in lb). Most specific
   (longest) name match wins. Approximate cooking references; the manual field overrides these. */
const DENSITY_G_PER_CUP = [
  ["basmati rice",190],["jasmine rice",195],["brown rice",190],["arborio rice",200],["sushi rice",195],["white rice",190],["rice",190],
  ["all-purpose flour",120],["bread flour",127],["whole wheat flour",120],["almond flour",96],["chickpea flour",92],["besan",92],["flour",120],
  ["powdered sugar",120],["brown sugar",220],["granulated sugar",200],["sugar",200],
  ["kosher salt",240],["sea salt",250],["table salt",273],["salt",273],
  ["rolled oats",90],["oats",90],["quinoa",170],["couscous",175],["semolina",167],["cornmeal",160],
  ["corn starch",128],["cornstarch",128],["baking soda",220],["baking powder",220],["cocoa",85],
  ["red lentils",200],["green lentils",192],["lentils",192],["dal",192],["chickpeas",200],["chana",200],["black beans",190],["beans",190],
  ["panko",60],["breadcrumbs",108],["shredded coconut",80],
  ["honey",340],["maple syrup",322],["peanut butter",258],
  ["butter",227],["ghee",208],["olive oil",216],["avocado oil",216],["coconut oil",218],["vegetable oil",218],["oil",216],["buttermilk",245],["rice vinegar",239],["vinegar",239],["soy sauce",255],["broth",240],["stock",240],
  ["coconut milk",240],["milk",240],["yogurt",245],["water",236],["heavy cream",238],["cream",238],
  ["cashews",130],["cashew",130],["almonds",143],["walnuts",117],["pecans",99],["peanuts",146],["pine nuts",135],["pistachios",123],["nuts",130],
  ["raisins",145],["dates",147],["cranberries",120],["shredded cheese",113],["parmesan",100],["frozen peas",140],["peas",140],["corn",165],["chocolate chips",170],["sesame seeds",144],["flaxseed",168],["chia",163],
  ["garam masala",108],["chili powder",112],["kashmiri chili",95],["red chili",95],["chilli",95],["cumin",100],["coriander",78],["turmeric",130],["paprika",108],["cinnamon",125],["cardamom",90],["cloves",96],["clove",96],["mustard",150],["fennel",90],["black pepper",118],["nutmeg",112],["bay leaf",18],["asafoetida",120],["hing",120],["kasuri methi",30],["methi",30],["fenugreek",120],["curry leaves",20],["ground ginger",84],["cayenne",112],["spice",100],
];
function autoDensity(name){ const n=norm(name); if(!n) return null;
  let best=null,len=-1;
  for(const [k,gpc] of DENSITY_G_PER_CUP){ if(n.includes(k)&&k.length>len){best=gpc;len=k.length;} }
  if(best!=null) return best/236.588;
  return null; }
const NAV=[["prepped","Prepped","#6c6cf2"],["inventory","Inventory","#2fb6c7"],["recipes","Recipes","#8bc53f"],["restock","Restock","#ec5f9e"]];

/* ============================ DATA (server-backed) ============================ */
let DB=null, DATA_VER="";
async function boot(){
  try{
    const r=await fetch("data",{cache:"no-store"});
    if(r.status===401){ location.reload(); return; }   // this device needs the pairing code
    if(r.status===500){ let why=""; try{ why=(await r.json()).error||""; }catch(e){} showConnError(true,why); return; }
    if(!r.ok) throw r.status;
    DATA_VER=r.headers.get("X-Data-Version")||"";
    DB=await r.json(); ensureIds(); BASE=JSON.stringify(DB);
    document.getElementById("cover").style.display="none";
    initChrome(); render();
    /* Lets the PC know this window is open. When every window has closed, MinKitchen
       stops by itself. (It reconnects by itself after a reload.) The PC also uses it to
       say when the other device saved something, so this window shows it right away. */
    const alive=new EventSource("alive?id="+WIN_ID);
    alive.onmessage=function(e){ if(e.data && e.data!==DATA_VER){ if(saving) changedWhileSaving=true; else refreshIfStale(); } };
    window.addEventListener("pagehide",function(e){ if(!e.persisted) navigator.sendBeacon("bye?id="+WIN_ID); });
    /* Lets the phone install MinKitchen as an app (see INSTALL_FILES in the Python part). */
    if("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(function(){});
  }catch(e){ showConnError(false); }
}
function ensureIds(){
  /* Every item needs its own plain letters-and-numbers id (the page builds buttons from it). */
  const seen=new Set();
  ["prepped","inventory","recipes"].forEach(k=>{ (DB[k]||(DB[k]=[])).forEach(x=>{ if(!x.id || !/^[a-z0-9]+$/i.test(String(x.id)) || seen.has(x.id)) x.id=uid(); seen.add(x.id); }); });
  DB.inventory.forEach(i=>{ if(i.startQty===undefined) i.startQty=num(i.qty); });
  DB.prepped.forEach(p=>{ if(p.startServings===undefined) p.startServings=num(p.servings); });
  DB.recipes.forEach(r=>{
    if(!r.sections) r.sections=[{title:"", items:(r.ingredients||[]).map(x=>({alts:[{parts:[{name:x.name||"",amount:x.amount||"",prep:""}]}]}))}];
    delete r.ingredients;
    (r.sections||[]).forEach(sec=>(sec.items||[]).forEach(it=>{ (it.alts||[]).forEach((a,ai)=>{ if(a && !a.parts) it.alts[ai]={parts:[{name:a.name||"",amount:a.amount||"",prep:a.prep||""}]}; }); }));
  });
}
const WIN_ID=uid();
let saveTimer=null,saving=false,dirty=false,savedMsg="",changedWhileSaving=false;
let BASE="";   // the data as this window last loaded it from (or saved it to) the PC
/* The other device saved first. Put this window's changes on top of its newer data, item by
   item: items this window added, edited or deleted win; everything else comes from the PC. */
function mergeOnto(theirs){
  const base=JSON.parse(BASE||"{}");
  ["prepped","inventory","recipes"].forEach(k=>{
    const was=new Map((base[k]||[]).map(x=>[x.id,JSON.stringify(x)])), mine=new Set(DB[k].map(x=>x.id));
    let list=(theirs[k]||[]).filter(x=>!(was.has(x.id)&&!mine.has(x.id)));
    DB[k].forEach(x=>{ if(was.get(x.id)===JSON.stringify(x)) return; const i=list.findIndex(y=>y.id===x.id); if(i>=0) list[i]=x; else list.push(x); });
    theirs[k]=list; });
  return theirs;
}
function save(){ dirty=true; clearTimeout(saveTimer); saveTimer=setTimeout(flush,250); }
async function flush(){
  if(saving) return; saving=true; dirty=false; clearTimeout(saveTimer);
  let r;
  const body=JSON.stringify(DB);
  try{ r=await fetch("data",{method:"POST",headers:{"Content-Type":"application/json","X-Data-Version":DATA_VER},body}); }
  catch(e){ r=null; }
  if(r && r.status===409){ saving=false;
    try{ const g=await fetch("data",{cache:"no-store"}); if(!g.ok) throw 0;
      const ver=g.headers.get("X-Data-Version")||"", theirs=await g.json();
      const mineNow=DB; DB=theirs; ensureIds(); const fresh=JSON.stringify(DB); DB=mineNow;
      DB=mergeOnto(JSON.parse(fresh)); BASE=fresh; DATA_VER=ver; render(); }
    catch(e){ dirty=true; clearTimeout(saveTimer); saveTimer=setTimeout(flush,5000); return; }
    dirty=false; flush(); return; }
  if(r && r.status===401){ dirty=true; saving=false; saveProblem("Not saved \u2014 this device needs the code from the PC again. Reload this page."); return; }
  if(!r || !r.ok){ dirty=true; saving=false;
    let why=""; if(r){ try{ why=(await r.json()).error||""; }catch(e){} }
    saveProblem(r ? "Not saved \u2014 the PC couldn\u2019t write kitchen_data"+(why?" ("+why+")":"")+". Trying again\u2026" : "Not saved \u2014 MinKitchen isn\u2019t running on the PC. Open it there; this will save by itself."); clearTimeout(saveTimer); saveTimer=setTimeout(flush,5000); return; }
  try{ DATA_VER=(await r.json()).version||r.headers.get("X-Data-Version")||DATA_VER; }catch(e){}
  BASE=body;
  saving=false; saveProblem("");
  if(savedMsg){ toast(savedMsg); savedMsg=""; }
  if(dirty) flush();
  else if(changedWhileSaving){ changedWhileSaving=false; refreshIfStale(); }
}
/* A bar that stays on screen while changes aren't saved, with the reason. */
function saveProblem(msg){
  let bar=document.getElementById("saveBar");
  if(!msg){ if(bar) bar.remove(); return; }
  if(!bar){ bar=document.createElement("div"); bar.id="saveBar";
    bar.style.cssText="position:fixed;left:12px;right:12px;top:12px;z-index:9999;background:#f78aa2;color:#241f19;border:2px solid #241f19;border-radius:14px;padding:10px 14px;font-weight:700;box-shadow:2px 2px 0 #241f19";
    document.body.appendChild(bar); }
  bar.textContent=msg;
}
/* Warn before closing the window with changes that haven't saved yet. */
window.addEventListener("beforeunload",function(e){ if(dirty||saving){ e.preventDefault(); e.returnValue=""; } });
/* Load the latest data from the PC (used after another device saved). Closes any open form. */
async function reloadFromServer(){
  try{ const r=await fetch("data",{cache:"no-store"}); if(!r.ok) return false;
    DATA_VER=r.headers.get("X-Data-Version")||""; DB=await r.json(); ensureIds(); BASE=JSON.stringify(DB);
    closeConfirm(); closeSheet(); render(); return true; }catch(e){ return false; }
}
/* When you come back to the app (switch tabs, unlock your phone), pick up changes made on the other device.
   When you leave, save anything still waiting. */
function anythingOpen(){ return $("#scrim").classList.contains("show")||$("#confirm").classList.contains("show"); }
async function refreshIfStale(){
  if(!DB || dirty || saving || anythingOpen()) return;
  try{ const r=await fetch("data",{method:"HEAD",cache:"no-store"}); const v=r.ok?r.headers.get("X-Data-Version"):null;
    if(v!=null && v!==DATA_VER && !dirty && !saving && !anythingOpen()) reloadFromServer(); }catch(e){}
}
document.addEventListener("visibilitychange",function(){ if(document.hidden){ if(dirty) flush(); } else refreshIfStale(); });
window.addEventListener("focus",refreshIfStale);
function showConnError(badFile,why){
  document.getElementById("cover").innerHTML = badFile ? `<div class="box">
    <h2>Your data file couldn't be read</h2>
    <p><b>kitchen_data.json</b> looks damaged, so the app stopped instead of showing an empty kitchen (which could overwrite it). Fix or replace that file, or use a backup from <b>Export my data</b>.</p>
    ${why?`<p style="color:var(--muted);font-size:13px">Details: ${esc(why)}</p>`:""}
    <div class="btnrow"><button class="btn primary" onclick="location.reload()">Try again</button></div>
  </div>` : `<div class="box">
    <div style="color:var(--accent);width:56px;height:56px;margin:0 auto 14px">${ICONS.prepped}</div>
    <h2>Can't reach your kitchen</h2>
    <p>Open MinKitchen on your PC, then try again.</p>
    <div class="btnrow"><button class="btn primary" onclick="location.reload()">Try again</button></div>
  </div>`;
}
function uid(){ return Date.now().toString(36)+Math.random().toString(36).slice(2,7); }

/* ============================ HELPERS ============================ */
const $=(s,r=document)=>r.querySelector(s);
const norm=s=>(s||"").toString().trim().toLowerCase();
const num=v=>{ const n=parseFloat(v); return isNaN(n)?0:n; };
function qtyStr(i){ const u=i.unit&&i.unit!=="count"?" "+i.unit:""; return fmtQty(i.qty)+u; }   // "2 lb", "3" (not "3 count")
function servStr(n){ n=num(n); return fmtQty(n)+" "+(n===1?"serving":"servings"); }
function daysUntil(dateStr){ if(!dateStr) return null; const d=new Date(dateStr+"T00:00:00"); if(isNaN(d)) return null;
  const t=new Date(); t.setHours(0,0,0,0); return Math.round((d-t)/86400000); }
const SOON_DAYS=7; // "use soon" = expires within this many days
function freshness(bestBy){ const dd=daysUntil(bestBy); if(dd===null) return null;
  if(dd<0) return {t:"EXPIRED",c:"out"}; if(dd<=SOON_DAYS) return {t:"USE SOON",c:"low"}; return {t:"FRESH",c:"ok"}; }
function isExpired(item){ if(!item) return false; const dd=daysUntil(item.bestBy); return dd!=null && dd<0; }
function partExpired(p){ if(!p||!p.name||!p.name.trim()) return false; if(ALWAYS_OK.has(norm(p.name))) return false; return isExpired(invByName(p.name)); }
function restockStatus(i){ const ls=levelStatus(i); if(ls.t==="OUT") return {t:"OUT",c:"out"}; if(isExpired(i)) return {t:"EXPIRED",c:"out"}; if(ls.t==="LOW") return {t:"LOW",c:"low"}; return {t:"OK",c:"ok"}; }
/* Automatic low/out level. Threshold is 25% of the amount you started with
   (the amount bought / batch made). A manual alertAt still wins if one exists. */
function levelStatus(item){
  const isPrep = ('servings' in item);
  const cur  = num(isPrep ? item.servings : item.qty);
  const base = num(isPrep ? item.startServings : item.startQty) || cur;
  const manual = num(item.alertAt);
  const thr = manual>0 ? manual : base*0.25;
  if(cur<=0) return {t:"OUT",c:"out"};
  if(cur<=thr) return {t:"LOW",c:"low"};
  return {t:"OK",c:"ok"};
}
/* Guess an inventory category from the item name (user can override). */
function guessCategory(name){
  const n=norm(name); const has=(...ws)=>ws.some(w=>n.includes(w));
  if(has("lemon juice","lime juice")) return "Sauce/Condiment";
  if(has("peanut butter","almond butter","cashew","almond","peanut","walnut","pecan","pistachio","flaxseed","flax","chia","sesame seed","sunflower seed","pumpkin seed","hemp seed","pine nut","nuts","seeds")) return "Nuts & Seeds";
  if(has("ghee","olive oil","avocado oil","vegetable oil","canola","sesame oil","coconut oil","cooking spray"," pam","pam ","lard","shortening","margarine")) return "Oils & Fats";
  if(has("butter") && !has("buttermilk","peanut","almond")) return "Oils & Fats";
  if(has("flour","sugar","baking soda","baking powder","corn starch","cornstarch","yeast","cocoa","vanilla","molasses","powdered","icing","sprinkles","food coloring","milk powder","condensed milk","chocolate chip","brown sugar")) return "Baking";
  if(has("ground ginger","garlic powder","onion powder","ginger powder","pepper flakes","chili flakes","chilli flakes","salt","black pepper","peppercorn","cumin","paprika","turmeric","coriander","masala","curry powder","chili powder","cinnamon","oregano","basil","thyme","rosemary","bay leaf","fenugreek","cardamom","clove","nutmeg","garam","seasoning","spice","dried ")) return "Herbs & Spices";
  if(has("canned","can of","jar of","crushed tomato","tomato paste","tomato sauce","beans","chickpea","coconut milk","broth","stock","kimchi","olives","pickle")) return "Canned & Jarred";
  if(has("sauce","ketchup","mustard","mayo","mayonnaise","sriracha","aioli","soy sauce","fish sauce","worcestershire","vinegar","salsa","dressing","hoisin","teriyaki","gochujang","relish","syrup")) return "Sauce/Condiment";
  if(has("milk","cheese","yogurt","cream","paneer","kefir")) return "Dairy";
  if(has("chicken","beef","pork","turkey","lamb","bacon","sausage","tofu","tempeh","salmon","tuna","shrimp","seitan","ground ") || /(^|[^a-z])eggs?([^a-z]|$)/.test(n)) return "Protein";
  if(has("frozen")) return "Frozen";
  if(has("juice","soda","cola","shake","coffee","tea","kombucha","lemonade","sparkling","beer","wine")) return "Beverage";
  if(has("rice","pasta","noodle","quinoa","bread","oats","oatmeal","tortilla","couscous","barley","cereal","cracker","potato")) return "Grain/Starch";
  if(has("apple","banana","berry","berries","grape","orange","mango","lemon","lime","peach","pear","melon","pineapple","fruit")) return "Fruit";
  if(has("onion","pepper","carrot","zucchini","broccoli","spinach","lettuce","tomato","cucumber","garlic","ginger","celery","mushroom","cabbage","kale","cauliflower","corn","peas","sprout","veggie","vegetable")) return "Vegetable";
  return "";
}
function guessLocation(cat,name){
  const n=norm(name);
  if(/frozen|ice cream|popsicle/.test(n)) return "Freezer";
  switch(cat){
    case "Frozen": return "Freezer";
    case "Dairy": case "Beverage": return "Fridge";
    case "Protein": return /ground|frozen|nugget/.test(n)?"Freezer":"Fridge";
    case "Vegetable": return /onion|potato|garlic|shallot|squash|ginger/.test(n)?"Pantry":"Fridge";
    case "Fruit": return /banana|apple/.test(n)?"Pantry":"Fridge";
    case "Sauce/Condiment": return "Fridge";
    case "Baking": case "Grain/Starch": case "Oils & Fats": case "Canned & Jarred":
    case "Herbs & Spices": case "Nuts & Seeds": return "Pantry";
    default: return "";
  }
}
function onIngName(v){
  const cat=document.getElementById("i_cat"), loc=document.getElementById("i_loc");
  const g=guessCategory(v);
  if(cat && !cat.dataset.userset && g){ cat.value=g; if(cat.__setLabel) cat.__setLabel(); }
  if(loc && !loc.dataset.userset){ const lg=guessLocation((cat?cat.value:g)||g, v); if(lg){ loc.value=lg; if(loc.__setLabel) loc.__setLabel(); } }
  updateConvHint();
}
function updateConvHint(){
  const el=document.getElementById("c_hint"); if(!el) return;
  const name=((document.getElementById("i_name")||{}).value||"").trim();
  const d=autoDensity(name);
  if(d) el.innerHTML="Auto: ~"+Math.round(d*236.588)+" g/cup";
  else el.innerHTML="";
}
function amtHint(){ const el=document.getElementById("i_amthint"); if(!el) return;
  const u=(document.getElementById("i_unit")||{}).value||"";
  document.querySelectorAll("#packList .unitghost").forEach(function(g){ g.textContent=u; });
  let sum=0, lines=0, multi=false;
  document.querySelectorAll("#packList .packrow").forEach(function(row){ const sz=num((row.querySelector(".pk-size")||{}).value), c=num((row.querySelector(".pk-count")||{}).value)||1; if(sz>0){ sum+=sz*c; lines++; if(c>1) multi=true; } });
  el.textContent=(sum>0 && (lines>1||multi))?("= "+fmtQty(sum)+" "+(u||"")+" total").trim():"";
}
/* Parse a recipe amount like "1.5 rice-cups" or "2 lb" into {n, unit}. */
const UNI_FRAC={"\u00bd":"1/2","\u00bc":"1/4","\u00be":"3/4","\u2153":"1/3","\u2154":"2/3","\u215b":"1/8","\u2155":"1/5"};
function plainFractions(s){ return String(s).replace(/[\u00bd\u00bc\u00be\u2153\u2154\u215b\u2155]/g,c=>" "+UNI_FRAC[c]+" ").replace(/\s+/g," ").trim(); }
function parseAmt(s){ if(!s) return null; const m=plainFractions(s).match(/^(\d+\s+\d+\/\d+|\d+\/\d+|\d+(?:[.,]\d+)?)\s*(.*)$/); if(!m) return null;
  let n; const t=m[1];
  if(/\s/.test(t)){ const[w,fr]=t.split(/\s+/); const[a,b]=fr.split("/"); n=parseFloat(w)+parseFloat(a)/parseFloat(b); }
  else if(t.includes("/")){ const p=t.split("/"); n=parseFloat(p[0])/parseFloat(p[1]); } else n=parseFloat(t.replace(",","."));
  if(!isFinite(n)) n=NaN;
  return {n:isNaN(n)?null:n, unit:(m[2]||"").trim().toLowerCase()}; }
function normUnit(u){ u=(u||"").toLowerCase().trim(); if(/^fl\.?\s*oz|fluid ounce/.test(u)) return "floz"; u=u.replace(/s$/,""); const map={tablespoon:"tbsp",teaspoon:"tsp",pound:"lb",lbs:"lb",ounce:"oz",gram:"g",gramme:"g",milliliter:"ml",millilitre:"ml"}; return map[u]||u; }
/* How much to subtract from inventory when this recipe is cooked. */
function deductGuess(recipeAmt, inv){
  const p=parseAmt(recipeAmt);
  if(!p||p.n==null) return 1;                          // no amount given -> assume 1 of the item's unit
  const ru=(p.unit&&p.unit.trim())?p.unit:inv.unit;    // no recipe unit -> use inventory's unit
  let v=convertFor(p.n, ru, inv.unit, inv);
  if(v==null){                                         // volume<->weight but no density known: rough estimate (user can adjust)
    const A=toBase(p.n, ru), B=toBase(1, inv.unit||"");
    if(A.dim==="v"&&B.dim==="w") v=(A.v*0.5)/B.v;
    else if(A.dim==="w"&&B.dim==="v") v=(A.v/0.5)/B.v;
  }
  return v==null?0:Math.round(v*1000)/1000;
}
function esc(s){ return (s==null?"":s).toString().replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c])); }
function fmtQty(q){ const n=num(q); return Number.isInteger(n)?n:parseFloat(n.toFixed(2)); }
function fmtDate(iso){ if(!iso) return ""; const d=new Date(iso+"T00:00:00"); if(isNaN(d)) return iso; return d.toLocaleDateString(undefined,{month:"short",day:"numeric",year:"numeric"}); }
/* Scale a free-text amount ("1.5 rice-cups", "2 tbsp", "1 1/2 cup") by a factor. */
function scaleAmount(s,f){
  if(!s || f===1) return s;
  s=plainFractions(s);
  const m=String(s).match(/^\s*(\d+\s+\d+\/\d+|\d+\/\d+|\d+(?:\.\d+)?)/);
  if(!m) return s;
  const t=m[1].trim(); let n;
  if(/\s/.test(t)){ const[w,fr]=t.split(/\s+/); const[a,b]=fr.split("/"); n=parseFloat(w)+parseFloat(a)/parseFloat(b); }
  else if(t.includes("/")){ const[a,b]=t.split("/"); n=parseFloat(a)/parseFloat(b); }
  else n=parseFloat(t);
  if(isNaN(n)||!isFinite(n)) return s;
  const v=Math.round(n*f*100)/100;
  return String(v)+s.slice(m[0].length);
}
function invByName(name){ const k=norm(name); return DB.inventory.find(i=>norm(i.name)===k); }
/* Display an ingredient amount, scaled; if it's a bare number, borrow the unit from inventory. */
function showAmount(a,factor){
  if(!a.amount || !a.amount.trim()) return "";
  let s=scaleAmount(a.amount,factor);
  const p=parseAmt(a.amount);
  if(p && p.n!=null && !(p.unit && p.unit.trim())){ const inv=invByName(a.name); if(inv && inv.unit) s=s+" "+inv.unit; }
  return s;
}
/* convert a qty+unit to a comparable base; weights->grams, volumes->ml, else keyed by the unit itself */
function toBase(q,unit){
  const u=normUnit(unit);
  const W={g:1,kg:1000,oz:28.3495,lb:453.592};
  const V={ml:1,l:1000,tsp:4.92892,tbsp:14.7868,cup:236.588,floz:29.5735};
  if(W[u]!=null) return {dim:"w",v:q*W[u]};
  if(V[u]!=null) return {dim:"v",v:q*V[u]};
  return {dim:"u:"+u,v:q};   // discrete/unknown unit: only comparable to the same unit
}
/* An item can carry a volume<->weight equivalence (e.g. rice: 1 cup = 205 g).
   Returns grams-per-ml for that item, or null. */
function itemDensity(inv){
  const c=inv&&inv.conv;
  if(c){
    const A=toBase(num(c.an),c.au), B=toBase(num(c.bn),c.bu);
    let vol,wt;
    if(A.dim==="v"&&B.dim==="w"){vol=A.v;wt=B.v;}
    else if(A.dim==="w"&&B.dim==="v"){wt=A.v;vol=B.v;}
    if(vol>0&&wt>0) return wt/vol;          // manual override
  }
  return autoDensity(inv&&inv.name);        // else known-ingredient density by name
}
/* Convert quantity q from fromU into toU for a given inventory item.
   Same dimension -> direct; volume<->weight -> uses the item's density if set; else null. */
function convertFor(q, fromU, toU, inv){
  const A=toBase(q,fromU), B=toBase(1,toU);
  if(A.dim===B.dim) return A.v/B.v;
  const d=itemDensity(inv); if(d==null) return null;
  if(A.dim==="v"&&B.dim==="w") return (A.v*d)/B.v;
  if(A.dim==="w"&&B.dim==="v") return (A.v/d)/B.v;
  return null;
}
/* Approx macros per 100g [kcal, protein, carb, fat] for common ingredients (longest name match). */
const NUTR=[
 ["chicken breast",165,31,0,3.6,0,0,1,74],["chicken thigh",209,26,0,11,0,0,3,86],["ground chicken",170,20,0,10,0,0,2.8,70],["chicken",190,27,0,8,0,0,2.3,75],
 ["ground beef",250,26,0,15,0,0,6,75],["beef",250,26,0,17,0,0,7,72],["ground pork",263,17,0,21,0,0,8,60],["pork",242,27,0,14,0,0,5,62],
 ["ground turkey",200,27,0,10,0,0,2.7,70],["turkey",189,29,0,7,0,0,2,70],["bacon",541,37,1.4,42,0,0,14,1717],["sausage",300,18,2,25,0,1,9,800],
 ["salmon",208,20,0,13,0,0,3,59],["tuna",132,28,0,1,0,0,0.3,45],["shrimp",99,24,0.2,0.3,0,0,0.1,111],["fish",140,20,0,6,0,0,1.5,60],
 ["tofu",76,8,1.9,4.8,0.9,0.6,0.7,7],["paneer",265,18,1.2,21,0,1.2,13,18],["egg",155,13,1.1,11,0,1.1,3.3,124],["eggplant",25,1,6,0.2,3,3.5,0,2],
 ["chicken broth",6,0.6,0.4,0.2,0,0.2,0.1,350],["chicken stock",15,2,1.2,0.5,0,0.5,0.1,300],["beef broth",7,1.1,0.1,0.2,0,0,0.1,350],["beef stock",13,2,1,0.4,0,0.5,0.1,300],["vegetable broth",5,0.2,1,0.1,0,0.5,0,300],["vegetable stock",5,0.2,1,0.1,0,0.5,0,300],["bone broth",15,3,0.2,0.2,0,0,0.1,150],["broth",6,0.6,0.5,0.2,0,0.2,0.1,350],["stock",12,1.5,1,0.4,0,0.5,0.1,300],
 ["red lentils",352,24,63,1,11,2,0.1,6],["lentils",352,24,63,1,11,2,0.1,6],["dal",352,24,63,1,11,2,0.1,6],["chickpeas",378,20,63,6,12,11,0.6,24],["chana",378,20,63,6,12,11,0.6,24],["black beans",341,21,63,1.4,15,2,0.1,5],["beans",333,21,60,1.2,15,2,0.1,5],
 ["basmati rice",356,7,79,0.9,1.3,0.1,0.2,5],["jasmine rice",356,7,80,0.6,1.3,0.1,0.2,5],["brown rice",362,7,76,2.7,3.5,0.7,0.5,5],["rice",358,7,79,0.9,1.3,0.1,0.2,5],
 ["pasta",371,13,75,1.5,3,2.7,0.3,6],["noodles",360,12,72,2,3,1,0.4,6],["bread",265,9,49,3.2,2.7,5,0.7,491],["all-purpose flour",364,10,76,1,2.7,0.3,0.2,2],["chickpea flour",387,22,58,7,11,3,0.7,64],["besan",387,22,58,7,11,3,0.7,64],["flour",364,10,76,1,2.7,0.3,0.2,2],
 ["rolled oats",389,17,66,7,10,1,1.2,2],["oats",389,17,66,7,10,1,1.2,2],["quinoa",368,14,64,6,7,0,0.7,5],["couscous",376,13,77,0.6,5,0,0.1,10],["cornmeal",370,7,79,1.7,7,0.6,0.2,35],["corn starch",381,0.3,91,0.1,1,0,0,9],["cornstarch",381,0.3,91,0.1,1,0,0,9],["breadcrumbs",395,13,72,5,4,6,1,700],["panko",370,12,73,3,3,3,0.5,600],["tortilla",310,8,52,8,3,1,2,600],
 ["butter",717,0.9,0.1,81,0,0.1,51,11],["ghee",900,0,0,100,0,0,62,0],["olive oil",884,0,0,100,0,0,14,2],["avocado oil",884,0,0,100,0,0,12,0],["coconut oil",862,0,0,100,0,0,87,0],["vegetable oil",884,0,0,100,0,0,15,0],["oil",884,0,0,100,0,0,14,0],
 ["heavy cream",340,2,3,36,0,3,23,38],["sour cream",198,2.4,4.6,19,0,3,12,40],["cream",340,2,3,36,0,3,23,38],["coconut milk",230,2.3,6,24,2,3,21,15],["whole milk",61,3.2,4.8,3.3,0,5,1.9,43],["milk",60,3.2,5,3.3,0,5,1.9,44],["yogurt",61,3.5,4.7,3.3,0,4.7,2,46],["cheese",402,25,1.3,33,0,0.5,21,621],
 ["onion",40,1.1,9,0.1,1.7,4.2,0,4],["garlic",149,6,33,0.5,2.1,1,0.1,17],["ginger",80,1.8,18,0.8,2,1.7,0.2,13],["tomato paste",82,4.3,19,0.5,2.9,12,0.1,59],["crushed tomatoes",32,1.6,7,0.3,1.9,4,0,130],["tomato",18,0.9,3.9,0.2,1.2,2.6,0,5],["carrot",41,0.9,10,0.2,2.8,4.7,0,69],["bell pepper",26,1,6,0.3,2.1,4.2,0.1,4],["peppers & onions",35,1,7,0.2,2,4,0,5],["pepper",26,1,6,0.3,2.1,4.2,0,4],["zucchini",17,1.2,3.1,0.3,1,2.5,0.1,8],["spinach",23,2.9,3.6,0.4,2.2,0.4,0.1,79],["mushroom",22,3.1,3.3,0.3,1,2,0,5],["broccoli",34,2.8,7,0.4,2.6,1.7,0,33],["cilantro",23,2,4,0.5,2.8,0.9,0,46],["parsley",36,3,6,0.8,3.3,0.9,0.1,56],["potato",77,2,17,0.1,2.2,0.8,0,6],
 ["sugar",387,0,100,0,0,100,0,1],["brown sugar",380,0,98,0,0,97,0,28],["powdered sugar",389,0,100,0,0,100,0,2],["honey",304,0.3,82,0,0.2,82,0,4],["maple syrup",260,0,67,0,0,60,0,12],
 ["buttermilk",40,3.3,4.8,0.9,0,4.8,0.5,105],["rice vinegar",18,0,0.9,0,0,0.4,0,5],["soy sauce",53,8,5,0.6,0.8,0.4,0,5493],["oyster sauce",51,2,11,0.3,0.3,9,0,2733],["fish sauce",35,5,4,0,0,4,0,7851],["sriracha",93,2,19,1,1,15,0,2124],["ketchup",101,1,27,0.1,0.3,22,0,907],["mayonnaise",680,1,0.6,75,0,0.6,11,635],["mayo",680,1,0.6,75,0,0.6,11,635],["vinegar",18,0,0.9,0,0,0.4,0,5],["lemon juice",22,0.4,6.9,0.2,0.3,2.5,0,1],["lime juice",25,0.4,8.4,0.1,0.4,1.7,0,1],
 ["japanese curry",470,6,45,29,3,12,14,2000],["curry paste",150,3,10,11,3,6,9,1500],["curry powder",325,14,56,14,33,3,2,52],["coconut",354,3.3,15,33,9,6,30,20],
 ["peanut butter",588,25,20,50,6,9,10,152],["almond flour",571,21,20,50,11,4,3.8,1],["cashews",553,18,30,44,3.3,6,8,12],["cashew",553,18,30,44,3.3,6,8,12],["flaxseed",534,18,29,42,27,1.5,3.7,30],
 ["baking soda",0,0,0,0,0,0,0,27360],["baking powder",53,0,28,0,0.2,0,0,10600],["salt",0,0,0,0,0,0,0,38758],["water",0,0,0,0,0,0,0,0],["msg",0,0,0,0,0,0,0,12000],["vanilla",288,0.1,13,0.1,0,13,0,9],
 ["cocoa",228,20,58,14,37,1.8,8,21],
 ["garam masala",350,13,50,13,25,3,2,60],["kasuri methi",323,23,58,6,25,0,1,67],["methi",323,23,58,6,25,0,1,67],["fenugreek",323,23,58,6,25,0,1,67],
 ["kashmiri chili",300,12,55,15,35,10,2,35],["red chili",300,12,55,15,35,10,2,35],["chilli",300,12,55,15,35,10,2,35],["chili powder",282,13,50,14,35,7,2,900],["cayenne",318,12,57,17,27,10,3,30],
 ["ground cumin",375,18,44,22,11,2,1.5,168],["cumin",375,18,44,22,11,2,1.5,168],["ground coriander",298,12,55,18,42,0,1,35],["coriander",298,12,55,18,42,0,1,35],
 ["turmeric",312,10,67,3,22,3,1,27],["paprika",282,14,54,13,35,10,2,68],["cinnamon",247,4,81,1.2,53,2,0.3,10],["cardamom",311,11,68,7,28,0,1,18],
 ["cloves",274,6,66,13,34,2,4,277],["clove",274,6,66,13,34,2,4,277],["mustard seed",508,26,28,36,12,7,2,13],["mustard",508,26,28,36,12,7,2,13],["fennel",345,16,52,15,40,0,1,88],
 ["black pepper",251,10,64,3,25,0,1,20],["nutmeg",525,6,49,36,21,28,25,16],["bay leaf",313,8,75,8,26,0,2,23],["asafoetida",297,4,68,1,4,0,0,50],["hing",297,4,68,1,4,0,0,50],["curry leaves",108,6,19,1,6,0,0,50],["ground ginger",335,9,72,4,14,3,2,27]
];
function nutrFor(name){ const n=norm(name);
  let best=null,len=-1; for(const row of NUTR){ if(n.includes(row[0])&&row[0].length>len){best=row;len=row[0].length;} }
  if(best) return {kcal:best[1],p:best[2],c:best[3],f:best[4],fiber:best[5],sugar:best[6],satfat:best[7],sodium:best[8]};
  return null; }
/* per-item grams for common countable ingredients */
const PERCOUNT=[["chicken breast",170],["chicken thigh",90],["egg",50],["onion",110],["garlic clove",5],["clove",5],["garlic",5],["tomato",120],["potato",170],["carrot",60],["lemon",100],["lime",67],["banana",118],["apple",180],["bell pepper",120],["pepper",120],["jalapeno",15],["chili",15],["green onion",15],["scallion",15],["mushroom",18],["zucchini",200],["cucumber",300],["avocado",150],["slice",30],["shallot",40],["celery stalk",40],["celery",40],["sweet potato",130],["red onion",110],["orange",130],["cherry tomato",17],["egg white",33],["egg yolk",17],["bacon",15],["sausage",40],["tortilla",30],["corn",100],["leek",90],["eggplant",250],["radish",5],["drumstick",90],["chicken wing",30],["strawberry",12],["date",8],["olive",4],["serrano",6],["thai chili",5],["kiwi",75],["pear",180],["peach",150],["plum",65],["fig",50]];
function perCount(name){ const n=norm(name); let best=null,len=-1; for(const row of PERCOUNT){ if(n.includes(row[0])&&row[0].length>len){best=row[1];len=row[0].length;} } return best; }
function gramsOf(name,amount){
  const p=parseAmt(amount); if(!p||p.n==null) return null;
  const A=toBase(p.n, p.unit||"");
  if(A.dim==="w") return A.v;
  if(A.dim==="v"){ const inv=invByName(name); let d=inv?itemDensity(inv):null; if(d==null) d=autoDensity(name); if(d==null) d=1; return A.v*d; }
  const pc=perCount(name); if(pc!=null) return p.n*pc;
  const u=A.dim.slice(2); const CONT={can:400,jar:340,package:400,bag:400,box:400,bunch:80}; if(CONT[u]!=null) return p.n*CONT[u];
  return null;
}
function recipeNutrition(r){
  const serv=Math.max(1, num(r.servings)||1);
  const lm=r.lastMade||null;
  let kcal=0,pr=0,cb=0,ft=0,fb=0,sg=0,sf=0,so=0,counted=0,total=0; const skipped=[];
  allReqs(r).forEach(q=>{
    if(q.noNut) return;                                    // excluded from nutrition (e.g. salt in drained boiling water)
    const rec = lm ? lm[reqLabel(q)] : null;
    if(q.optional){ if(!(rec && rec.used)) return; }        // optional counts only if last-made used it
    total++;
    const ai = (rec && rec.alt!=null && q.alts[rec.alt]) ? rec.alt : 0;   // the option you last made (else primary)
    const alt=q.alts[ai]||q.alts[0]; if(!alt) return; let any=false;
    alt.parts.forEach(part=>{ if(ALWAYS_OK.has(norm(part.name))){ any=true; return; } const g=gramsOf(part.name,part.amount); const m=nutrFor(part.name); if(g!=null&&m){ const k=g/100; kcal+=k*m.kcal; pr+=k*m.p; cb+=k*m.c; ft+=k*m.f; fb+=k*m.fiber; sg+=k*m.sugar; sf+=k*m.satfat; so+=k*m.sodium; any=true; } });
    if(any) counted++; else skipped.push(alt.parts.map(p=>p.name).filter(Boolean).join(" + "));
  });
  if(total===0) return null;
  return { kcal:kcal/serv, p:pr/serv, c:cb/serv, f:ft/serv, fiber:fb/serv, sugar:sg/serv, satfat:sf/serv, sodium:so/serv, counted, total, skipped, basedOnMade:!!lm };
}
/* Does inventory hold ENOUGH of this alt for the recipe? */
const ALWAYS_OK=new Set(["water","tap water","cold water","warm water","hot water","ice","ice water"]);
function partOK(p){
  if(!p.name||!p.name.trim()) return true;
  if(ALWAYS_OK.has(norm(p.name))) return true;
  const inv=invByName(p.name); if(!inv) return false;
  if(isExpired(inv)) return false;                          // expired ingredients don't count toward "can make"
  const have=num(inv.qty); if(have<=0) return false;
  const pa=parseAmt(p.amount);
  if(!pa || pa.n==null) return true;
  const ru=(pa.unit&&pa.unit.trim())?pa.unit:inv.unit;
  const need=convertFor(pa.n, ru, inv.unit, inv);
  if(need==null) return true;
  return have >= need - 1e-9;
}
/* If a part is present but short, returns what's on hand; else null */
function altShort(p){ const inv=invByName(p.name); if(!inv||num(inv.qty)<=0||isExpired(inv)) return null; return partOK(p)?null:{have:num(inv.qty),unit:inv.unit}; }
/* sections -> items (requirements) -> alts (OR) -> parts (AND).
   A requirement is satisfied if ANY alt is satisfied; an alt needs ALL its parts in stock. */
function altSat(alt){ const ps=(alt.parts||[]).filter(p=>p.name&&p.name.trim()); return ps.length>0 && ps.every(partOK); }
function allReqs(r){ const out=[]; (r.sections||[]).forEach(sec=>(sec.items||[]).forEach(it=>{ const alts=(it.alts||[]).map(a=>({parts:(a.parts||[]).filter(p=>p.name&&p.name.trim())})).filter(a=>a.parts.length); if(alts.length) out.push({alts,section:sec.title||"",optional:!!it.optional,noNut:!!it.noNut}); })); return out; }
function allAltNames(r){ const s=new Set(); allReqs(r).forEach(q=>q.alts.forEach(a=>a.parts.forEach(p=>s.add(p.name)))); return [...s]; }
function reqLabel(q){ return q.alts.map(a=>a.parts.map(p=>p.name).join(" + ")).join(" or "); }
function missingAmounts(r){ let n=0; allReqs(r).forEach(q=>q.alts.forEach(a=>a.parts.forEach(p=>{ if(p.name&&p.name.trim() && !(p.amount&&p.amount.trim())) n++; }))); return n; }
function reqHave(q){ return q.alts.some(altSat); }
function recipeStatus(rec){
  const all=allReqs(rec); const reqs=all.filter(q=>!q.optional);
  const groups={}; reqs.forEach(q=>{ const k=reqLabel(q); (groups[k]=groups[k]||[]).push(q); });
  const keys=Object.keys(groups);
  // Sum how much of each inventory item the whole recipe needs (across every use), then flag any that exceed stock.
  const demand={};
  reqs.forEach(q=>{ const alt=q.alts.find(a=>altSat(a)); if(!alt) return;           // uses the first in-stock option
    alt.parts.forEach(p=>{ if(ALWAYS_OK.has(norm(p.name))) return; const inv=invByName(p.name); if(!inv) return;
      const pa=parseAmt(p.amount); if(!pa||pa.n==null) return;                        // no amount -> can't total; skip
      const ru=(pa.unit&&pa.unit.trim())?pa.unit:inv.unit;
      const need=convertFor(pa.n, ru, inv.unit, inv); if(need==null) return;          // units not comparable -> skip
      demand[inv.id]=(demand[inv.id]||0)+need; }); });
  const over=new Set();
  for(const id in demand){ const inv=DB.inventory.find(x=>x.id===id); if(inv && demand[id] > num(inv.qty)+1e-9) over.add(id); }
  // An ingredient is missing if a use has no in-stock option, OR its total across the recipe exceeds what you have.
  const missing=keys.filter(k=>groups[k].some(q=>{ const alt=q.alts.find(a=>altSat(a)); if(!alt) return true;
    return alt.parts.some(p=>{ const inv=invByName(p.name); return inv && over.has(inv.id); }); }));
  return { need:keys.length, have:keys.length-missing.length, missing, makeable: all.length>0 && missing.length===0 };
}
/* Distinct ingredients a recipe uses (primary option of each entry, deduped, incl. optional). */
function recipeIngredientCount(r){ const set=new Set(); allReqs(r).forEach(q=>{ const a=q.alts[0]; if(a) a.parts.forEach(p=>{ if(p.name&&p.name.trim()) set.add(norm(p.name)); }); }); return set.size; }

/* ============================ STATE / ROUTER ============================ */
let TAB="prepped";
let search={inventory:"",recipes:"",prepped:"",restock:""};
let FILT={ inv:{cat:"All",loc:"All",sort:"name",dir:1}, prep:{cat:"All",loc:"All",sort:"amount",dir:1}, rec:{cat:"All",make:"All",sort:"make",dir:1}, restock:{loc:"All",status:"All",sort:"status",dir:1} };
function cmpN(x,y){ x=norm(x); y=norm(y); return x<y?-1:x>y?1:0; }
function cmpS(x,y){ return (x||"~~").localeCompare(y||"~~"); }
function ctl(id,opts,cur){ return `<select class="filter chevsel" id="${id}">${opts.map(o=>`<option value="${esc(o[0])}" ${(o[0]+"")===(cur+"")?"selected":""}>${esc(o[1])}</option>`).join("")}</select>`; }
function bindFilter(id,key,tab){ const el=$("#"+id); if(el) el.onchange=e=>{ FILT[tab][key]=e.target.value; render(); }; }
function bindSort(id,tab){ const el=$("#"+id); if(el) el.onchange=e=>{ FILT[tab].sort=e.target.value; FILT[tab].dir=1; render(); }; }
function flipDir(tab){ FILT[tab].dir*=-1; render(); }
function dirBtn(tab){ const d=FILT[tab].dir<0; return `<button class="dirbtn" title="${d?'Descending':'Ascending'} \u2014 tap to flip" aria-label="${d?'Descending':'Ascending'} order" onclick="flipDir('${tab}')">${d?'\u2193':'\u2191'}</button>`; }

function initChrome(){
  $("#nav").innerHTML=NAV.map(([t,l,c])=>`<button data-tab="${t}" class="${t===TAB?'active':''}" style="--tab:${c}"><span class="navico">${ICONS[t]}</span><span>${l}</span></button>`).join("");
  $("#nav").querySelectorAll("button").forEach(b=>b.onclick=()=>{ TAB=b.dataset.tab; render(); window.scrollTo(0,0); });
  $("#fab").innerHTML=ICONS.plus;
  $("#brandIcon").innerHTML=ICONS.prepped;
  $("#menuBtn").innerHTML=ICONS.menu;
}
function render(){
  $("#nav").querySelectorAll("button").forEach(b=>b.classList.toggle("active",b.dataset.tab===TAB));
  $("#fab").style.display = (TAB==="prepped"||TAB==="inventory"||TAB==="recipes") ? "grid":"none";
  $("#fab").setAttribute("aria-label",{prepped:"Add prepped meal",inventory:"Add inventory item",recipes:"Add recipe"}[TAB]||"Add");
  ({prepped:renderPrepped, inventory:renderInventory, recipes:renderRecipes, restock:renderRestock}[TAB])($("#view"));
  enhanceSelects($("#view"));
}
function empty(iconName,title,sub){ return `<div class="empty"><div class="big">${ICONS[iconName]}</div><div style="font-weight:700;color:var(--ink)">${title}</div><div>${sub}</div></div>`; }
function clearSearch(kind){ search[kind]=""; render(); }

/* ---------- PREPPED ---------- */
function renderPrepped(v){
  let items=DB.prepped.slice();
  const F=FILT.prep, q=norm(search.prepped);
  if(q) items=items.filter(p=>norm(p.name).includes(q));
  if(F.cat!=="All") items=items.filter(p=>(p.category||"")===F.cat);
  if(F.loc!=="All") items=items.filter(p=>p.location===F.loc);
  const SORTP={
    fresh:(a,b)=>((daysUntil(a.bestBy)??1e9)-(daysUntil(b.bestBy)??1e9)) || cmpN(a.name,b.name),
    amount:(a,b)=>(num(a.servings)-num(b.servings)) || cmpN(a.name,b.name),
    name:(a,b)=>cmpN(a.name,b.name),
    category:(a,b)=>cmpS(a.category,b.category)||cmpN(a.name,b.name),
    location:(a,b)=>cmpS(a.location,b.location)||cmpN(a.name,b.name)
  };
  items.sort((a,b)=>F.dir*(SORTP[F.sort]||SORTP.fresh)(a,b));
  let h=`<div class="viewhead"><h2>Prepped Food</h2><span class="count">${items.length} in stock</span></div>`;
  h+=`<div class="tools"><div class="search">${ICONS.search}<input id="prepSearch" placeholder="Search meals&hellip;" aria-label="Search meals" value="${esc(search.prepped)}">${search.prepped?`<button class="clearx" title="Clear search" aria-label="Clear search" onclick="clearSearch('prepped')">${ICONS.x}</button>`:""}</div>`
    +ctl("prepCat",[["All","All categories"],...REC_CATS.map(c=>[c,c])],F.cat)
    +ctl("prepLoc",[["All","All locations"],...LOCATIONS.map(l=>[l,l])],F.loc)
    +ctl("prepSort",[["fresh","Sort: Freshness"],["amount","Sort: Amount"],["name","Sort: Name"],["category","Sort: Category"],["location","Sort: Location"]],F.sort)+dirBtn("prep")+`</div>`;

  if(!items.length) h+=empty("prepped","No prepped meals yet","Tap + to add a batch you've cooked.");
  items.forEach(p=>{
    const st=levelStatus(p), fr=freshness(p.bestBy), dd=daysUntil(p.bestBy);
    h+=`<div class="card">
      <div class="row1"><div class="nm">${esc(p.name)}</div>
        <div class="stepper"><button onclick="bumpPrep('${p.id}',-1)" aria-label="One fewer serving">&minus;</button><div class="val">${fmtQty(p.servings)}</div><button onclick="bumpPrep('${p.id}',1)" aria-label="One more serving">+</button></div></div>
      <div class="sub">${p.location?`<span>${esc(p.location)}</span>`:""}${p.category?`<span>${esc(p.category)}</span>`:""}${p.dateMade?`<span>made ${fmtDate(p.dateMade)}</span>`:""}${dd!==null?`<span>best by ${fmtDate(p.bestBy)}${dd>0?` (${dd}d)`:dd===0?" (today)":""}</span>`:""}</div>
      <div class="chips"><span class="chip ${st.c}">${st.t==='OUT'?'OUT':st.t==='LOW'?'LOW &middot; '+fmtQty(p.servings)+' left':fmtQty(p.servings)+' servings'}</span>${fr?`<span class="chip ${fr.c}">${fr.t}</span>`:""}</div>
      ${p.notes?`<div class="notes">${esc(p.notes)}</div>`:""}
      <div class="cardactions"><button class="linkbtn" onclick="editPrep('${p.id}')">Edit</button><button class="linkbtn" onclick="del('prepped','${p.id}')">Delete</button></div>
    </div>`;
  });
  v.innerHTML=h;
  const ps=$("#prepSearch"); if(ps) ps.oninput=e=>{search.prepped=e.target.value; const pos=e.target.selectionStart; renderPrepped(v); const s2=$("#prepSearch"); s2.focus(); s2.setSelectionRange(pos,pos);};
  bindFilter("prepCat","cat","prep"); bindFilter("prepLoc","loc","prep"); bindSort("prepSort","prep");
}
function bumpPrep(id,d){
  const p=DB.prepped.find(x=>x.id===id); if(!p) return;
  p.servings=Math.max(0,num(p.servings)+d);
  save(); render();
  if(p.servings===0 && d<0){
    confirmDialog("\u201c"+(p.name||"This meal")+"\u201d is all gone \u2014 remove it from Prepped?","Remove",function(){ DB.prepped=DB.prepped.filter(x=>x.id!==id); save(); render(); toast("Removed"); });
  }
}

/* ---------- INVENTORY ---------- */
function renderInventory(v){
  let items=DB.inventory.slice();
  const q=norm(search.inventory);
  if(q) items=items.filter(i=>norm(i.name).includes(q));
  const F=FILT.inv;
  if(F.cat!=="All") items=items.filter(i=>(i.category||"")===F.cat);
  if(F.loc!=="All") items=items.filter(i=>i.location===F.loc);
  const SORTI={
    name:(a,b)=>cmpN(a.name,b.name),
    cat:(a,b)=>cmpS(a.category,b.category)||cmpN(a.name,b.name),
    loc:(a,b)=>cmpS(a.location,b.location)||cmpN(a.name,b.name),
    exp:(a,b)=>((daysUntil(a.bestBy)??1e9)-(daysUntil(b.bestBy)??1e9))||cmpN(a.name,b.name),
    qty:(a,b)=>(num(a.qty)-num(b.qty))||cmpN(a.name,b.name)
  };
  items.sort((a,b)=>F.dir*(SORTI[F.sort]||SORTI.name)(a,b));
  let h=`<div class="viewhead"><h2>Inventory</h2><span class="count">${items.length} items</span></div>`;
  h+=`<div class="tools"><div class="search">${ICONS.search}<input id="invSearch" placeholder="Search ingredients&hellip;" aria-label="Search ingredients" value="${esc(search.inventory)}">${search.inventory?`<button class="clearx" title="Clear search" aria-label="Clear search" onclick="clearSearch('inventory')">${ICONS.x}</button>`:""}</div>`
    +ctl("invCat",[["All","All categories"],...INV_CATS.map(c=>[c,c])],F.cat)
    +ctl("invLoc",[["All","All locations"],...LOCATIONS.map(l=>[l,l])],F.loc)
    +ctl("invSort",[["name","Sort: Name"],["cat","Sort: Category"],["loc","Sort: Location"],["exp","Sort: Expiry"],["qty","Sort: Amount"]],F.sort)+dirBtn("inv")+`</div>`;

  if(!items.length) h+=empty("inventory","Nothing here","Adjust filters, or tap + to add an item.");
  items.forEach(i=>{
    const st=levelStatus(i), fr=freshness(i.bestBy);
    h+=`<div class="card" style="background:${tint(i.category)}">
      <div class="row1"><div class="nm">${esc(i.name)}</div>
        <div class="qwrap"><div class="qval">${fmtQty(i.qty)}</div><span>${esc(i.unit||"")}</span></div></div>
      <div class="sub">${i.category?`<span>${esc(i.category)}</span>`:""}${i.location?`<span>${esc(i.location)}</span>`:""}${packSub(i)}${i.dateIn?`<span>bought ${fmtDate(i.dateIn)}</span>`:""}${i.bestBy?`<span>best by ${fmtDate(i.bestBy)}</span>`:""}</div>
      <div class="chips"><span class="chip ${st.c}">${st.t}</span>${fr?`<span class="chip ${fr.c}">${fr.t}</span>`:""}</div>
      ${i.notes?`<div class="notes">${esc(i.notes)}</div>`:""}
      <div class="cardactions"><button class="linkbtn" onclick="usedUp('${i.id}')">Used it all</button><button class="linkbtn" onclick="editInv('${i.id}')">Edit</button><button class="linkbtn" onclick="del('inventory','${i.id}')">Delete</button></div>
    </div>`;
  });
  v.innerHTML=h;
  $("#invSearch").oninput=e=>{search.inventory=e.target.value; const p=e.target.selectionStart; renderInventory(v); const s=$("#invSearch"); s.focus(); s.setSelectionRange(p,p);};
  bindFilter("invCat","cat","inv"); bindFilter("invLoc","loc","inv"); bindSort("invSort","inv");
}
function usedUp(id){ const i=DB.inventory.find(x=>x.id===id); if(!i)return; i.qty=0; save(); render(); toast("Marked out \u2014 it's on your Restock list"); }
function itemPacks(i){ if(Array.isArray(i.packs)&&i.packs.length) return i.packs.map(p=>({size:num(p.size),count:num(p.count)||1})).filter(p=>p.size>0); const e=num(i.each); if(e>0) return [{size:e,count:num(i.qty)/e}]; return []; }
function packSub(i){ const ps=itemPacks(i); if(!ps.length) return ""; const u=i.unit||"", qty=num(i.qty), sum=ps.reduce((a,p)=>a+p.size*p.count,0), tol=Math.max(0.02,Math.abs(qty)*0.02);
  if(Math.abs(sum-qty)<=tol){ const terms=ps.map(p=>{ const r=Math.round(p.count); return (Math.abs(p.count-r)<0.02&&r>1)?(r+" \u00d7 "+fmtQty(p.size)+" "+u):(fmtQty(p.size)+" "+u); }); return "<span>"+esc(terms.join(" + ").trim())+"</span>"; }
  const sizes=[...new Set(ps.map(p=>fmtQty(p.size)))]; return sizes.length===1?("<span>"+esc((sizes[0]+" "+u+" each").trim())+"</span>"):""; }
function _cntDisp(c){ if(!(c>1)) return ""; const r=Math.round(c); return Math.abs(c-r)<0.02?String(r):String(fmtQty(c)); }
function packRowHTML(size,count,first,unitOpts,unit){
  const unitCell=first?`<select class="chevsel amtu" id="i_unit" onchange="amtHint()">${unitOpts}</select>`:`<span class="unitghost">${esc(unit||"")}</span>`;
  const rm=first?`<span class="pk-rm-sp"></span>`:`<button type="button" class="pk-rm" title="Remove size" onclick="rmPackLine(this)">\u00d7</button>`;
  return `<div class="packrow"><input class="pk-size" type="number" step="any" value="${esc(size)}" oninput="amtHint()" placeholder="amount"${first?' id="i_amt0"':' aria-label="Amount"'}>${unitCell}<span class="amtx">\u00d7</span><input class="pk-count" type="number" step="1" min="1" value="${esc(count)}" oninput="amtHint()" placeholder="1" title="How many" aria-label="How many"> ${rm}</div>`;
}
function addPackLine(){ const list=document.getElementById("packList"); if(!list) return; const u=(document.getElementById("i_unit")||{}).value||""; const tmp=document.createElement("div"); tmp.innerHTML=packRowHTML("","",false,"",u); const row=tmp.firstElementChild; list.appendChild(row); amtHint(); const inp=row.querySelector(".pk-size"); if(inp) inp.focus(); }
function rmPackLine(btn){ const list=document.getElementById("packList"); const row=btn.closest(".packrow"); if(!list||!row) return; if(list.querySelectorAll(".packrow").length<=1) return; row.remove(); amtHint(); }

/* ---------- RECIPES (with make-ability + sorting) ---------- */
const RANK_LABEL=["Can make now","Almost","Need more shopping","No ingredients yet"];
function makeRank(s){ if(s.need===0) return 3; if(s.makeable) return 0; if(s.missing.length<=2) return 1; return 2; }
function renderRecipes(v){
  let list=DB.recipes.map(r=>({r,s:recipeStatus(r)}));
  const q=norm(search.recipes);
  const F=FILT.rec;
  if(q) list=list.filter(x=>norm(x.r.name).includes(q)||allAltNames(x.r).some(n=>norm(n).includes(q)));
  if(F.cat!=="All") list=list.filter(x=>(x.r.category||"")===F.cat);
  if(F.make==="ready") list=list.filter(x=>x.s.makeable);
  else if(F.make==="almost") list=list.filter(x=>!x.s.makeable && x.s.need>0 && x.s.missing.length<=2);
  const cmpR = F.sort==="az" ? (a,b)=>cmpN(a.r.name,b.r.name)
    : F.sort==="cat" ? (a,b)=>cmpS(a.r.category,b.r.category)||cmpN(a.r.name,b.r.name)
    : (a,b)=>(makeRank(a.s)-makeRank(b.s))||(a.s.missing.length-b.s.missing.length)||cmpN(a.r.name,b.r.name);
  list.sort((a,b)=>F.dir*cmpR(a,b));
  const canNow=list.filter(x=>x.s.makeable).length;
  let h=`<div class="viewhead"><h2>Recipes</h2><span class="count">${canNow} you can make now</span></div>`;
  h+=`<div class="tools"><div class="search">${ICONS.search}<input id="recSearch" placeholder="Search recipes&hellip;" aria-label="Search recipes" value="${esc(search.recipes)}">${search.recipes?`<button class="clearx" title="Clear search" aria-label="Clear search" onclick="clearSearch('recipes')">${ICONS.x}</button>`:""}</div>`
    +ctl("recCat",[["All","All categories"],...REC_CATS.map(c=>[c,c])],F.cat)
    +ctl("recMake",[["All","All recipes"],["ready","Can make now"],["almost","Almost"]],F.make)
    +ctl("recSort",[["make","Sort: Best match"],["az","Sort: Name"],["cat","Sort: Category"]],F.sort)+dirBtn("rec")+`</div>`;
  if(!list.length) h+=empty("recipes","No recipes yet","Tap + to add one.");
  let lastHdr=null;
  list.forEach(({r,s})=>{
    let hdr=null;
    if(F.sort==="make") hdr=RANK_LABEL[makeRank(s)];
    else if(F.sort==="cat") hdr=r.category||"Uncategorized";
    if(hdr!==null && hdr!==lastHdr){ h+=`<div class="group-h">${esc(hdr)}</div>`; lastHdr=hdr; }
    const cls=s.need===0?"mk-no":s.makeable?"mk-yes":s.missing.length<=2?"mk-close":"mk-no";
    const badge=s.makeable?`<span class="badge-ok">${ICONS.check}</span>`:s.need?`<span class="chip low">${s.have}/${s.need}</span>`:"";
    const line=s.need===0
      ? `<div class="missing" style="color:var(--muted)">No ingredients added yet</div>`
      : s.missing.length
        ? `<div class="missing">Missing: <b>${s.missing.map(esc).join(", ")}</b></div>`
        : `<div class="missing" style="color:var(--ok-ink)">You have everything</div>`;
    h+=`<div class="card ${cls}" role="button" tabindex="0" onclick="openRecipe('${r.id}')">
      <div class="row1"><div class="nm">${esc(r.name)}</div>${badge}</div>
      <div class="sub">${r.category?`<span>${esc(r.category)}</span>`:""}${r.servings?`<span>${servStr(r.servings)}</span>`:""}<span>${recipeIngredientCount(r)} ingredients</span>${missingAmounts(r)?`<span class="needsamt">needs amounts</span>`:""}</div>
      ${line}
    </div>`;
  });
  v.innerHTML=h;
  $("#recSearch").oninput=e=>{search.recipes=e.target.value; const p=e.target.selectionStart; renderRecipes(v); const s=$("#recSearch"); s.focus(); s.setSelectionRange(p,p);};
  bindFilter("recCat","cat","rec"); bindFilter("recMake","make","rec"); bindSort("recSort","rec");
}
function nutPanelHTML(r){
  const nut=recipeNutrition(r); if(!nut) return "";
  return `<div class="group-h">Nutrition &middot; per serving (estimated)</div>
    <div class="nutrow">
      <div class="nutcell"><b>${Math.round(nut.kcal)}</b><span>cal</span></div>
      <div class="nutcell"><b>${Math.round(nut.p)}g</b><span>protein</span></div>
      <div class="nutcell"><b>${Math.round(nut.c)}g</b><span>carbs</span></div>
      <div class="nutcell"><b>${Math.round(nut.f)}g</b><span>fat</span></div>
    </div>
    <div class="nutrow">
      <div class="nutcell"><b>${Math.round(nut.fiber)}g</b><span>fiber</span></div>
      <div class="nutcell"><b>${Math.round(nut.sugar)}g</b><span>sugar</span></div>
      <div class="nutcell"><b>${Math.round(nut.satfat)}g</b><span>sat fat</span></div>
      <div class="nutcell"><b>${Math.round(nut.sodium)}</b><span>sodium mg</span></div>
    </div>${nut.basedOnMade?`<div class="nuthint">based on the version you last made</div>`:""}${nut.skipped&&nut.skipped.length?`<div class="nuthint">rough estimate &mdash; no nutrition data for: ${[...new Set(nut.skipped)].map(esc).join(", ")}</div>`:""}`;
}
function recipeSources(r){ if(Array.isArray(r.sources)) return r.sources.filter(x=>x&&String(x).trim()).map(x=>String(x).trim()); return (r.source&&r.source.trim())?[r.source.trim()]:[]; }
function srcLinkHTML(u){ u=String(u).trim(); const isUrl=/^(https?:\/\/|www\.)/i.test(u)||/^[^\s]+\.[a-z]{2,}(\/|$)/i.test(u); const href=isUrl?(/^https?:/i.test(u)?u:"https://"+u):null; return href?`<a class="srclink" href="${esc(href)}" target="_blank" rel="noopener">${esc(u)}</a>`:esc(u); }
function srcRowHTML(v){ return `<div class="srcrow"><input class="src-in" type="text" value="${esc(v||"")}" placeholder="https://\u2026 or a note"><button type="button" class="pk-rm" title="Remove source" onclick="rmSrc(this)">\u00d7</button></div>`; }
function srcEditorHTML(){ const list=(rDraft.sources&&rDraft.sources.length)?rDraft.sources:[""]; return `<div class="field"><label>Source(s) <span class="lblhint">\u2014 link or text; + to add more</span></label><div id="srcList">${list.map(srcRowHTML).join("")}</div><button type="button" class="addpack" onclick="addSrc()">+ add another source</button></div>`; }
function addSrc(){ const list=document.getElementById("srcList"); if(!list) return; const tmp=document.createElement("div"); tmp.innerHTML=srcRowHTML(""); const row=tmp.firstElementChild; list.appendChild(row); const inp=row.querySelector(".src-in"); if(inp) inp.focus(); }
function rmSrc(btn){ const list=document.getElementById("srcList"); const row=btn.closest(".srcrow"); if(!list||!row) return; if(list.querySelectorAll(".srcrow").length<=1){ const inp=row.querySelector(".src-in"); if(inp) inp.value=""; return; } row.remove(); }
function openRecipe(id, servOverride){
  const r=DB.recipes.find(x=>x.id===id); if(!r)return; const s=recipeStatus(r);
  const base=num(r.servings), cur=servOverride!=null?Math.max(1,num(servOverride)):base, factor=base>0?cur/base:1;
  let h=`<h3>${esc(r.name)}</h3>
    <div class="sub" style="margin:-6px 0 12px">${r.category?`<span>${esc(r.category)}</span> &middot; `:""}${base>0?servStr(base):""}</div>
    <div class="chips">${s.makeable?`<span class="badge-ok">${ICONS.check}</span><span class="chip ok">You can make this</span>`:s.need?`<span class="chip low">Have ${s.have} of ${s.need} &mdash; missing ${s.missing.length}</span>`:`<span class="chip">No ingredients listed</span>`}</div>`;
  if(base>0) h+=`<div class="servscale">Scale to <div class="stepper"><button onclick="openRecipe('${r.id}',${cur-1})" aria-label="Fewer servings">&minus;</button><div class="val">${fmtQty(cur)}</div><button onclick="openRecipe('${r.id}',${cur+1})" aria-label="More servings">+</button></div> servings${cur!==base?` <button class="linkbtn" onclick="openRecipe('${r.id}')">reset</button>`:""}</div>`;
  (r.sections||[]).forEach(sec=>{
    const items=(sec.items||[]).map(it=>({optional:!!it.optional, noNut:!!it.noNut, alts:(it.alts||[]).map(a=>({parts:(a.parts||[]).filter(p=>p.name&&p.name.trim())})).filter(a=>a.parts.length)})).filter(it=>it.alts.length);
    if(!items.length) return;
    h+=`<div class="group-h">${sec.title?esc(sec.title):"Ingredients"}</div>`;
    items.forEach(q=>{
      const opt=q.optional; const have=reqHave(q);
      const altsHtml=q.alts.map(alt=>alt.parts.map(p=>{const amt=showAmount(p,factor); const sh=altShort(p); const noamt=!(p.amount&&p.amount.trim()); return `<span class="alt ${partOK(p)?'alt-have':''}">${esc(p.name)}${p.prep?`<span class="prepnote">, ${esc(p.prep)}</span>`:""}${amt?` <span class="amt2">${esc(amt)}</span>`:""}${noamt?` <span class="noamt">add amount</span>`:""}${sh?` <span class="short">have ${fmtQty(sh.have)} ${esc(sh.unit||"")}</span>`:""}${partExpired(p)?` <span class="ingexp">expired</span>`:""}${p.note?` <span class="ingnote">\u2014 ${esc(p.note)}</span>`:""}</span>`;}).join(`<span class="orsep">+</span>`)).join(`<span class="orsep">or</span>`);
      const mk=opt?(have?`<span class="mark have">${ICONS.check}</span>`:`<span class="mark opt">&ndash;</span>`):`<span class="mark ${have?'have':'no'}">${have?ICONS.check:ICONS.x}</span>`;
      h+=`<div class="rd-ing">${mk}<span class="reqtext">${altsHtml}${opt?` <span class="optnote">optional</span>`:""}${q.noNut?` <span class="optnote">not counted in nutrition</span>`:""}</span></div>`;
    });
  });
  h+=nutPanelHTML(r);
  if(r.instructions){ h+=`<div class="group-h">Instructions</div><div class="rd-steps">${parseTimers(esc(r.instructions))}</div>`; }
  if(r.notes){ h+=`<div class="group-h">Notes</div><div class="rd-steps">${esc(r.notes)}</div>`; }
  const _srcs=recipeSources(r);
  if(_srcs.length){ h+=`<div class="group-h">Source${_srcs.length>1?"s":""}</div><div class="rd-steps">${_srcs.map(srcLinkHTML).join("<br>")}</div>`; }
  h+=`<div class="btnrow">
        <button class="btn primary" onclick="openCook('${r.id}',${cur})">I made this</button>
        <button class="btn ghost" onclick="editRecipe('${r.id}')">Edit</button>
      </div>
      <div class="btnrow"><button class="btn ghost" style="flex:1" onclick="openShoppingList('${r.id}')">Shopping list</button><button class="btn ghost" style="flex:1" onclick="shareRecipe('${r.id}')">Share</button></div>
      <div class="btnrow"><button class="btn danger" style="flex:1" onclick="del('recipes','${r.id}')">Delete recipe</button></div>`;
  openSheet(h, null, {keepScroll: servOverride!=null});
}
/* ---- Share: printable / PDF / copy-as-text ---- */
function recipeText(r){
  const L=[]; L.push(r.name||"Recipe");
  const meta=[r.category, r.servings?servStr(r.servings):""].filter(Boolean).join("  \u00b7  "); if(meta) L.push(meta);
  L.push(""); L.push("INGREDIENTS");
  allReqs(r).forEach(q=>{ const line=q.alts.map(alt=>alt.parts.map(p=>p.name+(p.amount?" \u2014 "+p.amount:"")+(p.prep?", "+p.prep:"")+(p.note?" ("+p.note+")":"")).join(" + ")).join("  OR  "); L.push("- "+line+(q.optional?" (optional)":"")); });
  if(r.instructions&&r.instructions.trim()){ L.push(""); L.push("INSTRUCTIONS"); L.push(r.instructions.trim()); }
  if(r.notes&&r.notes.trim()){ L.push(""); L.push("NOTES"); L.push(r.notes.trim()); }
  const nut=recipeNutrition(r); if(nut){ L.push(""); L.push("Per serving (estimated): "+Math.round(nut.kcal)+" cal, "+Math.round(nut.p)+"g protein, "+Math.round(nut.c)+"g carbs, "+Math.round(nut.f)+"g fat, "+Math.round(nut.sodium)+"mg sodium"); }
  const srcs=recipeSources(r); if(srcs.length){ L.push(""); L.push(srcs.length>1?"Sources:":"Source:"); srcs.forEach(v=>L.push(v)); }
  return L.join("\n");
}
function recipePrintHTML(r){
  const meta=[r.category, r.servings?servStr(r.servings):""].filter(Boolean).join("  \u00b7  ");
  const ing=allReqs(r).map(q=>{ const line=q.alts.map(alt=>alt.parts.map(p=>`${esc(p.name)}${p.amount?` <b>${esc(p.amount)}</b>`:""}${p.prep?`, <i>${esc(p.prep)}</i>`:""}${p.note?` <span class="pnote">(${esc(p.note)})</span>`:""}`).join(" + ")).join(` <span class="por">or</span> `); return `<li>${line}${q.optional?` <span class="popt">optional</span>`:""}</li>`; }).join("");
  const instr=(r.instructions&&r.instructions.trim())?`<h2>Instructions</h2><div class="pinstr">${esc(r.instructions.trim()).replace(/\n/g,"<br>")}</div>`:"";
  const notes=(r.notes&&r.notes.trim())?`<h2>Notes</h2><div class="pinstr">${esc(r.notes.trim()).replace(/\n/g,"<br>")}</div>`:"";
  const nut=recipeNutrition(r); const nutLine=nut?`<div class="pnut">Per serving (estimated): ${Math.round(nut.kcal)} cal \u00b7 ${Math.round(nut.p)}g protein \u00b7 ${Math.round(nut.c)}g carbs \u00b7 ${Math.round(nut.f)}g fat \u00b7 ${Math.round(nut.sodium)}mg sodium</div>`:"";
  const srcs=recipeSources(r); const srcBlock=srcs.length?`<h2>Source${srcs.length>1?"s":""}</h2><div class="psrc">${srcs.map(v=>esc(v)).join("<br>")}</div>`:"";
  return `<div class="psheet"><h1>${esc(r.name||"Recipe")}</h1>${meta?`<div class="pmeta">${esc(meta)}</div>`:""}${nutLine}<h2>Ingredients</h2><ul class="ping">${ing}</ul>${instr}${notes}${srcBlock}<div class="pfoot">MinKitchen</div></div>`;
}
function printRecipe(id){ const r=DB.recipes.find(x=>x.id===id); if(!r) return; let pa=document.getElementById("printArea"); if(!pa){ pa=document.createElement("div"); pa.id="printArea"; document.body.appendChild(pa); } pa.innerHTML=recipePrintHTML(r);
  const orig=document.title; document.title=(r.name||"Recipe").replace(/[\/\\]+/g," ").trim()||"Recipe";   // browser uses document.title as the default PDF filename
  let done=false; const restore=function(){ if(done) return; done=true; document.title=orig; window.removeEventListener("afterprint",restore); };
  window.addEventListener("afterprint",restore);
  setTimeout(function(){ window.print(); setTimeout(restore,3000); },30); }
function copyText(txt,msg){ if(!txt||!txt.trim()){ toast("Nothing to copy"); return; } msg=msg||"Copied to clipboard"; if(navigator.clipboard&&navigator.clipboard.writeText){ navigator.clipboard.writeText(txt).then(()=>toast(msg)).catch(()=>fallbackCopy(txt,msg)); } else fallbackCopy(txt,msg); }
function fallbackCopy(txt,msg){ try{ const ta=document.createElement("textarea"); ta.value=txt; ta.style.position="fixed"; ta.style.opacity="0"; document.body.appendChild(ta); ta.focus(); ta.select(); document.execCommand("copy"); ta.remove(); toast(msg||"Copied to clipboard"); }catch(e){ toast("Couldn\u2019t copy"); } }
function copyRecipeText(id){ const r=DB.recipes.find(x=>x.id===id); if(r) copyText(recipeText(r),"Recipe copied \u2014 paste it into a message"); }
function shareRecipe(id){ const r=DB.recipes.find(x=>x.id===id); if(!r) return;
  const box=$("#confirmBox");
  box.innerHTML='<div class="cfmsg" id="shTitle"></div><div class="sharecol">'
    +'<button class="btn primary" id="shPrint">Print / Save as PDF</button>'
    +'<button class="btn ghost" id="shCopy">Copy as text</button>'
    +(navigator.share?'<button class="btn ghost" id="shShare">Share\u2026</button>':'')
    +'<button class="btn ghost" id="shCancel">Cancel</button></div>';
  box.querySelector("#shTitle").textContent="Share \u201c"+(r.name||"recipe")+"\u201d";
  box.querySelector("#shPrint").onclick=function(){ closeConfirm(); printRecipe(id); };
  box.querySelector("#shCopy").onclick=function(){ closeConfirm(); copyRecipeText(id); };
  const sh=box.querySelector("#shShare"); if(sh) sh.onclick=function(){ closeConfirm(); try{ navigator.share({title:r.name||"Recipe", text:recipeText(r)}).catch(()=>{}); }catch(e){} };
  box.querySelector("#shCancel").onclick=closeConfirm;
  $("#confirm").classList.add("show");
}
/* ---- Cook flow: auto-deplete inventory + optionally log to prepped ---- */
let cookDraft=null;
function openCook(id, servTarget){
  const r=DB.recipes.find(x=>x.id===id); if(!r) return;
  const base=num(r.servings), cur=(servTarget!=null&&num(servTarget)>0)?num(servTarget):base, factor=base>0?cur/base:1;   // honor the recipe view's scale
  const rows=[], untracked=[];
  allReqs(r).forEach(q=>{
    const alts=q.alts.map(alt=>({
      label: alt.parts.map(p=>p.name).join(" + "),
      parts: alt.parts.filter(p=>!ALWAYS_OK.has(norm(p.name))).map(p=>{ const inv=invByName(p.name); return inv?{name:p.name,invId:inv.id,unit:inv.unit,have:num(inv.qty),use:num(deductGuess(p.amount,inv))*factor}:null; }).filter(Boolean)
    }));
    if(!alts.some(a=>a.parts.length)){ if(!q.optional && !q.alts.every(a=>a.parts.every(p=>ALWAYS_OK.has(norm(p.name))))) untracked.push(reqLabel(q)); return; }
    let chosen=q.alts.findIndex(a=>altSat(a)); if(chosen<0) chosen=alts.findIndex(a=>a.parts.length); if(chosen<0) chosen=0;
    if(!alts[chosen].parts.length){ const c2=alts.findIndex(a=>a.parts.length); if(c2>=0) chosen=c2; }
    rows.push({key:reqLabel(q), optional:!!q.optional, used:!q.optional, alts, chosen});
  });
  cookDraft={id:r.id, category:r.category||"", rows, untracked, addPrep:true, servings: cur||r.servings||4, location:"Freezer", name:r.name};
  renderCook();
}
function renderCook(){
  const d=cookDraft;
  let h=`<h3>I made ${esc(d.name)}</h3>`;
  if(d.rows.length){
    h+=`<div class="group-h">Use from inventory</div>`;
    d.rows.forEach((row,i)=>{
      const alt=row.alts[row.chosen];
      const picker = row.alts.length>1
        ? `<select class="ckpick chevsel" onchange="cookPick(${i},this.value)">${row.alts.map((a,ai)=>`<option value="${ai}" ${ai===row.chosen?"selected":""}>${esc(a.label)}</option>`).join("")}</select>`
        : `<div class="ck-nm">${esc(alt.label)}</div>`;
      const head = row.optional
        ? `<div class="ckopt"><input type="checkbox" ${row.used?"checked":""} onchange="cookUse(${i},this.checked)">${picker}<span class="optnote">optional</span></div>`
        : picker;
      h+=`<div class="cookgroup${row.optional&&!row.used?' off':''}">${head}`;
      if(alt.parts.length) alt.parts.forEach((p,pi)=>{
        h+=`<div class="cookrow"><div style="flex:1"><div class="ck-sub2">${esc(p.name)} &middot; have ${fmtQty(p.have)} ${esc(p.unit||"")}</div></div>
          <div class="stepper"><button onclick="cookAdj(${i},${pi},-1)" aria-label="Use less">&minus;</button><input class="ck-in" id="ck_${i}_${pi}" type="number" step="any" value="${fmtQty(p.use)}" oninput="cookSet(${i},${pi},this.value)"><button onclick="cookAdj(${i},${pi},1)" aria-label="Use more">+</button></div>
          <span class="ck-u">${esc(p.unit||"")}</span></div>`;
      });
      else h+=`<div class="ck-sub2" style="padding:2px 0;color:var(--muted)">nothing tracked to deduct</div>`;
      h+=`</div>`;
    });
  }
  if(d.untracked.length){
    h+=`<div class="hint" style="margin-top:12px">Not in inventory: ${d.untracked.map(esc).join(", ")}</div>`;
  }
  h+=`<div class="group-h">Add to prepped meals</div>
    <label class="ckline"><input type="checkbox" id="ck_add" ${d.addPrep?"checked":""} onchange="cookDraft.addPrep=this.checked"> Log <b>${esc(d.name)}</b> as a prepped meal</label>
    <div class="grid2" style="margin-top:10px">${F("Servings made","ck_serv",d.servings,"number")}${Fsel("Location","ck_loc",LOCATIONS,d.location)}</div>
    <div class="btnrow"><button class="btn ghost" onclick="closeSheet()">Cancel</button><button class="btn primary" onclick="cookApply()">Done</button></div>`;
  openSheet(h, ()=>cookApply(), {keepScroll:true, alwaysAsk:true});
}
function cookKeepFields(){ const sv=document.getElementById("ck_serv"), lc=document.getElementById("ck_loc"); if(sv) cookDraft.servings=sv.value; if(lc) cookDraft.location=lc.value; }
function cookPick(i,ai){ cookKeepFields(); cookDraft.rows[i].chosen=num(ai); renderCook(); }
function cookUse(i,checked){ cookKeepFields(); cookDraft.rows[i].used=checked; renderCook(); }
function cookSet(i,pi,v){ const p=cookDraft.rows[i].alts[cookDraft.rows[i].chosen].parts[pi]; p.use=Math.max(0,num(v)); }
function cookAdj(i,pi,dl){ const p=cookDraft.rows[i].alts[cookDraft.rows[i].chosen].parts[pi]; p.use=Math.max(0,+(num(p.use)+dl).toFixed(2)); const el=document.getElementById("ck_"+i+"_"+pi); if(el) el.value=fmtQty(p.use); }
function cookApply(){
  const d=cookDraft;
  const addPrep=document.getElementById("ck_add").checked;
  const serv=num(val("ck_serv"))||d.servings;
  const loc=val("ck_loc");
  d.rows.forEach(row=>{ if(!row.used) return; row.alts[row.chosen].parts.forEach(p=>{ if(num(p.use)>0){ const inv=DB.inventory.find(z=>z.id===p.invId); if(inv) inv.qty=Math.max(0,+(num(inv.qty)-num(p.use)).toFixed(2)); } }); });
  const lm={}; d.rows.forEach(row=>{ lm[row.key]={alt:row.chosen, used:!!row.used}; }); const rec=DB.recipes.find(x=>x.id===d.id); if(rec) rec.lastMade=lm;
  if(addPrep) DB.prepped.push({id:uid(), name:d.name, category:d.category||"", servings:serv, startServings:serv, location:loc, dateMade:today(), bestBy:"", notes:""});
  save(); closeSheet(); TAB = addPrep ? "prepped" : "inventory"; toast("Cooked \u2014 inventory updated"); render();
}

/* ---------- RESTOCK ---------- */
function restockView(){
  const F=FILT.restock, rq=norm(search.restock);
  let low=DB.inventory.filter(i=>restockStatus(i).t!=="OK");
  if(rq) low=low.filter(i=>norm(i.name).includes(rq));
  if(F.loc!=="All") low=low.filter(i=>i.location===F.loc);
  if(F.status!=="All") low=low.filter(i=>restockStatus(i).t===F.status);
  const rank=i=>{const t=restockStatus(i).t; return t==="OUT"?0:t==="EXPIRED"?1:2;};
  const SORTR={
    status:(a,b)=>(rank(a)-rank(b))||cmpN(a.name,b.name),
    name:(a,b)=>cmpN(a.name,b.name),
    location:(a,b)=>cmpS(a.location,b.location)||cmpN(a.name,b.name),
    amount:(a,b)=>(num(a.qty)-num(b.qty))||cmpN(a.name,b.name)
  };
  low.sort((a,b)=>F.dir*(SORTR[F.sort]||SORTR.status)(a,b));
  // ingredients recipes need that aren't in inventory at all
  const stockedNames=new Set(DB.inventory.map(i=>norm(i.name)));
  const untracked=new Set();
  DB.recipes.forEach(r=>allReqs(r).forEach(q=>{ if(q.optional) return;
    const parts=q.alts.flatMap(a=>a.parts).filter(p=>p.name&&p.name.trim());
    if(parts.length && !parts.some(p=>stockedNames.has(norm(p.name))||ALWAYS_OK.has(norm(p.name)))) untracked.add(reqLabel(q)); }));
  const unt=[...untracked].filter(n=>!rq||norm(n).includes(rq)).sort();
  const showUnt = F.loc==="All" && F.status==="All" && unt.length>0;
  // inventory and prepped food expiring within SOON_DAYS (prepped also when already expired;
  // expired inventory is already on the restock list). Items you have none of are skipped.
  let soon=[];
  if(F.status==="All"||F.status==="SOON"){
    DB.inventory.forEach(i=>{ const dd=daysUntil(i.bestBy); if(dd!==null&&dd>=0&&dd<=SOON_DAYS&&num(i.qty)>0) soon.push({kind:"inv",item:i,dd}); });
    DB.prepped.forEach(p=>{ const dd=daysUntil(p.bestBy); if(dd!==null&&dd<=SOON_DAYS&&num(p.servings)>0) soon.push({kind:"prep",item:p,dd}); });
    if(rq) soon=soon.filter(x=>norm(x.item.name).includes(rq));
    if(F.loc!=="All") soon=soon.filter(x=>x.item.location===F.loc);
    soon.sort((a,b)=>(a.dd-b.dd)||cmpN(a.item.name,b.item.name));
  }
  if(F.status==="SOON") low=[];
  return {F, low, unt: showUnt?unt:[], showUnt, soon};
}
function renderRestock(v){
  const {F, low, unt, showUnt, soon}=restockView();
  let h=`<div class="viewhead"><h2>Restock List</h2><span class="count">${low.length} to restock</span></div>`;
  h+=`<div class="tools"><div class="search">${ICONS.search}<input id="rstSearch" placeholder="Search restock&hellip;" aria-label="Search restock" value="${esc(search.restock)}">${search.restock?`<button class="clearx" title="Clear search" aria-label="Clear search" onclick="clearSearch('restock')">${ICONS.x}</button>`:""}</div>`
    +ctl("rstLoc",[["All","All locations"],...LOCATIONS.map(l=>[l,l])],F.loc)
    +ctl("rstStatus",[["All","Any status"],["OUT","Out"],["EXPIRED","Expired"],["LOW","Low"],["SOON","Use soon"]],F.status)
    +ctl("rstSort",[["status","Sort: Status"],["name","Sort: Name"],["location","Sort: Location"],["amount","Sort: Amount left"]],F.sort)
    +dirBtn("restock")+`</div>`;
  if(soon.length){
    h+=`<div class="group-h">Use soon (expiring within ${SOON_DAYS} days)</div>`;
    soon.forEach(x=>{ const it=x.item, isPrep=x.kind==="prep";
      const when = x.dd<0 ? `expired ${esc(fmtDate(it.bestBy))}` : x.dd===0 ? "expires today" : x.dd===1 ? "expires tomorrow" : `expires in ${x.dd} days`;
      const have = isPrep ? servStr(it.servings) : `have ${esc(qtyStr(it))}`;
      h+=`<div class="card" style="padding:12px 14px;cursor:pointer;background:${tint(it.category)}" onclick="${isPrep?'editPrep':'editInv'}('${it.id}')" role="button" tabindex="0" title="Tap to edit"><div class="row1"><div class="nm" style="font-size:16px">${esc(it.name)}</div><span class="chip ${x.dd<0?'out':'low'}">${x.dd<0?'EXPIRED':'USE SOON'}</span></div>
        <div class="sub"><span>${isPrep?"Prepped":"Inventory"}</span><span${x.dd<0?' class="ingexp"':''}>${when}</span><span>${have}</span>${it.location?`<span>${esc(it.location)}</span>`:""}</div></div>`; });
    if(low.length||showUnt) h+=`<div class="group-h">Restock</div>`;
  }
  if(!low.length && !showUnt && !soon.length) h+= F.status==="SOON" ? empty("restock","Nothing expiring soon","Nothing in Inventory or Prepped expires in the next "+SOON_DAYS+" days.") : empty("restock","All stocked up","Nothing is low or out, and nothing is expiring soon. Nice.");
  low.forEach(i=>{ const st=restockStatus(i);
    h+=`<div class="card" style="padding:12px 14px;background:${tint(i.category)}"><div class="row1"><div class="nm" style="font-size:16px">${esc(i.name)}</div><span class="chip ${st.c}">${st.t}</span></div>
      <div class="sub"><span>have ${esc(qtyStr(i))}</span>${isExpired(i)?`<span class="ingexp">expired ${esc(fmtDate(i.bestBy))}</span>`:""}${i.category?`<span>${esc(i.category)}</span>`:""}${i.location?`<span>${esc(i.location)}</span>`:""}</div></div>`; });
  if(showUnt){
    h+=`<div class="group-h">Not in inventory (needed by recipes)</div>`;
    unt.forEach(n=>{ h+=`<div class="card" style="padding:12px 14px;background:${tint(n)}"><div class="row1"><div class="nm" style="font-size:16px">${esc(n)}</div><span class="chip out">MISSING</span></div></div>`; });
  }
  h+=`<div class="btnrow"><button class="btn ghost" onclick="copyRestock()">Copy list</button></div>`;
  v.innerHTML=h;
  const rs=$("#rstSearch"); if(rs) rs.oninput=e=>{search.restock=e.target.value; const pos=e.target.selectionStart; renderRestock(v); const s2=$("#rstSearch"); s2.focus(); s2.setSelectionRange(pos,pos);};
  bindFilter("rstLoc","loc","restock"); bindFilter("rstStatus","status","restock"); bindSort("rstSort","restock");
}
function copyRestock(){
  const {low, unt}=restockView();
  const lines=low.map(i=>"- "+i.name+" ("+restockStatus(i).t+")").concat(unt.map(n=>"- "+n+" (missing)"));
  copyText(lines.join("\n"));
}
function shopLists(id){ const r=DB.recipes.find(x=>x.id===id); const s=recipeStatus(r); const optMissing=allReqs(r).filter(q=>q.optional&&!reqHave(q)).map(reqLabel); return {r,s,optMissing}; }
function openShoppingList(id){
  const {r,s,optMissing}=shopLists(id); let h=`<h3>Shopping list</h3>`;
  if(s.missing.length) h+=`<div class="group-h">For ${esc(r.name)}</div>`+s.missing.map(m=>`<div class="shopitem">${esc(m)}</div>`).join("");
  if(optMissing.length) h+=`<div class="group-h">Optional for ${esc(r.name)}</div>`+optMissing.map(m=>`<div class="shopitem">${esc(m)}</div>`).join("");
  if(!s.missing.length && !optMissing.length) h+=`<div class="rd-steps">You have everything for this recipe.</div>`;
  h+=`<div class="btnrow"><button class="btn ghost" onclick="copyShop('${id}')">Copy</button><button class="btn primary" onclick="closeSheet()">Done</button></div>`;
  openSheet(h);
}
function copyShop(id){
  const {s,optMissing}=shopLists(id); const lines=[];
  s.missing.forEach(m=>lines.push("- "+m));
  optMissing.forEach(m=>lines.push("- "+m+" (optional)"));
  const txt=lines.join("\n");
  copyText(txt);
}

/* ============================ FORMS ============================ */
function editPrep(id,pre){
  const p = id?DB.prepped.find(x=>x.id===id):Object.assign({name:"",servings:4,location:"Freezer",dateMade:today(),bestBy:"",notes:""},pre||{});
  openSheet(`<h3>${id?"Edit":"Add"} prepped meal</h3>
    ${F("Meal name","p_name",p.name)}
    ${Fsel("Category","p_cat",["",...REC_CATS],p.category||"")}
    <div class="grid2">${F("Servings","p_serv",p.servings,"number")}${Fsel("Location","p_loc",LOCATIONS,p.location)}</div>
    <div class="grid2">${Fdate("Date made","p_made",p.dateMade)}${Fdate("Best by","p_best",p.bestBy)}</div>
    ${Ftext("Notes","p_notes",p.notes)}
    ${saveRow(()=>savePrep(id))}`, ()=>savePrep(id));
}
function savePrep(id){
  const o={name:val("p_name").trim(),category:val("p_cat"),servings:num(val("p_serv")),location:val("p_loc"),
    dateMade:val("p_made"),bestBy:val("p_best"),notes:val("p_notes").trim()};
  if(!o.name) return toast("Name required");
  if(id){ const t=DB.prepped.find(x=>x.id===id); Object.assign(t,o);
    if(o.servings>num(t.startServings)) t.startServings=o.servings; if(t.startServings===undefined) t.startServings=o.servings; delete t.alertAt; }
  else { o.id=uid(); o.startServings=o.servings; DB.prepped.push(o); }
  savedMsg="Saved"; save(); closeSheet(); render();
}
function editInv(id,pre){
  const i = id?DB.inventory.find(x=>x.id===id):Object.assign({name:"",category:"",qty:1,unit:"",location:"Fridge",dateIn:"",bestBy:"",notes:""},pre||{});
  const nameField=`<div class="field"><label for="i_name">Ingredient</label><input id="i_name" type="text" value="${esc(i.name)}" oninput="onIngName(this.value)"></div>`;
  const catField=`<div class="field"><label for="i_cat">Category ${id?"":"(auto)"}</label><select class="chevsel" id="i_cat" onchange="this.dataset.userset=1">${["",...INV_CATS].map(o=>`<option value="${esc(o)}" ${o===(i.category||"")?"selected":""}>${o?esc(o):"None"}</option>`).join("")}</select></div>`;
  const locField=`<div class="field"><label for="i_loc">Location ${id?"":"(auto)"}</label><select class="chevsel" id="i_loc" onchange="this.dataset.userset=1">${["",...LOCATIONS].map(o=>`<option value="${esc(o)}" ${o===(i.location||"")?"selected":""}>${o?esc(o):"None"}</option>`).join("")}</select></div>`;
  const c=i.conv||{};
  const uopt=(id2,cur)=>`<select class="chevsel" id="${id2}">${UNITS.map(u=>`<option value="${esc(u)}"${normUnit(u)===normUnit(cur||"")&&(u!==""||!cur)?" selected":""}>${u===""?"unit":esc(u)}</option>`).join("")}</select>`;
  const convField=`<div class="field"><label for="c_an">Conversion (optional)</label>
    <div class="convrow">
      <input id="c_an" type="number" step="any" placeholder="1" value="${c.an!=null?esc(c.an):""}">
      ${uopt("c_au",c.au||"cup")}
      <span class="conveq">=</span>
      <input id="c_bn" type="number" step="any" placeholder="205" value="${c.bn!=null?esc(c.bn):""}">
      ${uopt("c_bu",c.bu||"g")}
    </div>
    <div class="subhint" id="c_hint"></div></div>`;
  const unitOpts=UNITS.map(u=>`<option value="${esc(u)}"${normUnit(u)===normUnit(i.unit||"")&&(u!==""||!i.unit)?" selected":""}>${u===""?"unit":esc(u)}</option>`).join("");
  let _lines;
  if(!id){ _lines=[{size:"",count:""}]; }
  else { const _st=itemPacks(i), _sum=_st.reduce((a,p)=>a+p.size*p.count,0), _tol=Math.max(0.02,num(i.qty)*0.02);
    _lines=(_st.length && Math.abs(_sum-num(i.qty))<=_tol) ? _st.map(p=>({size:fmtQty(p.size),count:_cntDisp(p.count)})) : [{size:fmtQty(num(i.qty)),count:""}]; }
  const _rows=_lines.map((ln,idx)=>packRowHTML(ln.size,ln.count,idx===0,unitOpts,i.unit)).join("");
  const amtGroup=`<div class="field"><label for="i_amt0">Amount <span class="lblhint">\u2014 one line per size; + to add another</span></label>
    <div id="packList">${_rows}</div>
    <button type="button" class="addpack" onclick="addPackLine()">+ add another size</button>
    <div class="subhint" id="i_amthint"></div></div>`;
  openSheet(`<h3>${id?"Edit":"Add"} inventory item</h3>
    ${nameField}
    ${amtGroup}
    <div class="grid2">${catField}${locField}</div>
    <div class="grid2">${Fdate("Date bought","i_in",i.dateIn)}${Fdate("Best by","i_best",i.bestBy)}</div>
    ${convField}
    ${Ftext("Notes","i_notes",i.notes)}
    ${saveRow(()=>saveInv(id))}`, ()=>saveInv(id));
  if(id){ ["i_cat","i_loc"].forEach(x=>{const s=document.getElementById(x); if(s)s.dataset.userset=1;}); }  // don't auto-change an existing item
  else onIngName(i.name);
  updateConvHint(); amtHint();
}
function saveInv(id){
  const rows=[...document.querySelectorAll("#packList .packrow")].map(function(row){ return {size:num((row.querySelector(".pk-size")||{}).value), count:num((row.querySelector(".pk-count")||{}).value)||1}; }).filter(p=>p.size>0);
  const total=Math.round(rows.reduce((a,p)=>a+p.size*p.count,0)*1000)/1000;
  const o={name:val("i_name").trim(),category:val("i_cat"),qty:total,unit:val("i_unit"),
    location:val("i_loc"),dateIn:val("i_in"),bestBy:val("i_best"),notes:val("i_notes").trim()};
  if(!o.name) return toast("Name required");
  if(!rows.length||total<=0) return toast("Amount required");
  const multi = rows.length>1 || rows.some(p=>p.count>1);
  if(multi) o.packs=rows.map(p=>({size:p.size,count:p.count}));
  const an=num(val("c_an")), bn=num(val("c_bn")), au=val("c_au"), bu=val("c_bu");
  const conv=(an>0&&bn>0&&au&&bu)?{an,au,bn,bu}:null;
  if(conv) o.conv=conv;
  if(id){ const t=DB.inventory.find(x=>x.id===id); Object.assign(t,o);
    if(!conv) delete t.conv;
    if(!multi) delete t.packs;
    delete t.each;
    if(o.qty>num(t.startQty)||t.startQty===undefined) t.startQty=o.qty; delete t.alertAt; }
  else { o.id=uid(); o.startQty=o.qty; DB.inventory.push(o); }
  savedMsg="Saved"; save(); closeSheet(); render();
}
let rDraft=null;
function blankPart(){ return {name:"",amount:"",prep:""}; }
function blankItem(){ return {optional:false, alts:[{parts:[blankPart()]}]}; }
function blankSection(){ return {title:"", items:[blankItem()]}; }
function editRecipe(id){
  const r = id?DB.recipes.find(x=>x.id===id):{name:"",category:"Main",servings:4,instructions:"",notes:"",sections:[blankSection()]};
  rDraft={ id:id||null, name:r.name||"", category:r.category||"Main", servings:r.servings||"", instructions:r.instructions||"", notes:r.notes||"", sources: Array.isArray(r.sources)?r.sources.slice():(r.source?[r.source]:[]),
    sections: JSON.parse(JSON.stringify((r.sections&&r.sections.length)?r.sections:[blankSection()])) };
  rDraft.sections.forEach(s=>{ if(!s.items||!s.items.length) s.items=[blankItem()]; s.items.forEach(it=>{ if(!it.alts||!it.alts.length) it.alts=[{parts:[blankPart()]}]; it.alts.forEach(a=>{ if(!a.parts||!a.parts.length) a.parts=[blankPart()]; }); }); });
  openSheet(recipeForm(), ()=>saveRecipe());
}
function recipeForm(){
  const invOpts=DB.inventory.slice().sort((a,b)=>norm(a.name)<norm(b.name)?-1:1).map(i=>`<option value="${esc(i.name)}">`).join("");
  return `<h3>${rDraft.id?"Edit":"Add"} recipe</h3>
    <datalist id="invNames">${invOpts}</datalist>
    ${F("Recipe name","r_name",rDraft.name)}
    <div class="grid2">${Fsel("Category","r_cat",REC_CATS,rDraft.category)}${F("Servings","r_serv",rDraft.servings,"number")}</div>
    <div class="fieldhead">Ingredients</div>
    <div id="secWrap">${secEditorHTML()}</div>
    ${Ftext("Instructions","r_instr",rDraft.instructions)}
    ${Ftext("Notes","r_notes",rDraft.notes)}
    ${srcEditorHTML()}
    ${saveRow(()=>saveRecipe())}`;
}
function secRerender(){ const w=document.getElementById("secWrap"); if(w){ w.innerHTML=secEditorHTML(); enhanceSelects(w); } }
function secEditorHTML(){
  return rDraft.sections.map((sec,si)=>`
    <div class="sec">
      <div class="sechead">
        <input class="sectitle" placeholder="Section name (optional)" value="${esc(sec.title)}" oninput="rDraft.sections[${si}].title=this.value">
        <span class="reqctrls">${rDraft.sections.length>1?`<button title="move up" onclick="moveSection(${si},-1)">↑</button><button title="move down" onclick="moveSection(${si},1)">↓</button><button title="remove section" onclick="rmSection(${si})">✕</button>`:""}</span>
      </div>
      ${sec.items.map((it,ii)=>reqHTML(si,ii,it)).join("")}
      <button type="button" class="addline" onclick="addItem(${si})">+ add ingredient</button>
    </div>`).join("")
    +`<button type="button" class="addsec" onclick="addSection()">+ add section</button>`;
}
function reqHTML(si,ii,it){
  let body="";
  it.alts.forEach((alt,ai)=>{
    if(ai>0) body+=`<div class="orline"><span>or</span></div>`;
    alt.parts.forEach((p,pi)=>{ body+=partRowHTML(si,ii,ai,pi,p); });
    if(ai>0 || alt.parts.length>1) body+=`<div class="andline"><button type="button" class="linkbtn" onclick="addPart(${si},${ii},${ai})">+ and (combine into this substitute)</button></div>`;
  });
  return `<div class="req">
    <div class="reqbar"><label class="optchk"><input type="checkbox" ${it.optional?"checked":""} onchange="rDraft.sections[${si}].items[${ii}].optional=this.checked"> optional</label><label class="optchk"><input type="checkbox" ${it.noNut?"checked":""} onchange="rDraft.sections[${si}].items[${ii}].noNut=this.checked"> skip nutrition</label><span class="reqctrls"><button title="move up" onclick="moveItem(${si},${ii},-1)">↑</button><button title="move down" onclick="moveItem(${si},${ii},1)">↓</button><button title="remove ingredient" onclick="rmItem(${si},${ii})">✕</button></span></div>
    ${body}
    <div class="orsubline"><button type="button" class="linkbtn" onclick="addAlt(${si},${ii})">+ or (substitute / choice)</button></div>
  </div>`;
}
function partRowHTML(si,ii,ai,pi,p){
  const pp=parseAmt(p.amount)||{n:null,unit:""}; const nv=pp.n!=null?pp.n:""; const uv=pp.unit||"";
  const known=UNITS.some(u=>normUnit(u)===normUnit(uv));
  const custom=(uv&&!known)?`<option value="${esc(uv)}" selected>${esc(uv)}</option>`:"";
  const uopts=UNITS.map(u=>`<option value="${esc(u)}"${(normUnit(u)===normUnit(uv)&&(u!==""||uv===""))?" selected":""}>${u===""?"unit":esc(u)}</option>`).join("");
  return `<div class="altrow">
    <span class="orlbl">${pi>0?"+":""}</span>
    <input class="altname" list="invNames" placeholder="ingredient" value="${esc(p.name)}" oninput="rDraft.sections[${si}].items[${ii}].alts[${ai}].parts[${pi}].name=this.value">
    <input class="altnum" type="number" step="any" placeholder="amt" value="${esc(nv)}" id="pn_${si}_${ii}_${ai}_${pi}" oninput="partAmt(${si},${ii},${ai},${pi})">
    <select class="altunit chevsel" id="pu_${si}_${ii}_${ai}_${pi}" onchange="partAmt(${si},${ii},${ai},${pi})">${custom}${uopts}</select>
    <button class="altx" title="remove" onclick="rmPart(${si},${ii},${ai},${pi})">✕</button>
  </div>
  <div class="partmeta"><input class="altprep" placeholder="prep (optional)" value="${esc(p.prep||'')}" oninput="rDraft.sections[${si}].items[${ii}].alts[${ai}].parts[${pi}].prep=this.value"><input class="altprep" placeholder="note (optional)" value="${esc(p.note||'')}" oninput="rDraft.sections[${si}].items[${ii}].alts[${ai}].parts[${pi}].note=this.value"></div>`;
}
function partAmt(si,ii,ai,pi){ const nEl=document.getElementById("pn_"+si+"_"+ii+"_"+ai+"_"+pi),uEl=document.getElementById("pu_"+si+"_"+ii+"_"+ai+"_"+pi); const n=(nEl.value||"").trim(),u=(uEl.value||"").trim(); rDraft.sections[si].items[ii].alts[ai].parts[pi].amount = n?(u?n+" "+u:n):""; }
function addSection(){ rDraft.sections.push(blankSection()); secRerender(); }
function rmSection(si){ rDraft.sections.splice(si,1); if(!rDraft.sections.length) rDraft.sections=[blankSection()]; secRerender(); }
function addItem(si){ rDraft.sections[si].items.push(blankItem()); secRerender(); }
function moveItem(si,ii,dir){ const a=rDraft.sections[si].items; const j=ii+dir; if(j<0||j>=a.length) return; const t=a[ii]; a[ii]=a[j]; a[j]=t; secRerender(); }
function moveSection(si,dir){ const a=rDraft.sections; const j=si+dir; if(j<0||j>=a.length) return; const t=a[si]; a[si]=a[j]; a[j]=t; secRerender(); }
function rmItem(si,ii){ rDraft.sections[si].items.splice(ii,1); if(!rDraft.sections[si].items.length) rDraft.sections[si].items=[blankItem()]; secRerender(); }
function addAlt(si,ii){ rDraft.sections[si].items[ii].alts.push({parts:[blankPart()]}); secRerender(); }
function addPart(si,ii,ai){ rDraft.sections[si].items[ii].alts[ai].parts.push(blankPart()); secRerender(); }
function rmPart(si,ii,ai,pi){ const alt=rDraft.sections[si].items[ii].alts[ai]; alt.parts.splice(pi,1); if(!alt.parts.length){ rmAlt(si,ii,ai); return; } secRerender(); }
function rmAlt(si,ii,ai){ const alts=rDraft.sections[si].items[ii].alts; alts.splice(ai,1); if(!alts.length){ alts.push({parts:[blankPart()]}); } secRerender(); }
function saveRecipe(){
  const name=val("r_name").trim(); if(!name) return toast("Name required");
  const sections=rDraft.sections.map(sec=>({
    title:(sec.title||"").trim(),
    items:(sec.items||[]).map(it=>({optional:!!it.optional,noNut:!!it.noNut,alts:(it.alts||[]).map(a=>({parts:(a.parts||[]).filter(p=>p.name&&p.name.trim()).map(p=>({name:p.name.trim(),amount:(p.amount||"").trim(),prep:(p.prep||"").trim(),note:(p.note||"").trim()}))})).filter(a=>a.parts.length)})).filter(it=>it.alts.length)
  })).filter(sec=>sec.items.length);
  if(!sections.length) sections.push({title:"",items:[]});
  const sources=[...document.querySelectorAll("#srcList .src-in")].map(el=>el.value.trim()).filter(Boolean);
  const o={name, category:val("r_cat"), servings:val("r_serv"), instructions:val("r_instr").trim(), notes:val("r_notes").trim(), sections};
  if(sources.length) o.sources=sources;
  if(rDraft.id){ const t=DB.recipes.find(x=>x.id===rDraft.id); Object.assign(t,o); if(!sources.length) delete t.sources; delete t.source; } else { o.id=uid(); DB.recipes.push(o); }
  savedMsg="Saved"; save(); closeSheet(); render();
}
function del(kind,id){ const arr=DB[kind]; const it=arr.find(x=>x.id===id); if(!it) return; confirmDialog("Delete \u201c"+(it.name||"this")+"\u201d?","Delete",function(){ DB[kind]=DB[kind].filter(x=>x.id!==id); save(); closeSheet(); render(); toast("Deleted"); }); }

function F(label,id,v,type){ return `<div class="field"><label for="${id}">${label}</label><input id="${id}" type="${type||'text'}" value="${esc(v)}"></div>`; }
function Fdate(label,id,v){ return `<div class="field"><label for="${id}">${label}</label><input id="${id}" type="date" value="${esc(v)}"></div>`; }
function Ftext(label,id,v){ return `<div class="field"><label for="${id}">${label}</label><textarea id="${id}">${esc(v)}</textarea></div>`; }
function Fsel(label,id,opts,cur){ return `<div class="field"><label for="${id}">${label}</label><select class="chevsel" id="${id}">${opts.map(o=>`<option value="${esc(o)}" ${o===cur?"selected":""}>${o?esc(o):"None"}</option>`).join("")}</select></div>`; }
function saveRow(fn){ window.__save=fn; return `<div class="btnrow"><button class="btn ghost" onclick="closeSheet()">Cancel</button><button class="btn primary" onclick="window.__save()">Save</button></div>`; }
function val(id){ const el=document.getElementById(id); return el?el.value:""; }
function today(){ return isoOf(new Date()); }   // local date (not UTC)

/* ============================ SHEET / TOAST / MENU ============================ */
let sheetGuard=null;
let sheetSnap=null;
function sheetState(){ return JSON.stringify([...$("#sheet").querySelectorAll("input,select,textarea")].map(e=>e.type==="checkbox"?e.checked:e.value)); }
function openSheet(html,guard,opts){ opts=opts||{};
  const wasOpen=$("#scrim").classList.contains("show"), old=$("#sheet .sheet-scroll"), top=(opts.keepScroll&&wasOpen&&old)?old.scrollTop:0;
  sheetGuard=guard||null; $("#sheet").innerHTML='<div class="sheet-scroll">'+html+'</div>'; enhanceSelects($("#sheet")); enhanceDates($("#sheet")); $("#scrim").classList.add("show");
  if(top) $("#sheet .sheet-scroll").scrollTop=top;
  sheetSnap=(guard&&!opts.alwaysAsk)?sheetState():null; }
function closeSheet(){ sheetGuard=null; sheetSnap=null; $("#scrim").classList.remove("show"); setTimeout(refreshIfStale,0); }
function leaveSheet(){ if(sheetGuard && (sheetSnap===null || sheetState()!==sheetSnap)) askSave(); else closeSheet(); }
function confirmDialog(msg,yesLabel,onYes){
  const box=$("#confirmBox");
  box.innerHTML='<div class="cfmsg"></div><div class="btnrow"><button class="btn ghost" id="cfno">Cancel</button><button class="btn danger" id="cfyes"></button></div>';
  box.querySelector(".cfmsg").textContent=msg;
  const y=box.querySelector("#cfyes"); y.textContent=yesLabel||"Delete"; y.onclick=function(){ closeConfirm(); onYes(); };
  box.querySelector("#cfno").onclick=closeConfirm;
  $("#confirm").classList.add("show");
}
function closeConfirm(){ $("#confirm").classList.remove("show"); setTimeout(refreshIfStale,0); }
function askSave(){
  const box=$("#confirmBox");
  box.innerHTML='<div class="cfmsg">Save your changes?</div><div class="btnrow cfsave3"><button class="btn ghost" id="cfkeep">Keep editing</button><button class="btn danger" id="cfdiscard">Discard</button><button class="btn primary" id="cfsave">Save</button></div>';
  box.querySelector("#cfkeep").onclick=closeConfirm;
  box.querySelector("#cfdiscard").onclick=function(){ closeConfirm(); sheetGuard=null; closeSheet(); };
  box.querySelector("#cfsave").onclick=function(){ const g=sheetGuard; closeConfirm(); if(g) g(); };
  $("#confirm").classList.add("show");
}
$("#scrim").onclick=e=>{ if(e.target.id==="scrim") leaveSheet(); };
$("#confirm").onclick=e=>{ if(e.target.id==="confirm") closeConfirm(); };
document.addEventListener("keydown",e=>{
  /* Enter or Space opens a clickable card, like a button. */
  if((e.key==="Enter"||e.key===" ") && e.target.matches && e.target.matches('[role="button"]:not(button)')){ e.preventDefault(); e.target.click(); return; }
  if(e.key!=="Escape"||e.defaultPrevented) return;   // dropdown/calendar handle their own Escape first
  if($("#menu").classList.contains("show")){ showMenu(false); $("#menuBtn").focus(); return; }
  if($("#confirm").classList.contains("show")){ closeConfirm(); return; }
  if($("#scrim").classList.contains("show")) leaveSheet(); });
let toastT;
function toast(m){ const t=$("#toast"); t.textContent=m; t.classList.add("show"); clearTimeout(toastT); toastT=setTimeout(hideToast,1900); }
function hideToast(){ $("#toast").classList.remove("show"); }

$("#fab").onclick=()=>{ if(TAB==="prepped")editPrep(null); else if(TAB==="inventory")editInv(null); else if(TAB==="recipes")editRecipe(null); };

function showMenu(on){ $("#menu").classList.toggle("show",on); $("#menuBtn").setAttribute("aria-expanded",on?"true":"false"); }
$("#menuBtn").onclick=e=>{ e.stopPropagation(); showMenu(!$("#menu").classList.contains("show")); };
document.body.onclick=()=>showMenu(false);
$("#menu").onclick=e=>{ e.stopPropagation(); const a=e.target.dataset.act; if(!a)return; showMenu(false);
  if(a==="export")doExport(); if(a==="exporttxt")doExportTxt(); if(a==="import")$("#fileInput").click(); if(a==="about")showAbout(); };
function clickDownload(a,url){ a.style.display="none"; document.body.appendChild(a); a.click(); setTimeout(function(){ a.remove(); URL.revokeObjectURL(url); },4000); }
function doExport(){ const blob=new Blob([JSON.stringify(DB,null,2)],{type:"application/json"});
  const url=URL.createObjectURL(blob), a=document.createElement("a");
  a.href=url; a.download="minkitchen-data-"+today()+".json"; clickDownload(a,url); toast("Exported \u2014 save it to Google Drive"); }
function doExportTxt(){
  const L=[], line=x=>L.push(x); const by=(a,b)=>((a.name||"").toLowerCase()<(b.name||"").toLowerCase()?-1:1);
  line("MINKITCHEN"); line("saved "+fmtDate(today())); line("");
  line("PREPPED FOOD ("+DB.prepped.length+")"); line("-------------------------");
  DB.prepped.slice().sort(by).forEach(p=>{ line("- "+p.name+"  \u2014  "+fmtQty(p.servings)+" servings"+(p.category?", "+p.category:"")+(p.location?", "+p.location:"")+(p.dateMade?", made "+fmtDate(p.dateMade):"")+(p.bestBy?", best by "+fmtDate(p.bestBy):"")); if(p.notes) line("    note: "+p.notes); });
  line(""); line("INVENTORY ("+DB.inventory.length+")"); line("-------------------------");
  DB.inventory.slice().sort(by).forEach(i=>{ line("- "+i.name+"  \u2014  "+fmtQty(i.qty)+" "+(i.unit||"")+(i.category?"  ["+i.category+"]":"")+(i.location?" \u00b7 "+i.location:"")+(i.dateIn?" \u00b7 bought "+fmtDate(i.dateIn):"")+(i.bestBy?" \u00b7 best by "+fmtDate(i.bestBy):"")); if(i.notes) line("    note: "+i.notes); });
  line(""); line("RECIPES ("+DB.recipes.length+")"); line("-------------------------");
  DB.recipes.slice().sort(by).forEach(r=>{ line(""); line(r.name.toUpperCase()+(r.category?"   ("+r.category+")":"")+(r.servings?"   \u00b7 "+servStr(r.servings):"")); const _es=recipeSources(r); if(_es.length) line("  source: "+_es.join("  |  "));
    (r.sections||[]).forEach(sec=>{ if(sec.title) line("  ["+sec.title+"]"); (sec.items||[]).forEach(it=>{ const lbl=(it.alts||[]).map(a=>(a.parts||[]).map(p=>p.name+(p.amount?" ("+p.amount+")":"")+(p.prep?", "+p.prep:"")+(p.note?" [note: "+p.note+"]":"")).join(" + ")).join("  OR  "); line("  - "+lbl+(it.optional?"  (optional)":"")); }); });
    if(r.instructions){ line("  Instructions:"); r.instructions.split(/\n/).forEach(t=>line("    "+t)); }
    if(r.notes) line("  Notes: "+r.notes);
  });
  const blob=new Blob([L.join("\n")],{type:"text/plain"}), url=URL.createObjectURL(blob), a=document.createElement("a");
  a.href=url; a.download="minkitchen-"+today()+".txt"; clickDownload(a,url); toast("Readable list downloaded"); }
$("#fileInput").onchange=e=>{ const f=e.target.files[0]; if(!f)return; const rd=new FileReader();
  rd.onload=()=>{ try{ const d=JSON.parse(rd.result);
    if(!d.prepped||!d.inventory||!d.recipes) throw 0;
    if(!Array.isArray(d.prepped)||!Array.isArray(d.inventory)||!Array.isArray(d.recipes)) throw 0;
    confirmDialog("Replace ALL current data with this backup file?","Replace",function(){ DB=d; ensureIds(); save(); render(); toast("Data imported"); });
  }catch(err){ toast("That file didn't look right"); } };
  rd.readAsText(f); e.target.value=""; };
function showAbout(){ openSheet(`<h3>About &amp; sync</h3>
  <div class="rd-steps">Your data is saved in <b>kitchen_data.json</b>, next to <b>MinKitchen.pyw</b> on your PC. Your phone and PC both use that file, so they always match.

<b>Phone:</b> with MinKitchen open on the PC, open <code id="phoneUrl">\u2026</code> on the phone (same WiFi).<span id="pairLine"></span>

MinKitchen stops by itself a few seconds after you close it everywhere.

Use <b>Export my data</b> now and then to keep a spare copy.</div>
  <div class="btnrow"><button class="btn primary" onclick="closeSheet()">Got it</button></div>`);
  fetch("phone",{cache:"no-store"}).then(r=>r.json()).then(d=>{ const c=$("#phoneUrl"), pl=$("#pairLine"); if(c&&d.url) c.textContent=d.url;
    if(pl && "code" in d) pl.innerHTML = d.code ? ` The first time, enter this code: <code>${esc(d.code)}</code>` : ` Too many wrong codes were entered. Close MinKitchen and open it again for a new code.`; }).catch(()=>{}); }

/* ---- instruction timers ---- */
function parseTimers(txt){
  return txt.replace(/(\d+(?:\.\d+)?)(?:\s*[\u2013-]\s*\d+(?:\.\d+)?)?\s*(hours?|hrs?|hr|minutes?|mins?|min|seconds?|secs?|sec)\b/gi,
    function(m,n1,unit){ const n=parseFloat(n1); const u=unit.toLowerCase(); let sec = u[0]==="h"?n*3600 : u[0]==="m"?n*60 : n; sec=Math.round(sec);
      const label=m.replace(/['"\\]/g,"");
      return '<span class="timer" onclick="startTimer('+sec+',\''+label+'\')">'+m+'</span>'; });
}
let TMR={end:0,remain:0,total:0,iv:null,label:"",paused:false,done:false};
let _ac=null, _wake=null;
function primeAudio(){ try{ const AC=window.AudioContext||window.webkitAudioContext; if(!AC) return; if(!_ac) _ac=new AC(); if(_ac.state==="suspended") _ac.resume(); }catch(e){} }
async function acquireWake(){ try{ if("wakeLock" in navigator && !_wake){ _wake=await navigator.wakeLock.request("screen"); if(_wake&&_wake.addEventListener) _wake.addEventListener("release",function(){ _wake=null; }); } }catch(e){} }
function releaseWake(){ try{ if(_wake){ _wake.release(); _wake=null; } }catch(e){} }
function fmtClock(s){ s=Math.max(0,Math.round(s)); const h=Math.floor(s/3600), m=Math.floor((s%3600)/60), ss=s%60, p=n=>(n<10?"0":"")+n; return h>0?(h+":"+p(m)+":"+p(ss)):(m+":"+p(ss)); }
function srAnnounce(msg){ let el=document.getElementById("srLive"); if(!el){ el=document.createElement("div"); el.id="srLive"; el.className="sr-only"; el.setAttribute("aria-live","assertive"); el.setAttribute("aria-atomic","true"); document.body.appendChild(el); } el.textContent=""; setTimeout(function(){ el.textContent=msg; },30); }
function startTimer(sec,label){ if(!sec||sec<=0) return; clearInterval(TMR.iv);
  primeAudio();                                            // unlock audio during the start tap so the alarm can sound later
  TMR={total:sec, end:Date.now()+sec*1000, remain:sec, label:label||"Timer", paused:false, done:false, iv:null};
  TMR.iv=setInterval(tick,250); acquireWake(); renderTimer(); srAnnounce((label||"Timer")+" started, "+fmtClock(sec));
}
function tick(){ if(!TMR.total||TMR.paused) return;
  const left=(TMR.end-Date.now())/1000;                    // always from the real clock -> immune to background throttling
  TMR.remain=Math.max(0,Math.round(left));
  if(left<=0 && !TMR.done){ TMR.done=true; clearInterval(TMR.iv); TMR.iv=null; beep(); releaseWake(); srAnnounce("Time\u2019s up \u2014 "+TMR.label); }
  renderTimer();
}
function pauseTimer(){ if(TMR.done) return;
  if(TMR.paused){ TMR.end=Date.now()+TMR.remain*1000; TMR.paused=false; acquireWake(); }
  else { TMR.remain=Math.max(0,Math.round((TMR.end-Date.now())/1000)); TMR.paused=true; releaseWake(); }
  renderTimer();
}
function stopTimer(){ clearInterval(TMR.iv); releaseWake(); TMR={end:0,remain:0,total:0,iv:null,label:"",paused:false,done:false}; renderTimer(); }
function renderTimer(){ const b=$("#timerBar"); if(!b) return;
  document.body.classList.toggle("timer-on", !!TMR.total);
  if(!TMR.total){ b.className=""; b.innerHTML=""; b.removeAttribute("role"); b.removeAttribute("aria-label"); return; }
  b.setAttribute("role","timer"); b.setAttribute("aria-label",TMR.label);
  b.className="show"+(TMR.done?" done":"");
  b.innerHTML='<span class="tlabel">'+esc(TMR.label)+'</span><span class="tclock">'+(TMR.done?"Time\u2019s up!":fmtClock(TMR.remain))+'</span>'
    +(TMR.done?'<button type="button" class="tbtn" id="tdismiss" aria-label="Dismiss timer">Dismiss</button>':'<button type="button" class="tbtn" id="tpause">'+(TMR.paused?"Resume":"Pause")+'</button><button type="button" class="tbtn" id="tstop" aria-label="Stop timer">Stop</button>');
  const p=b.querySelector("#tpause"); if(p) p.onclick=pauseTimer;
  const st=b.querySelector("#tstop"); if(st) st.onclick=stopTimer;
  const d=b.querySelector("#tdismiss"); if(d) d.onclick=stopTimer;
}
function beep(){ try{ primeAudio(); const ac=_ac; if(!ac) return; let t=ac.currentTime;
  for(let k=0;k<3;k++){ const o=ac.createOscillator(),g=ac.createGain(); o.type="sine"; o.frequency.value=880; o.connect(g); g.connect(ac.destination);
    g.gain.setValueAtTime(0.0001,t); g.gain.exponentialRampToValueAtTime(0.28,t+0.02); g.gain.exponentialRampToValueAtTime(0.0001,t+0.35); o.start(t); o.stop(t+0.37); t+=0.5; } }catch(e){} }
document.addEventListener("visibilitychange", function(){ if(!document.hidden && TMR.total && !TMR.done && !TMR.paused){ tick(); acquireWake(); } });
/* ---- custom dropdown: enhance native <select.chevsel> with a styled control ---- */
function enhanceSelects(root){
  closeCsel();
  (root||document).querySelectorAll("select.chevsel:not([data-enh])").forEach(function(sel){
    sel.dataset.enh="1";
    const btn=document.createElement("button"); btn.type="button"; btn.className=sel.className+" csel";
    btn.setAttribute("aria-haspopup","listbox"); btn.setAttribute("aria-expanded","false");
    const lab=document.createElement("span"); lab.className="csel-lab"; btn.appendChild(lab);
    const setLabel=function(){ const o=sel.options[sel.selectedIndex]; lab.textContent=o?o.text:""; };
    setLabel(); sel.__setLabel=setLabel; sel.addEventListener("change", setLabel);
    btn.addEventListener("click", function(e){ e.preventDefault(); e.stopPropagation(); openCsel(sel, btn); });
    btn.addEventListener("keydown", function(e){ if(_cselActive&&_cselActive.btn===btn) return; const k=e.key, pr=k&&k.length===1&&/\S/.test(k); if(k==="ArrowDown"||k==="ArrowUp"||k==="Home"||k==="End"||pr){ e.preventDefault(); openCsel(sel,btn); if(pr||k==="Home"||k==="End") _cselKey(e); } });
    linkLabel(sel, btn, lab);
    sel.style.display="none"; sel.parentNode.insertBefore(btn, sel);
  });
}
/* The field's label now names the styled button (and says its current value). */
function linkLabel(field, btn, lab){ const lbl=field.id && document.querySelector('label[for="'+field.id+'"]'); if(!lbl) return;
  if(!lbl.id) lbl.id=field.id+"_lbl"; lab.id=field.id+"_val"; btn.id=field.id+"_btn"; btn.setAttribute("aria-labelledby",lbl.id+" "+lab.id); lbl.htmlFor=btn.id; }
let _cselActive=null;
function _cselHi(i){ if(!_cselActive) return; const A=_cselActive; A.opts.forEach((o,j)=>o.classList.toggle("hl",j===i)); A.hi=i; const el=A.opts[i]; if(el&&el.scrollIntoView) el.scrollIntoView({block:"nearest"}); }
function chooseCsel(i){ if(!_cselActive) return; const sel=_cselActive.sel, b=_cselActive.btn; if(sel.selectedIndex!==i){ sel.selectedIndex=i; sel.dispatchEvent(new Event("change",{bubbles:true})); } if(sel.__setLabel) sel.__setLabel(); closeCsel(); if(b&&b.focus) b.focus(); }
function openCsel(sel, btn){
  if(_cselActive && _cselActive.btn===btn){ closeCsel(); return; }
  closeCsel();
  const pop=document.createElement("div"); pop.className="cselpop"; pop.setAttribute("role","listbox"); const opts=[];
  Array.from(sel.options).forEach(function(o,i){
    const it=document.createElement("div"); it.className="cselopt"+(i===sel.selectedIndex?" sel":""); it.textContent=o.text;
    it.setAttribute("role","option"); it.setAttribute("aria-selected", i===sel.selectedIndex?"true":"false");
    it.addEventListener("click", function(e){ e.stopPropagation(); chooseCsel(i); });
    it.addEventListener("mousemove", function(){ if(_cselActive && _cselActive.hi!==i) _cselHi(i); });
    pop.appendChild(it); opts.push(it);
  });
  document.body.appendChild(pop);
  const r=btn.getBoundingClientRect();
  pop.style.minWidth=r.width+"px";
  const pw=pop.offsetWidth;
  pop.style.left=Math.max(8, Math.min(r.left, window.innerWidth-pw-8))+"px";
  pop.style.top=(r.bottom+4)+"px";
  const ph=pop.offsetHeight;
  if(r.bottom+4+ph > window.innerHeight-8 && r.top-4-ph > 8) pop.style.top=(r.top-4-ph)+"px";
  btn.setAttribute("aria-expanded","true");
  _cselActive={pop:pop, btn:btn, sel:sel, opts:opts, hi:-1, buf:"", bufT:null};
  _cselHi(sel.selectedIndex>=0?sel.selectedIndex:0);
  setTimeout(function(){ document.addEventListener("mousedown",_cselOutside,true); document.addEventListener("touchstart",_cselOutside,true); document.addEventListener("keydown",_cselKey,true); },0);
}
function _cselKey(e){
  if(!_cselActive) return; const A=_cselActive, n=A.opts.length, k=e.key;
  if(k==="Escape"){ e.preventDefault(); closeCsel(); A.btn&&A.btn.focus&&A.btn.focus(); return; }
  if(k==="ArrowDown"){ e.preventDefault(); _cselHi(((A.hi<0?-1:A.hi)+1)%n); return; }
  if(k==="ArrowUp"){ e.preventDefault(); _cselHi(((A.hi<0?0:A.hi)-1+n)%n); return; }
  if(k==="Home"){ e.preventDefault(); _cselHi(0); return; }
  if(k==="End"){ e.preventDefault(); _cselHi(n-1); return; }
  if(k==="Enter"||k==="Tab"){ e.preventDefault(); if(A.hi>=0) chooseCsel(A.hi); return; }
  if(k && k.length===1 && /\S/.test(k)){                    // type-to-jump (like a native dropdown)
    e.preventDefault();
    clearTimeout(A.bufT); A.buf+=k.toLowerCase(); A.bufT=setTimeout(function(){ if(_cselActive) _cselActive.buf=""; },800);
    const single=A.buf.length===1; let match=-1;
    for(let step=0; step<n; step++){ const idx=single?((A.hi+1+step)%n):step; if((A.sel.options[idx].text||"").toLowerCase().startsWith(A.buf)){ match=idx; break; } }
    if(match<0 && single){ for(let idx=0; idx<n; idx++){ if((A.sel.options[idx].text||"").toLowerCase().startsWith(A.buf)){ match=idx; break; } } }
    if(match>=0) _cselHi(match);
  }
}
function _cselOutside(e){ if(_cselActive && !_cselActive.pop.contains(e.target) && !_cselActive.btn.contains(e.target)) closeCsel(); }
function closeCsel(){ if(_cselActive){ clearTimeout(_cselActive.bufT); if(_cselActive.btn) _cselActive.btn.setAttribute("aria-expanded","false"); _cselActive.pop.remove(); _cselActive=null; document.removeEventListener("mousedown",_cselOutside,true); document.removeEventListener("touchstart",_cselOutside,true); document.removeEventListener("keydown",_cselKey,true); } }
window.addEventListener("scroll", function(e){ if(_cselActive && e.target===_cselActive.pop) return; closeCsel(); }, true);
window.addEventListener("resize", closeCsel);
/* ---- custom calendar: enhance native date inputs with a styled picker ---- */
const MONTHS=["January","February","March","April","May","June","July","August","September","October","November","December"];
const CAL_ICON='<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/></svg>';
function isoOf(d){ return d.getFullYear()+"-"+String(d.getMonth()+1).padStart(2,"0")+"-"+String(d.getDate()).padStart(2,"0"); }
function enhanceDates(root){
  closeCal();
  (root||document).querySelectorAll('input[type="date"]:not([data-enh])').forEach(function(inp){
    inp.dataset.enh="1";
    const btn=document.createElement("button"); btn.type="button"; btn.className="cdate";
    const lab=document.createElement("span"); lab.className="cdate-lab"; btn.appendChild(lab);
    const ic=document.createElement("span"); ic.className="cdate-ic"; ic.innerHTML=CAL_ICON; btn.appendChild(ic);
    const setLabel=function(){ const has=!!inp.value; lab.textContent=has?fmtDate(inp.value):"Pick a date"; lab.classList.toggle("ph",!has); };
    setLabel(); inp.__setLabel=setLabel; inp.addEventListener("change", setLabel);
    btn.setAttribute("aria-haspopup","dialog"); btn.setAttribute("aria-expanded","false");
    btn.addEventListener("click", function(e){ e.preventDefault(); e.stopPropagation(); openCal(inp, btn); });
    btn.addEventListener("keydown", function(e){ if(_calActive&&_calActive.inp===inp) return; if(e.key==="ArrowDown"||e.key==="ArrowUp"||e.key==="Enter"||e.key===" "){ e.preventDefault(); openCal(inp,btn); } });
    linkLabel(inp, btn, lab);
    inp.style.display="none"; inp.parentNode.insertBefore(btn, inp);
  });
}
let _calActive=null;
function openCal(inp, btn){
  if(_calActive && _calActive.inp===inp){ closeCal(); return; }
  closeCal();
  const base=inp.value?new Date(inp.value+"T00:00:00"):new Date();
  let vy=base.getFullYear(), vm=base.getMonth(), view="day", ydec=vy-(vy%12);
  let fISO=isoOf(base), fMon=vm, fYear=vy;                       // keyboard focus per view
  const MON3=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
  const now=new Date(), tY=now.getFullYear(), tM=now.getMonth(), tISO=isoOf(now);
  const pop=document.createElement("div"); pop.className="calpop"; pop.setAttribute("role","dialog");
  function place(){ const r=btn.getBoundingClientRect(), w=284; pop.style.width=w+"px"; pop.style.left=Math.max(8,Math.min(r.left,window.innerWidth-w-8))+"px"; pop.style.top=(r.bottom+4)+"px"; const ph=pop.offsetHeight; if(r.bottom+4+ph>window.innerHeight-8 && r.top-4-ph>8) pop.style.top=(r.top-4-ph)+"px"; }
  function head(title){ return '<div class="calhead"><button type="button" class="calnav" data-nav="-1" title="Previous">‹</button>'+title+'<button type="button" class="calnav" data-nav="1" title="Next">›</button></div>'; }
  function drawDays(){
    const s2=new Date(vy,vm,1).getDay(), dim=new Date(vy,vm+1,0).getDate();
    let h=head('<button type="button" class="caltitle" data-view="month" title="Pick month / year">'+MONTHS[vm]+' '+vy+'</button>');
    h+='<div class="calgrid caldow">'+["S","M","T","W","T","F","S"].map(function(d){return '<div class="caldow-c">'+d+'</div>';}).join("")+'</div><div class="calgrid">';
    for(let d=1;d<=dim;d++){ const iso=isoOf(new Date(vy,vm,d)); const st=(d===1&&s2>0)?' style="grid-column:'+(s2+1)+'"':''; h+='<div class="calcell'+(inp.value===iso?' sel':'')+(iso===tISO?' today':'')+(iso===fISO?' hl':'')+'" data-iso="'+iso+'"'+st+'>'+d+'</div>'; }
    h+='</div><div class="calfoot"><button type="button" class="linkbtn" data-act="clear">Clear</button><button type="button" class="linkbtn" data-act="today">Today</button></div>';
    return h;
  }
  function drawMonths(){
    let h=head('<button type="button" class="caltitle" data-view="year" title="Pick year">'+vy+'</button>');
    h+='<div class="calgrid3">';
    for(let m=0;m<12;m++){ h+='<div class="calbig'+(m===vm?' sel':'')+((vy===tY&&m===tM)?' today':'')+(m===fMon?' hl':'')+'" data-month="'+m+'">'+MON3[m]+'</div>'; }
    return h+'</div>';
  }
  function drawYears(){
    let h=head('<div class="caltitle caltitle-static">'+ydec+' – '+(ydec+11)+'</div>');
    h+='<div class="calgrid3">';
    for(let i=0;i<12;i++){ const y=ydec+i; h+='<div class="calbig'+(y===vy?' sel':'')+((y===tY)?' today':'')+(y===fYear?' hl':'')+'" data-year="'+y+'">'+y+'</div>'; }
    return h+'</div>';
  }
  function draw(){ pop.innerHTML = view==="day"?drawDays() : view==="month"?drawMonths() : drawYears(); const el=pop.querySelector(".hl"); if(el&&el.scrollIntoView) el.scrollIntoView({block:"nearest"}); }
  function commit(){ inp.dispatchEvent(new Event("change",{bubbles:true})); if(inp.__setLabel) inp.__setLabel(); closeCal(); if(btn&&btn.focus) btn.focus(); }
  function onKey(e){
    if(!_calActive) return; const k=e.key;
    if(k==="Escape"){ e.preventDefault(); closeCal(); if(btn&&btn.focus) btn.focus(); return; }
    if(view==="day"){
      let d=new Date(fISO+"T00:00:00"), handled=true;
      if(k==="ArrowLeft") d.setDate(d.getDate()-1);
      else if(k==="ArrowRight") d.setDate(d.getDate()+1);
      else if(k==="ArrowUp") d.setDate(d.getDate()-7);
      else if(k==="ArrowDown") d.setDate(d.getDate()+7);
      else if(k==="PageUp") d.setMonth(d.getMonth()-1);
      else if(k==="PageDown") d.setMonth(d.getMonth()+1);
      else if(k==="Home") d=new Date(d.getFullYear(), d.getMonth(), 1);
      else if(k==="End") d=new Date(d.getFullYear(), d.getMonth()+1, 0);
      else if(k==="Enter"||k===" "){ e.preventDefault(); inp.value=fISO; commit(); return; }
      else handled=false;
      if(handled){ e.preventDefault(); fISO=isoOf(d); vy=d.getFullYear(); vm=d.getMonth(); draw(); place(); }
      return;
    }
    if(view==="month"){
      let handled=true;
      if(k==="ArrowLeft") fMon=(fMon+11)%12;
      else if(k==="ArrowRight") fMon=(fMon+1)%12;
      else if(k==="ArrowUp") fMon=(fMon+9)%12;
      else if(k==="ArrowDown") fMon=(fMon+3)%12;
      else if(k==="Enter"||k===" "){ e.preventDefault(); vm=fMon; const dim=new Date(vy,vm+1,0).getDate(); fISO=isoOf(new Date(vy,vm,Math.min(new Date(fISO+"T00:00:00").getDate(),dim))); view="day"; draw(); place(); return; }
      else handled=false;
      if(handled){ e.preventDefault(); draw(); place(); }
      return;
    }
    let handled=true;
    if(k==="ArrowLeft") fYear--;
    else if(k==="ArrowRight") fYear++;
    else if(k==="ArrowUp") fYear-=3;
    else if(k==="ArrowDown") fYear+=3;
    else if(k==="Enter"||k===" "){ e.preventDefault(); vy=fYear; fMon=vm; view="month"; ydec=vy-(vy%12); draw(); place(); return; }
    else handled=false;
    if(handled){ e.preventDefault(); if(fYear<ydec||fYear>ydec+11) ydec=fYear-(fYear%12); draw(); place(); }
  }
  draw(); document.body.appendChild(pop); place();
  btn.setAttribute("aria-expanded","true");
  pop.addEventListener("click", function(e){
    const nav=e.target.closest(".calnav");
    if(nav){ const d=parseInt(nav.dataset.nav,10);
      if(view==="day"){ vm+=d; if(vm<0){vm=11;vy--;} if(vm>11){vm=0;vy++;} const dim=new Date(vy,vm+1,0).getDate(); fISO=isoOf(new Date(vy,vm,Math.min(new Date(fISO+"T00:00:00").getDate(),dim))); }
      else if(view==="month"){ vy+=d; }
      else { ydec+=d*12; }
      draw(); place(); return; }
    const vv=e.target.closest("[data-view]");
    if(vv){ if(vv.dataset.view==="month"){ view="month"; fMon=vm; } else { view="year"; fYear=vy; ydec=vy-(vy%12); } draw(); place(); return; }
    const mm=e.target.closest("[data-month]"); if(mm){ vm=parseInt(mm.dataset.month,10); view="day"; draw(); place(); return; }
    const yy=e.target.closest("[data-year]"); if(yy){ vy=parseInt(yy.dataset.year,10); view="month"; fMon=vm; draw(); place(); return; }
    const act=e.target.closest("[data-act]"); if(act){ inp.value=(act.dataset.act==="today")?isoOf(new Date()):""; commit(); return; }
    const cell=e.target.closest(".calcell[data-iso]"); if(cell){ inp.value=cell.dataset.iso; commit(); }
  });
  _calActive={pop:pop, inp:inp, btn:btn, onKey:onKey};
  setTimeout(function(){ document.addEventListener("mousedown",_calOutside,true); document.addEventListener("touchstart",_calOutside,true); document.addEventListener("keydown",onKey,true); },0);
}
function _calOutside(e){ if(_calActive && !_calActive.pop.contains(e.target) && !_calActive.btn.contains(e.target)) closeCal(); }
function closeCal(){ if(_calActive){ const b=_calActive.btn; if(b) b.setAttribute("aria-expanded","false"); if(_calActive.onKey) document.removeEventListener("keydown",_calActive.onKey,true); _calActive.pop.remove(); _calActive=null; document.removeEventListener("mousedown",_calOutside,true); document.removeEventListener("touchstart",_calOutside,true); } }
window.addEventListener("scroll", function(e){ if(_calActive && e.target===_calActive.pop) return; closeCal(); }, true);
window.addEventListener("resize", closeCal);
/* ---- remember the app window's size and position (PC app window only) ----
   Chrome doesn't reliably remember an app window's size, so the app does. It only runs in
   the app-style window on a computer: a phone (touch screen) or a normal tab is skipped. */
(function rememberAppWindow(){
  if(!window.matchMedia || !matchMedia("(display-mode: standalone)").matches || !matchMedia("(pointer: fine)").matches) return;
  const KEY="mindys-kitchen-window";
  try{
    const saved=JSON.parse(localStorage.getItem(KEY)||"null");
    if(saved && !sessionStorage.getItem(KEY)){
      const s=window.screen, left=s.availLeft||0, top=s.availTop||0;
      const onScreen = saved.x+saved.w>left+100 && saved.x<left+s.availWidth-100 && saved.y>=top-20 && saved.y<top+s.availHeight-100;
      window.resizeTo(saved.w,saved.h);
      if(onScreen) window.moveTo(saved.x,saved.y);
    }
    sessionStorage.setItem(KEY,"1");
  }catch(e){}
  let last="";
  function remember(){
    const box={x:window.screenX,y:window.screenY,w:window.outerWidth,h:window.outerHeight}, text=JSON.stringify(box);
    if(text===last || box.w<200 || box.h<200) return;
    last=text; try{ localStorage.setItem(KEY,text); }catch(e){}
  }
  window.addEventListener("resize",remember); window.addEventListener("pagehide",remember);
  setInterval(remember,1000);   // moving a window fires no event
})();
boot();

</script>
</body>
</html>
'''

# Shown to a phone (or any other device) the first time it opens MinKitchen.
PAIR_HTML = r'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="theme-color" content="#dcc9f4">
<title>MinKitchen</title>
<style>
  html{min-height:100%;background:linear-gradient(165deg,#d8eef4 0%,#e6e1fb 46%,#fbe2f0 100%) fixed}
  body{margin:0;min-height:100vh;display:grid;place-items:center;padding:20px;box-sizing:border-box;color:#241f19;
    font:600 16px/1.5 'Nunito','Segoe UI',Roboto,Helvetica,Arial,sans-serif}
  form{background:#fff;border:1px solid #241f19;border-radius:18px;box-shadow:2px 2px 0 #241f19;padding:22px;max-width:340px;width:100%;text-align:center}
  h1{font-size:21px;margin:0 0 6px}
  p{color:#5f5648;margin:0 0 16px;font-size:15px}
  input{width:100%;box-sizing:border-box;font-family:inherit;font-weight:800;font-size:28px;line-height:1;letter-spacing:8px;text-align:center;padding:12px;border:1px solid #241f19;border-radius:12px;color:#241f19}
  input:focus{outline:none;border-color:#6c6cf2;box-shadow:0 0 0 3px #e5e5fd}
  button{margin-top:14px;width:100%;padding:12px;font-family:inherit;font-weight:800;font-size:16px;background:#c2e85c;color:#241f19;border:1px solid #241f19;border-radius:12px;box-shadow:1.5px 1.5px 0 #241f19;cursor:pointer}
  #msg{min-height:22px;margin:12px 0 0;color:#b02a56;font-size:14px}
</style>
</head>
<body>
<form id="f">
  <h1>MinKitchen</h1>
  <p>Enter the code shown on your PC under <b>&#8942;</b> &rsaquo; <b>About &amp; sync</b>.</p>
  <label for="code" style="position:absolute;left:-9999px">Code</label>
  <input id="code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" pattern="[0-9]*" required autofocus>
  <button>Connect</button>
  <p id="msg" role="alert"></p>
</form>
<script>
document.getElementById("f").onsubmit=async function(e){
  e.preventDefault();
  const msg=document.getElementById("msg"), inp=document.getElementById("code");
  msg.textContent="";
  try{
    const r=await fetch("pair",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({code:inp.value})});
    if(r.ok){ location.replace("./"); return; }
    const d=await r.json().catch(()=>({}));
    msg.textContent=d.locked?"Too many wrong codes. Close MinKitchen on the PC, open it again, and use the new code.":"That code didn’t match.";
    inp.select();
  }catch(err){ msg.textContent="Can’t reach the PC. Is MinKitchen open there?"; }
};
</script>
</body>
</html>
'''

# ---------------------------------------------------------------- installing on the phone ----
# What Chrome needs to install MinKitchen as an app (its own window, no address bar).
MANIFEST = json.dumps({
    "name": "MinKitchen", "short_name": "MinKitchen", "id": "./", "start_url": "./", "scope": "./",
    "display": "standalone", "background_color": "#e6e1fb", "theme_color": "#dcc9f4",
    "icons": [
        {"src": "icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": "icon-maskable.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ],
})

# Shows a friendly page instead of Chrome's error page when the PC isn't running MinKitchen.
SERVICE_WORKER = r'''
const OFFLINE = `<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0"><meta name="theme-color" content="#dcc9f4"><title>MinKitchen</title>
<style>html{min-height:100%;background:linear-gradient(165deg,#d8eef4 0%,#e6e1fb 46%,#fbe2f0 100%) fixed}
body{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;box-sizing:border-box;text-align:center;color:#241f19;font:600 16px/1.5 "Nunito","Segoe UI",Roboto,Helvetica,Arial,sans-serif}
h1{font-size:20px;margin:0 0 8px}p{color:#5f5648;margin:0 0 18px}
button{font:inherit;font-weight:800;padding:12px 28px;background:#c2e85c;color:#241f19;border:1px solid #241f19;border-radius:12px;box-shadow:1.5px 1.5px 0 #241f19}</style>
</head><body><div><h1>Can’t reach your kitchen</h1><p>Open MinKitchen on your PC, then try again.</p>
<button onclick="location.reload()">Try again</button></div></body></html>`;
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (e) => {
  if (e.request.mode !== "navigate") return;      // everything else goes straight to the PC
  e.respondWith(fetch(e.request).catch(() =>
    new Response(OFFLINE, {headers: {"Content-Type": "text/html; charset=utf-8"}})));
});
'''

ICON_192 = """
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
"""
ICON_512 = """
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
"""
ICON_MASKABLE = """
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
"""

INSTALL_FILES = {
    "/manifest.webmanifest": (MANIFEST, "application/manifest+json"),
    "/sw.js": (SERVICE_WORKER, "text/javascript; charset=utf-8"),
    "/icon-192.png": (base64.b64decode(ICON_192), "image/png"),
    "/icon-512.png": (base64.b64decode(ICON_512), "image/png"),
    "/icon-maskable.png": (base64.b64decode(ICON_MASKABLE), "image/png"),
}


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        show_message("MinKitchen couldn't start.\n\n%s" % e)

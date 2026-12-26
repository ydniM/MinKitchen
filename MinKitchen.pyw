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
            f.flush()
            os.fsync(f.fileno())     # really on the disk before it replaces the old file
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
            if hmac.compare_digest(str(guess).strip().encode(), cls.code.encode()):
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
        # The fonts never change, so a window can keep them. Everything else is always fresh.
        self.send_header("Cache-Control", "max-age=31536000" if ctype == "font/woff2" else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")     # no other page can show the app inside itself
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
        return bool(morsel) and hmac.compare_digest(morsel.value.encode(), self.server.key.encode())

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
                self._send(500, json.dumps({"ok": False, "error": str(e)}), "application/json", "")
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
        self.server.presence.expect_window()
        try:
            raw = read_raw()
        except DataFileError:
            self._send(500, b"", "application/json", "")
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
            # Read what it sent first, or Windows drops the connection before the answer arrives.
            try:
                self.rfile.read(min(int(self.headers.get("Content-Length", 0)), MAX_UPLOAD))
            except ValueError:
                pass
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

    def expect_window(self):
        """MinKitchen was opened again: don't stop in the moment before that window connects."""
        with self._lock:
            if self._empty_since is not None:
                self._empty_since = time.time()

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
        return resp.getheader("X-Data-Version") is not None    # sent even if the data file is damaged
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
  @font-face{font-family:'Baloo 2';font-weight:400 800;font-display:swap;src:url(baloo-2.woff2) format('woff2')}
  @font-face{font-family:'Nunito';font-weight:200 1000;font-display:swap;src:url(nunito.woff2) format('woff2')}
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
  .cardactions .linkbtn{padding:9px 6px;margin:-8px 0}   /* easier to tap, same look */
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
  #phoneUrl{white-space:nowrap}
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
  .sheet:focus{outline:none}
  .optchk{margin-left:auto;display:inline-flex;align-items:center;gap:5px;font-size:12.5px;font-weight:700;color:var(--muted)}
  .optchk input{width:15px;height:15px;accent-color:var(--accent)}
  .mark.opt{background:var(--line);color:var(--muted);font-weight:800}
  .optnote{color:var(--muted);font-weight:700;font-style:italic;font-size:12px;margin-left:6px}
  .shopitem{padding:9px 2px;border-bottom:1px solid rgba(60,50,35,.14);font-weight:700}
  .shopitem .optnote{font-style:normal}
  .ckopt{display:inline-flex;align-items:center;gap:8px;font-weight:700}
  .ckopt input{width:18px;height:18px;accent-color:var(--accent)}
  .grid2{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:10px}
  @media(max-width:380px){
    .field .cdate,.field .csel{padding-left:9px;font-size:13.5px}
    .field .cdate{gap:3px;padding-right:8px}
    .convrow{grid-template-columns:1fr 72px 10px 1fr 72px !important;gap:4px !important}
    .convrow input,.packrow input{padding-left:4px !important;padding-right:4px !important;-moz-appearance:textfield}
    .convrow input::-webkit-inner-spin-button,.packrow input::-webkit-inner-spin-button{-webkit-appearance:none}
    .convrow .csel{padding-right:22px !important;background-position:right 5px center}
    .packrow{grid-template-columns:minmax(0,1fr) 92px 12px 48px 30px !important}
  }

  .btnrow{display:flex;gap:10px;margin-top:16px}
  .btn{flex:1;padding:12px;border-radius:12px;font-weight:800;font-size:15px;text-align:center;border:1px solid var(--edge);box-shadow:1.5px 1.5px 0 var(--edge)}
  .btn:active{transform:translate(1.5px,1.5px);box-shadow:none}
  .btn.primary{background:var(--lime);color:var(--ink)}
  .btn.ghost{background:#fff;color:var(--ink)}
  .btn.danger{background:var(--out-bg);color:#241f19;flex:none;padding:12px 16px}
  .addline{color:var(--accent-ink);font-weight:800;font-size:14px;margin-top:2px;display:block;padding:2px 0}
  .cookrow{display:flex;align-items:center;gap:10px;padding:9px 0;border-bottom:1px solid rgba(60,50,35,.16)}
  .cookrow .ck-nm{font-weight:700;font-size:15px}
  .cookrow .ck-in{width:64px;text-align:center;border:none;border-left:1px solid var(--line);border-right:1px solid var(--line);height:34px;font-weight:800;font-size:15px;background:var(--card);outline:none;-moz-appearance:textfield}
  .cookrow .ck-in::-webkit-outer-spin-button,.cookrow .ck-in::-webkit-inner-spin-button{-webkit-appearance:none;margin:0}
  .cookrow .ck-u{min-width:38px;font-size:13px;color:var(--muted)}
  .ckline{display:flex;align-items:center;gap:10px;font-size:15px;font-weight:600}
  .ckline input{width:20px;height:20px;accent-color:var(--accent)}
  .ckpick{padding:7px 9px;border:1px solid var(--edge);border-radius:9px;background-color:var(--card);font-weight:700;font-size:14px;color:var(--ink);max-width:190px}
  .sec{border:1px solid var(--edge);border-radius:12px;padding:10px 10px 6px;margin-bottom:10px;background:var(--card)}
  .sechead{display:flex;gap:8px;align-items:center;margin-bottom:8px}
  .sectitle{flex:1;min-width:0;padding:8px 10px;border:1px solid var(--edge);border-radius:9px;background:var(--card);font-weight:700;font-size:14px;outline:none}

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
body.timer-on{padding-bottom:140px}
body.timer-on .sheet-scroll{padding-bottom:150px}   /* so the last buttons can scroll clear of the timer */
#timerBar.done{background:var(--low-bg);color:var(--ink)}
#timerBar .tlabel{font-weight:700;flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#timerBar .tclock{font-family:'Baloo 2',sans-serif;font-weight:800;font-size:21px;min-width:62px;text-align:center;flex:none}
#timerBar .tbtn{flex:none;background:#fff;color:var(--ink);border:1px solid var(--edge);border-radius:9px;padding:6px 12px;font-weight:800;font-size:13px}

/* combination substitutions editor */
.reqbar{display:flex;flex-wrap:wrap;align-items:center;gap:4px 12px;margin-bottom:6px}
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

<div class="scrim" id="scrim"><div class="sheet" id="sheet" role="dialog" aria-modal="true" tabindex="-1"></div></div>
<div class="scrim" id="confirm"><div class="sheet cfsheet" id="confirmBox" role="alertdialog" aria-modal="true" tabindex="-1"></div></div>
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
/* Asks the PC. Gives up after 20 seconds, because a phone that sleeps or loses WiFi in the
   middle can leave a request hanging forever, and nothing would save after that. */
function ask(path,opts){ return fetch(path,Object.assign({cache:"no-store",signal:AbortSignal.timeout(20000)},opts)); }
async function boot(){
  try{
    const r=await ask("data");
    if(r.status===401){ location.reload(); return; }   // this device needs the pairing code
    if(r.status===500){ let why=""; try{ why=(await r.json()).error||""; }catch(e){} showConnError(true,why); return; }
    if(!r.ok) throw r.status;
    DATA_VER=r.headers.get("X-Data-Version")||"";
    DB=await r.json(); ensureIds(); BASE=JSON.stringify(DB);
    document.getElementById("cover").style.display="none";
    initChrome(); render(); layers();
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
  ["prepped","inventory","recipes"].forEach(k=>{ (DB[k]||(DB[k]=[])).forEach(x=>{ if(!x.id || !/^[a-z0-9]+$/i.test(String(x.id)) || seen.has(String(x.id))) x.id=uid(); x.id=String(x.id); seen.add(x.id); }); });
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
  const later=()=>{ dirty=true; saving=false; clearTimeout(saveTimer); saveTimer=setTimeout(flush,5000); };
  const body=JSON.stringify(DB);
  let r=null;
  /* keepalive lets a save finish after the window is left (browsers only allow it under 64 KB). */
  try{ r=await ask("data",{method:"POST",headers:{"Content-Type":"application/json","X-Data-Version":DATA_VER},body,
    keepalive:document.hidden&&new Blob([body]).size<60000}); }catch(e){}
  if(r && r.status===409){
    try{ const g=await ask("data"); if(!g.ok) throw 0;
      const ver=g.headers.get("X-Data-Version")||"", theirs=await g.json();
      const mineNow=DB; DB=theirs; ensureIds(); const fresh=JSON.stringify(DB); DB=mineNow;
      DB=mergeOnto(JSON.parse(fresh)); BASE=fresh; DATA_VER=ver; render(); }
    catch(e){ later(); return; }
    saving=false; flush(); return; }
  if(r && r.status===401){ dirty=true; saving=false; saveProblem("Not saved. This device needs the code from the PC again: reload this page."); return; }
  if(!r || !r.ok){
    let why=""; if(r){ try{ why=(await r.json()).error||""; }catch(e){} }
    saveProblem(r ? "Not saved. The PC couldn\u2019t write kitchen_data.json"+(why?" ("+why+")":"")+". Trying again\u2026" : "Not saved. MinKitchen isn\u2019t running on the PC. Open it there and this will save by itself.");
    later(); return; }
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
/* Load the latest data from the PC (used after another device saved). If something was
   changed or opened here while it loaded, keep that; saving it merges the two. */
async function reloadFromServer(){
  try{ const r=await ask("data"); if(!r.ok) return;
    const ver=r.headers.get("X-Data-Version")||"", latest=await r.json();
    if(dirty || saving || anythingOpen()) return;
    DATA_VER=ver; DB=latest; ensureIds(); BASE=JSON.stringify(DB); render(); }catch(e){}
}
/* When you come back to the app (switch tabs, unlock your phone), pick up changes made on the other device.
   When you leave, save anything still waiting. */
function anythingOpen(){ return $("#scrim").classList.contains("show")||$("#confirm").classList.contains("show"); }
async function refreshIfStale(){
  if(!DB || dirty || saving || anythingOpen()) return;
  if(shownDay!==today()) render();     // left open overnight: "expires in 3 days" is out of date
  try{ const r=await ask("data",{method:"HEAD"}); const v=r.ok?r.headers.get("X-Data-Version"):null;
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
  const word=(...ws)=>ws.some(w=>new RegExp("(^|[^a-z])"+w+"s?([^a-z]|$)").test(n));   // whole words: "tea" isn't in "steak"
  if(has("lemon juice","lime juice")) return "Sauce/Condiment";
  if(has("butternut","sugar snap","eggplant")) return "Vegetable";
  if(has("ice cream","popsicle")) return "Frozen";
  if(word("coffee","tea")) return "Beverage";
  if(has("yogurt")) return "Dairy";
  if(has("peanut butter","almond butter","cashew","almond","peanut","walnut","pecan","pistachio","flaxseed","flax","chia","sesame seed","sunflower seed","pumpkin seed","hemp seed","pine nut","nuts","seeds")) return "Nuts & Seeds";
  if(has("ghee","olive oil","avocado oil","vegetable oil","canola","sesame oil","coconut oil","cooking spray"," pam","pam ","lard","shortening","margarine")) return "Oils & Fats";
  if(has("butter") && !has("buttermilk","peanut","almond")) return "Oils & Fats";
  if(has("flour","sugar","baking soda","baking powder","corn starch","cornstarch","yeast","cocoa powder","vanilla","molasses","powdered","icing","sprinkles","food coloring","milk powder","condensed milk","chocolate chip","brown sugar")) return "Baking";
  if(has("ground ginger","garlic powder","onion powder","ginger powder","pepper flakes","chili flakes","chilli flakes","salt","black pepper","peppercorn","cumin","paprika","turmeric","coriander","masala","curry powder","chili powder","cinnamon","oregano","basil","thyme","rosemary","bay leaf","fenugreek","cardamom","clove","nutmeg","garam","seasoning","spice","dried ")) return "Herbs & Spices";
  if(has("canned","can of","jar of","crushed tomato","tomato paste","tomato sauce","beans","chickpea","coconut milk","broth","stock","kimchi","olives","pickle")) return "Canned & Jarred";
  if(has("sauce","ketchup","mustard","mayo","mayonnaise","sriracha","aioli","soy sauce","fish sauce","worcestershire","vinegar","salsa","dressing","hoisin","teriyaki","gochujang","relish","syrup")) return "Sauce/Condiment";
  if(has("milk","cheese","cream","paneer","kefir")) return "Dairy";
  if(has("cocoa","chocolate")) return "Baking";
  if(has("chicken","beef","pork","turkey","lamb","bacon","sausage","tofu","tempeh","salmon","tuna","shrimp","seitan","steak","ground ") || word("ham") || /(^|[^a-z])eggs?([^a-z]|$)/.test(n)) return "Protein";
  if(has("frozen")) return "Frozen";
  if(has("juice","soda","shake","kombucha","lemonade","sparkling") || word("cola","beer","wine")) return "Beverage";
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
const AMOUNT=/^\s*(\d+\s+\d+\/\d+|\d+\/\d+|\d+(?:[.,]\d+)?)/;
/* "2", "1.5", "1/2" or "1 1/2" as a number. */
function readNum(t){ const v=t.trim().replace(",",".").split(/\s+/).reduce((sum,x)=>{ const [a,b]=x.split("/"); return sum+(b?parseFloat(a)/parseFloat(b):parseFloat(a)); },0); return isFinite(v)?v:null; }
function plainFractions(s){ return String(s).replace(/[\u00bd\u00bc\u00be\u2153\u2154\u215b\u2155]/g,c=>" "+UNI_FRAC[c]+" ").replace(/\s+/g," ").trim(); }
function parseAmt(s){ if(!s) return null; const t=plainFractions(s), m=t.match(AMOUNT); if(!m) return null;
  return {n:readNum(m[1]), unit:t.slice(m[0].length).trim().toLowerCase()}; }
function normUnit(u){ u=(u||"").toLowerCase().trim(); if(/^fl\.?\s*oz|fluid ounce/.test(u)) return "floz"; u=u.replace(/(x|ch)es$/,"$1").replace(/s$/,""); const map={liter:"l",litre:"l",kilogram:"kg",kilo:"kg",each:"count",piece:"count",whole:"count",tablespoon:"tbsp",teaspoon:"tsp",pound:"lb",lbs:"lb",ounce:"oz",gram:"g",gramme:"g",milliliter:"ml",millilitre:"ml"}; return map[u]||u; }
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
  return v==null?0:Math.round(v*1e5)/1e5;
}
function esc(s){ return (s==null?"":s).toString().replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c])); }
/* Amounts used can be tiny (1 tsp of a spice kept in lb), so small ones show two real digits. */
function fmtUse(q){ const n=num(q); return n>0&&n<0.1?parseFloat(n.toPrecision(2)):fmtQty(n); }
function fmtQty(q){ const n=num(q); return Number.isInteger(n)?n:parseFloat(n.toFixed(2)); }
function fmtDate(iso){ if(!iso) return ""; const d=new Date(iso+"T00:00:00"); if(isNaN(d)) return iso; return d.toLocaleDateString(undefined,{month:"short",day:"numeric",year:"numeric"}); }
/* Scale a free-text amount ("1.5 rice-cups", "2 tbsp", "1 1/2 cup") by a factor. */
function scaleAmount(s,f){
  if(!s || f===1) return s;
  s=plainFractions(s);
  const m=s.match(AMOUNT), n=m?readNum(m[1]):null;
  if(n==null) return s;
  const times=v=>String(Math.round(v*f*100)/100);
  let rest=s.slice(m[0].length);
  const range=rest.match(/^(\s*(?:-|\u2013|to)\s*)(\d.*)$/), top=range&&range[2].match(AMOUNT);   // "2-3 cups": scale both ends
  if(top&&readNum(top[1])!=null) rest=range[1]+times(readNum(top[1]))+range[2].slice(top[0].length);
  return times(n)+rest;
}
/* The inventory item for an ingredient. With several of the same name (an old empty milk and
   a new one), it's the one in stock that expires first. */
function invByName(name){ const k=norm(name), all=DB.inventory.filter(i=>norm(i.name)===k);
  if(all.length<2) return all[0];
  const left=i=>daysUntil(i.bestBy)??1e9;
  return all.filter(i=>num(i.qty)>0&&!isExpired(i)).sort((a,b)=>left(a)-left(b))[0]||all[0]; }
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
  return {dim:"u:"+(u==="count"?"":u),v:q};   // discrete/unknown unit: only comparable to the same unit (no unit means a count)
}
/* Convert quantity q from fromU into toU for a given inventory item. Same kind of unit: direct.
   Otherwise the item's own Conversion (rice: 1 cup = 205 g, chickpeas: 1 can = 15 oz), then the
   built-in weight per cup for volume<->weight. Null if none of those fit. */
function convertFor(q, fromU, toU, inv){
  const A=toBase(q,fromU), B=toBase(1,toU);
  if(A.dim===B.dim) return A.v/B.v;
  const c=inv&&inv.conv;
  if(c){
    const X=toBase(num(c.an),c.au), Y=toBase(num(c.bn),c.bu);
    if(X.v>0&&Y.v>0){
      if(A.dim===X.dim&&B.dim===Y.dim) return A.v/X.v*Y.v/B.v;
      if(A.dim===Y.dim&&B.dim===X.dim) return A.v/Y.v*X.v/B.v;
    }
  }
  const d=autoDensity(inv&&inv.name); if(d==null) return null;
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
  const inv=invByName(name), unit=p.unit||(inv&&inv.unit)||"", A=toBase(p.n,unit);   // no unit: the inventory item's, as shown
  const g=convertFor(p.n,unit,"g",inv||{name}); if(g!=null) return g;
  if(A.dim==="v") return A.v;                                                        // unknown liquid: about like water
  const u=A.dim.slice(2); const CONT={can:400,jar:340,package:400,bag:400,box:400,bunch:80}; if(CONT[u]!=null) return p.n*CONT[u];
  const pc=perCount(name); return pc!=null?p.n*pc:null;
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
const ALWAYS_OK=new Set(["water","tap water","cold water","warm water","hot water","boiling water","boiled water","lukewarm water","filtered water","ice","ice cubes","ice water"]);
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
/* What to buy for a requirement. "Soy sauce + mirin" with soy sauce in stock is just "Mirin". */
function missingLabel(q,isOver){ if(q.alts.length>1) return reqLabel(q);
  const short=q.alts[0].parts.filter(p=>!partOK(p)||(isOver&&isOver(p))); return short.length?short.map(p=>p.name).join(" + "):reqLabel(q); }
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
  const isOver=p=>{ const inv=invByName(p.name); return !!inv && over.has(inv.id); };
  const missing=keys.filter(k=>groups[k].some(q=>{ const alt=q.alts.find(a=>altSat(a)); return !alt || alt.parts.some(isOver); }))
    .map(k=>missingLabel(groups[k][0],isOver));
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
function dirBtn(tab){ const d=FILT[tab].dir<0; return `<button class="dirbtn" title="${d?'Descending':'Ascending'} (tap to flip)" aria-label="${d?'Descending':'Ascending'} order" onclick="flipDir('${tab}')">${d?'\u2193':'\u2191'}</button>`; }

function initChrome(){
  $("#nav").innerHTML=NAV.map(([t,l,c])=>`<button data-tab="${t}" class="${t===TAB?'active':''}" style="--tab:${c}"><span class="navico">${ICONS[t]}</span><span>${l}</span></button>`).join("");
  $("#nav").querySelectorAll("button").forEach(b=>b.onclick=()=>{ TAB=b.dataset.tab; render(); window.scrollTo(0,0); });
  $("#fab").innerHTML=ICONS.plus;
  $("#brandIcon").innerHTML=ICONS.prepped;
  $("#menuBtn").innerHTML=ICONS.menu;
}
let shownDay="";   // the day the freshness dates on screen were worked out for
function render(){
  shownDay=today();
  $("#nav").querySelectorAll("button").forEach(b=>b.classList.toggle("active",b.dataset.tab===TAB));
  $("#fab").style.display = (TAB==="prepped"||TAB==="inventory"||TAB==="recipes") ? "grid":"none";
  $("#fab").setAttribute("aria-label",{prepped:"Add prepped meal",inventory:"Add inventory item",recipes:"Add recipe"}[TAB]||"Add");
  ({prepped:renderPrepped, inventory:renderInventory, recipes:renderRecipes, restock:renderRestock}[TAB])($("#view"));
  enhanceSelects($("#view"));
}
const NO_MATCH=icon=>empty(icon,"Nothing matches","Try a different search or filter.");
function empty(iconName,title,sub){ return `<div class="empty"><div class="big">${ICONS[iconName]}</div><div style="font-weight:700;color:var(--ink)">${title}</div><div>${sub}</div></div>`; }
/* Puts a tab's new contents on screen. While you type in its search box, the box itself stays:
   replacing it on every letter breaks the phone keyboard's suggestions and drops the focus. */
function setView(v,html){
  const box=document.activeElement, tools=box&&box.matches(".search input")&&v.contains(box)?box.closest(".tools"):null;
  const fresh=document.createElement("div"); fresh.innerHTML=html;
  const freshTools=fresh.querySelector(".tools"), freshBox=freshTools&&freshTools.querySelector(".search input");
  if(!tools || !freshBox || freshBox.id!==box.id){ v.innerHTML=html; return; }
  const oldX=tools.querySelector(".clearx"), newX=freshTools.querySelector(".clearx");
  if(oldX) oldX.remove();
  if(newX) box.after(newX);
  [...v.children].forEach(x=>{ if(x!==tools) x.remove(); });
  let after=false;
  [...fresh.children].forEach(x=>{ if(x===freshTools) after=true; else if(after) v.append(x); else tools.before(x); });
}
function bindSearch(id,kind){ $("#"+id).oninput=e=>{ search[kind]=e.target.value; render(); }; }
/* True when a search or filter is hiding things, so an empty list doesn't mean there's nothing. */
function narrowed(kind,F){ return !!norm(search[kind])||["cat","loc","make","status"].some(k=>F[k]&&F[k]!=="All"); }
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
  let h=`<div class="viewhead"><h2>Prepped Food</h2><span class="count">${items.filter(p=>num(p.servings)>0).length} in stock</span></div>`;
  h+=`<div class="tools"><div class="search">${ICONS.search}<input id="prepSearch" placeholder="Search meals&hellip;" aria-label="Search meals" value="${esc(search.prepped)}">${search.prepped?`<button class="clearx" title="Clear search" aria-label="Clear search" onclick="clearSearch('prepped')">${ICONS.x}</button>`:""}</div>`
    +ctl("prepCat",[["All","All categories"],...REC_CATS.map(c=>[c,c])],F.cat)
    +ctl("prepLoc",[["All","All locations"],...LOCATIONS.map(l=>[l,l])],F.loc)
    +ctl("prepSort",[["fresh","Sort: Freshness"],["amount","Sort: Amount"],["name","Sort: Name"],["category","Sort: Category"],["location","Sort: Location"]],F.sort)+dirBtn("prep")+`</div>`;

  if(!items.length) h+=narrowed("prepped",F)?NO_MATCH("prepped"):empty("prepped","No prepped meals yet","Tap + to add a batch you've cooked.");
  items.forEach(p=>{
    const st=levelStatus(p), fr=freshness(p.bestBy), dd=daysUntil(p.bestBy);
    h+=`<div class="card">
      <div class="row1"><div class="nm">${esc(p.name)}</div>
        <div class="stepper"><button onclick="bumpPrep('${p.id}',-1)" aria-label="One fewer serving">&minus;</button><div class="val">${fmtQty(p.servings)}</div><button onclick="bumpPrep('${p.id}',1)" aria-label="One more serving">+</button></div></div>
      <div class="sub">${p.location?`<span>${esc(p.location)}</span>`:""}${p.category?`<span>${esc(p.category)}</span>`:""}${p.dateMade?`<span>made ${fmtDate(p.dateMade)}</span>`:""}${dd!==null?`<span>best by ${fmtDate(p.bestBy)}${dd>0?` (${dd}d)`:dd===0?" (today)":""}</span>`:""}</div>
      <div class="chips"><span class="chip ${st.c}">${st.t==='OUT'?'OUT':st.t==='LOW'?'LOW &middot; '+fmtQty(p.servings)+' left':servStr(p.servings)}</span>${fr?`<span class="chip ${fr.c}">${fr.t}</span>`:""}</div>
      ${p.notes?`<div class="notes">${esc(p.notes)}</div>`:""}
      <div class="cardactions"><button class="linkbtn" onclick="editPrep('${p.id}')">Edit</button><button class="linkbtn" onclick="del('prepped','${p.id}')">Delete</button></div>
    </div>`;
  });
  setView(v,h);
  bindSearch("prepSearch","prepped");
  bindFilter("prepCat","cat","prep"); bindFilter("prepLoc","loc","prep"); bindSort("prepSort","prep");
}
function bumpPrep(id,d){
  const p=DB.prepped.find(x=>x.id===id); if(!p) return;
  p.servings=Math.max(0,num(p.servings)+d);
  save(); render();
  if(p.servings===0 && d<0){
    confirmDialog("\u201c"+(p.name||"This meal")+"\u201d is all gone. Remove it from Prepped?","Remove",function(){ DB.prepped=DB.prepped.filter(x=>x.id!==id); save(); render(); toast("Removed"); });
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
  let h=`<div class="viewhead"><h2>Inventory</h2><span class="count">${items.length} ${items.length===1?"item":"items"}</span></div>`;
  h+=`<div class="tools"><div class="search">${ICONS.search}<input id="invSearch" placeholder="Search ingredients&hellip;" aria-label="Search ingredients" value="${esc(search.inventory)}">${search.inventory?`<button class="clearx" title="Clear search" aria-label="Clear search" onclick="clearSearch('inventory')">${ICONS.x}</button>`:""}</div>`
    +ctl("invCat",[["All","All categories"],...INV_CATS.map(c=>[c,c])],F.cat)
    +ctl("invLoc",[["All","All locations"],...LOCATIONS.map(l=>[l,l])],F.loc)
    +ctl("invSort",[["name","Sort: Name"],["cat","Sort: Category"],["loc","Sort: Location"],["exp","Sort: Expiry"],["qty","Sort: Amount"]],F.sort)+dirBtn("inv")+`</div>`;

  if(!items.length) h+=narrowed("inventory",F)?NO_MATCH("inventory"):empty("inventory","No inventory yet","Tap + to add an item.");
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
  setView(v,h);
  bindSearch("invSearch","inventory");
  bindFilter("invCat","cat","inv"); bindFilter("invLoc","loc","inv"); bindSort("invSort","inv");
}
function usedUp(id){ const i=DB.inventory.find(x=>x.id===id); if(!i)return; i.qty=0; save(); render(); toast("Marked out. It's on your Restock list now."); }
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
  if(!list.length) h+=narrowed("recipes",F)?NO_MATCH("recipes"):empty("recipes","No recipes yet","Tap + to add one.");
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
      <div class="sub">${r.category?`<span>${esc(r.category)}</span>`:""}${r.servings?`<span>${servStr(r.servings)}</span>`:""}<span>${(n=>n+(n===1?" ingredient":" ingredients"))(recipeIngredientCount(r))}</span>${missingAmounts(r)?`<span class="needsamt">needs amounts</span>`:""}</div>
      ${line}
    </div>`;
  });
  setView(v,h);
  bindSearch("recSearch","recipes");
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
    </div>${nut.basedOnMade?`<div class="nuthint">based on the version you last made</div>`:""}${nut.skipped&&nut.skipped.length?`<div class="nuthint">rough estimate, no nutrition data for: ${[...new Set(nut.skipped)].map(esc).join(", ")}</div>`:""}`;
}
function recipeSources(r){ if(Array.isArray(r.sources)) return r.sources.filter(x=>x&&String(x).trim()).map(x=>String(x).trim()); return (r.source&&r.source.trim())?[r.source.trim()]:[]; }
function srcLinkHTML(u){ u=String(u).trim(); const isUrl=/^(https?:\/\/|www\.)/i.test(u)||/^[^\s]+\.[a-z]{2,}(\/|$)/i.test(u); const href=isUrl?(/^https?:/i.test(u)?u:"https://"+u):null; return href?`<a class="srclink" href="${esc(href)}" target="_blank" rel="noopener">${esc(u)}</a>`:esc(u); }
function srcRowHTML(v){ return `<div class="srcrow"><input class="src-in" type="text" value="${esc(v||"")}" placeholder="https://\u2026 or a note"><button type="button" class="pk-rm" title="Remove source" onclick="rmSrc(this)">\u00d7</button></div>`; }
function srcEditorHTML(){ const list=(rDraft.sources&&rDraft.sources.length)?rDraft.sources:[""]; return `<div class="field"><label>Source(s) <span class="lblhint">(a link or text)</span></label><div id="srcList">${list.map(srcRowHTML).join("")}</div><button type="button" class="addpack" onclick="addSrc()">+ add another source</button></div>`; }
function addSrc(){ const list=document.getElementById("srcList"); if(!list) return; const tmp=document.createElement("div"); tmp.innerHTML=srcRowHTML(""); const row=tmp.firstElementChild; list.appendChild(row); const inp=row.querySelector(".src-in"); if(inp) inp.focus(); }
function rmSrc(btn){ const list=document.getElementById("srcList"); const row=btn.closest(".srcrow"); if(!list||!row) return; if(list.querySelectorAll(".srcrow").length<=1){ const inp=row.querySelector(".src-in"); if(inp) inp.value=""; return; } row.remove(); }
function openRecipe(id, servOverride){
  const r=DB.recipes.find(x=>x.id===id); if(!r)return; const s=recipeStatus(r);
  const base=num(r.servings), cur=servOverride!=null?Math.max(1,num(servOverride)):base, factor=base>0?cur/base:1;
  let h=`<h3>${esc(r.name)}</h3>
    <div class="sub" style="margin:-6px 0 12px">${r.category?`<span>${esc(r.category)}</span> &middot; `:""}${base>0?servStr(base):""}</div>
    <div class="chips">${s.makeable?`<span class="badge-ok">${ICONS.check}</span><span class="chip ok">You can make this</span>`:s.need?`<span class="chip low">Have ${s.have} of ${s.need}, missing ${s.missing.length}</span>`:`<span class="chip">No ingredients listed</span>`}</div>`;
  if(base>0) h+=`<div class="servscale">Scale to <div class="stepper"><button onclick="openRecipe('${r.id}',${cur-1})" aria-label="Fewer servings">&minus;</button><div class="val">${fmtQty(cur)}</div><button onclick="openRecipe('${r.id}',${cur+1})" aria-label="More servings">+</button></div> servings${cur!==base?` <button class="linkbtn" onclick="openRecipe('${r.id}')">reset</button>`:""}</div>`;
  (r.sections||[]).forEach(sec=>{
    const items=(sec.items||[]).map(it=>({optional:!!it.optional, noNut:!!it.noNut, alts:(it.alts||[]).map(a=>({parts:(a.parts||[]).filter(p=>p.name&&p.name.trim())})).filter(a=>a.parts.length)})).filter(it=>it.alts.length);
    if(!items.length) return;
    h+=`<div class="group-h">${sec.title?esc(sec.title):"Ingredients"}</div>`;
    items.forEach(q=>{
      const opt=q.optional; const have=reqHave(q);
      const altsHtml=q.alts.map(alt=>alt.parts.map(p=>{const amt=showAmount(p,factor); const sh=altShort(p); const noamt=!(p.amount&&p.amount.trim()); return `<span class="alt ${partOK(p)?'alt-have':''}">${esc(p.name)}${p.prep?`<span class="prepnote">, ${esc(p.prep)}</span>`:""}${amt?` <span class="amt2">${esc(amt)}</span>`:""}${noamt?` <span class="noamt">add amount</span>`:""}${sh?` <span class="short">have ${fmtQty(sh.have)} ${esc(sh.unit||"")}</span>`:""}${partExpired(p)?` <span class="ingexp">expired</span>`:""}${p.note?` <span class="ingnote">(${esc(p.note)})</span>`:""}</span>`;}).join(`<span class="orsep">+</span>`)).join(`<span class="orsep">or</span>`);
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
  allReqs(r).forEach(q=>{ const line=q.alts.map(alt=>alt.parts.map(p=>p.name+(p.amount?": "+p.amount:"")+(p.prep?", "+p.prep:"")+(p.note?" ("+p.note+")":"")).join(" + ")).join("  OR  "); L.push("- "+line+(q.optional?" (optional)":"")); });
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
function copyRecipeText(id){ const r=DB.recipes.find(x=>x.id===id); if(r) copyText(recipeText(r),"Recipe copied"); }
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
  $("#confirm").classList.add("show"); layers();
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
          <div class="stepper"><button onclick="cookAdj(${i},${pi},-1)" aria-label="Use less">&minus;</button><input class="ck-in" id="ck_${i}_${pi}" type="number" step="any" value="${fmtUse(p.use)}" aria-label="Amount of ${esc(p.name)} used" oninput="cookSet(${i},${pi},this.value)"><button onclick="cookAdj(${i},${pi},1)" aria-label="Use more">+</button></div>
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
    <label class="ckline"><input type="checkbox" id="ck_add" ${d.addPrep?"checked":""} onchange="cookDraft.addPrep=this.checked"> <span>Log <b>${esc(d.name)}</b> as a prepped meal</span></label>
    <div class="grid2" style="margin-top:10px">${F("Servings made","ck_serv",d.servings,"number")}${Fsel("Location","ck_loc",LOCATIONS,d.location)}</div>
    <div class="btnrow"><button class="btn ghost" onclick="closeSheet()">Cancel</button><button class="btn primary" onclick="cookApply()">Done</button></div>`;
  openSheet(h, ()=>cookApply(), {keepScroll:true, alwaysAsk:true});
}
function cookKeepFields(){ const sv=document.getElementById("ck_serv"), lc=document.getElementById("ck_loc"); if(sv) cookDraft.servings=sv.value; if(lc) cookDraft.location=lc.value; }
function cookPick(i,ai){ cookKeepFields(); cookDraft.rows[i].chosen=num(ai); renderCook(); }
function cookUse(i,checked){ cookKeepFields(); cookDraft.rows[i].used=checked; renderCook(); }
function cookSet(i,pi,v){ const p=cookDraft.rows[i].alts[cookDraft.rows[i].chosen].parts[pi]; p.use=Math.max(0,num(v)); }
function cookAdj(i,pi,dl){ const p=cookDraft.rows[i].alts[cookDraft.rows[i].chosen].parts[pi]; p.use=Math.max(0,+(num(p.use)+dl).toFixed(4)); const el=document.getElementById("ck_"+i+"_"+pi); if(el) el.value=fmtUse(p.use); }
function cookApply(){
  const d=cookDraft;
  const addPrep=document.getElementById("ck_add").checked;
  const serv=Math.max(0,num(val("ck_serv")))||num(d.servings)||1;
  const loc=val("ck_loc");
  d.rows.forEach(row=>{ if(!row.used) return; row.alts[row.chosen].parts.forEach(p=>{ if(num(p.use)>0){ const inv=DB.inventory.find(z=>z.id===p.invId); if(inv){ const left=+(num(inv.qty)-num(p.use)).toFixed(4); inv.qty=left<0.005?0:left; } } }); });
  const lm={}; d.rows.forEach(row=>{ lm[row.key]={alt:row.chosen, used:!!row.used}; }); const rec=DB.recipes.find(x=>x.id===d.id); if(rec) rec.lastMade=lm;
  if(addPrep) DB.prepped.push({id:uid(), name:d.name, category:d.category||"", servings:serv, startServings:serv, location:loc, dateMade:today(), bestBy:"", notes:""});
  save(); closeSheet(); TAB = addPrep ? "prepped" : "inventory"; toast("Inventory updated"); render();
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
    const gaps=q.alts.map(a=>a.parts.filter(p=>!stockedNames.has(norm(p.name))&&!ALWAYS_OK.has(norm(p.name))));
    if(gaps.some(g=>!g.length)) return;                                    // one of its options is all in inventory
    if(gaps.every((g,i)=>g.length===q.alts[i].parts.length)) untracked.add(reqLabel(q));
    else gaps.sort((a,b)=>a.length-b.length)[0].forEach(p=>untracked.add(p.name)); }));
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
  if(!low.length && !showUnt && !soon.length) h+= F.status==="SOON" && !norm(search.restock) && F.loc==="All" ? empty("restock","Nothing expiring soon","Nothing in Inventory or Prepped expires in the next "+SOON_DAYS+" days.") : narrowed("restock",F) ? NO_MATCH("restock") : empty("restock","All stocked up","Nothing is low or out, and nothing is expiring soon. Nice.");
  low.forEach(i=>{ const st=restockStatus(i);
    h+=`<div class="card" style="padding:12px 14px;background:${tint(i.category)}"><div class="row1"><div class="nm" style="font-size:16px">${esc(i.name)}</div><span class="chip ${st.c}">${st.t}</span></div>
      <div class="sub"><span>have ${esc(qtyStr(i))}</span>${isExpired(i)?`<span class="ingexp">expired ${esc(fmtDate(i.bestBy))}</span>`:""}${i.category?`<span>${esc(i.category)}</span>`:""}${i.location?`<span>${esc(i.location)}</span>`:""}</div></div>`; });
  if(showUnt){
    h+=`<div class="group-h">Not in inventory (needed by recipes)</div>`;
    unt.forEach(n=>{ h+=`<div class="card" style="padding:12px 14px;background:${tint(n)}"><div class="row1"><div class="nm" style="font-size:16px">${esc(n)}</div><span class="chip out">MISSING</span></div></div>`; });
  }
  h+=`<div class="btnrow"><button class="btn ghost" onclick="copyRestock()">Copy list</button></div>`;
  setView(v,h);
  bindSearch("rstSearch","restock");
  bindFilter("rstLoc","loc","restock"); bindFilter("rstStatus","status","restock"); bindSort("rstSort","restock");
}
function copyRestock(){
  const {low, unt}=restockView();
  const lines=low.map(i=>"- "+i.name+" ("+restockStatus(i).t+")").concat(unt.map(n=>"- "+n+" (missing)"));
  copyText(lines.join("\n"));
}
function shopLists(id){ const r=DB.recipes.find(x=>x.id===id); const s=recipeStatus(r); const optMissing=allReqs(r).filter(q=>q.optional&&!reqHave(q)).map(q=>missingLabel(q)); return {r,s,optMissing}; }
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
/* Unit choices, keeping a unit that isn't on the list ("bottle") instead of dropping it. */
function unitOptions(cur){ cur=cur||"";
  const same=u=>normUnit(u)===normUnit(cur)&&(u!==""||!cur), all=UNITS.some(same)?UNITS:[cur,...UNITS];
  return all.map(u=>`<option value="${esc(u)}"${same(u)?" selected":""}>${u===""?"unit":esc(u)}</option>`).join(""); }
function withCurrent(opts,cur){ return !cur||opts.includes(cur)?opts:[...opts,cur]; }
function savePrep(id){
  const o={name:val("p_name").trim(),category:val("p_cat"),servings:Math.max(0,num(val("p_serv"))),location:val("p_loc"),
    dateMade:val("p_made"),bestBy:val("p_best"),notes:val("p_notes").trim()};
  if(!o.name) return toast("Name required");
  const t=id&&DB.prepped.find(x=>x.id===id);     // gone if the other device deleted it meanwhile: added back below
  if(t){ const wasOut=num(t.servings)<=0; Object.assign(t,o);
    if(o.servings>0&&(wasOut||o.servings>num(t.startServings))) t.startServings=o.servings; if(t.startServings===undefined) t.startServings=o.servings; delete t.alertAt; }
  else { o.id=uid(); o.startServings=o.servings; DB.prepped.push(o); }
  savedMsg="Saved"; save(); closeSheet(); render();
}
function editInv(id,pre){
  const i = id?DB.inventory.find(x=>x.id===id):Object.assign({name:"",category:"",qty:1,unit:"",location:"Fridge",dateIn:"",bestBy:"",notes:""},pre||{});
  const nameField=`<div class="field"><label for="i_name">Ingredient</label><input id="i_name" type="text" value="${esc(i.name)}" oninput="onIngName(this.value)"></div>`;
  const catField=`<div class="field"><label for="i_cat">Category ${id?"":"(auto)"}</label><select class="chevsel" id="i_cat" onchange="this.dataset.userset=1">${withCurrent(["",...INV_CATS],i.category).map(o=>`<option value="${esc(o)}" ${o===(i.category||"")?"selected":""}>${o?esc(o):"None"}</option>`).join("")}</select></div>`;
  const locField=`<div class="field"><label for="i_loc">Location ${id?"":"(auto)"}</label><select class="chevsel" id="i_loc" onchange="this.dataset.userset=1">${withCurrent(["",...LOCATIONS],i.location).map(o=>`<option value="${esc(o)}" ${o===(i.location||"")?"selected":""}>${o?esc(o):"None"}</option>`).join("")}</select></div>`;
  const c=i.conv||{};
  const uopt=(id2,cur)=>`<select class="chevsel" id="${id2}">${unitOptions(cur)}</select>`;
  const convField=`<div class="field"><label for="c_an">Conversion (optional)</label>
    <div class="convrow">
      <input id="c_an" type="number" step="any" placeholder="1" value="${c.an!=null?esc(c.an):""}">
      ${uopt("c_au",c.au||"cup")}
      <span class="conveq">=</span>
      <input id="c_bn" type="number" step="any" placeholder="205" value="${c.bn!=null?esc(c.bn):""}">
      ${uopt("c_bu",c.bu||"g")}
    </div>
    <div class="subhint" id="c_hint"></div></div>`;
  const unitOpts=unitOptions(i.unit);
  let _lines;
  if(!id){ _lines=[{size:"",count:""}]; }
  else { const _st=itemPacks(i), _sum=_st.reduce((a,p)=>a+p.size*p.count,0), _tol=Math.max(0.02,num(i.qty)*0.02);
    _lines=(_st.length && Math.abs(_sum-num(i.qty))<=_tol) ? _st.map(p=>({size:fmtQty(p.size),count:_cntDisp(p.count)})) : [{size:parseFloat(num(i.qty).toFixed(4)),count:""}]; }
  const _rows=_lines.map((ln,idx)=>packRowHTML(ln.size,ln.count,idx===0,unitOpts,i.unit)).join("");
  const amtGroup=`<div class="field"><label for="i_amt0">Amount <span class="lblhint">(one line per size)</span></label>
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
  const total=Math.round(rows.reduce((a,p)=>a+p.size*p.count,0)*1e4)/1e4;
  const o={name:val("i_name").trim(),category:val("i_cat"),qty:total,unit:val("i_unit"),
    location:val("i_loc"),dateIn:val("i_in"),bestBy:val("i_best"),notes:val("i_notes").trim()};
  if(!o.name) return toast("Name required");
  const t=id&&DB.inventory.find(x=>x.id===id);     // gone if the other device deleted it meanwhile: added back below
  if(!t&&total<=0) return toast("Amount required");
  const multi = rows.length>1 || rows.some(p=>p.count>1);
  if(multi) o.packs=rows.map(p=>({size:p.size,count:p.count}));
  const an=num(val("c_an")), bn=num(val("c_bn")), au=val("c_au"), bu=val("c_bu");
  const conv=(an>0&&bn>0&&au&&bu)?{an,au,bn,bu}:null;
  if(conv) o.conv=conv;
  if(t){ const wasOut=num(t.qty)<=0; Object.assign(t,o);
    if(!conv) delete t.conv;
    if(!multi) delete t.packs;
    delete t.each;
    if(o.qty>0&&(wasOut||o.qty>num(t.startQty))||t.startQty===undefined) t.startQty=o.qty; delete t.alertAt; }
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
        <input class="sectitle" placeholder="Section name (optional)" aria-label="Section name" value="${esc(sec.title)}" oninput="rDraft.sections[${si}].title=this.value">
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
  const pp=parseAmt(p.amount)||{n:null,unit:""}; const nv=pp.n!=null?parseFloat(pp.n.toFixed(3)):""; const uv=pp.unit||"";
  const uopts=unitOptions(uv);
  return `<div class="altrow">
    <span class="orlbl">${pi>0?"+":""}</span>
    <input class="altname" list="invNames" placeholder="ingredient" aria-label="Ingredient" value="${esc(p.name)}" oninput="rDraft.sections[${si}].items[${ii}].alts[${ai}].parts[${pi}].name=this.value">
    <input class="altnum" type="number" step="any" placeholder="amt" aria-label="Amount" value="${esc(nv)}" id="pn_${si}_${ii}_${ai}_${pi}" oninput="partAmt(${si},${ii},${ai},${pi})">
    <select class="altunit chevsel" id="pu_${si}_${ii}_${ai}_${pi}" onchange="partAmt(${si},${ii},${ai},${pi})">${uopts}</select>
    <button class="altx" title="remove" onclick="rmPart(${si},${ii},${ai},${pi})">✕</button>
  </div>
  <div class="partmeta"><input class="altprep" placeholder="prep (optional)" aria-label="Prep" value="${esc(p.prep||'')}" oninput="rDraft.sections[${si}].items[${ii}].alts[${ai}].parts[${pi}].prep=this.value"><input class="altprep" placeholder="note (optional)" aria-label="Note" value="${esc(p.note||'')}" oninput="rDraft.sections[${si}].items[${ii}].alts[${ai}].parts[${pi}].note=this.value"></div>`;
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
  const o={name, category:val("r_cat"), servings:num(val("r_serv"))>0?val("r_serv"):"", instructions:val("r_instr").trim(), notes:val("r_notes").trim(), sections};
  if(sources.length) o.sources=sources;
  const t=rDraft.id&&DB.recipes.find(x=>x.id===rDraft.id);
  if(t){ Object.assign(t,o); if(!sources.length) delete t.sources; delete t.source; } else { o.id=uid(); DB.recipes.push(o); }
  savedMsg="Saved"; save(); closeSheet(); render();
}
function del(kind,id){ const arr=DB[kind]; const it=arr.find(x=>x.id===id); if(!it) return; confirmDialog("Delete \u201c"+(it.name||"this")+"\u201d?","Delete",function(){ DB[kind]=DB[kind].filter(x=>x.id!==id); save(); closeSheet(); render(); toast("Deleted"); }); }

function F(label,id,v,type){ return `<div class="field"><label for="${id}">${label}</label><input id="${id}" type="${type||'text'}"${type==="number"?' min="0" step="any"':""} value="${esc(v)}"></div>`; }
function Fdate(label,id,v){ return `<div class="field"><label for="${id}">${label}</label><input id="${id}" type="date" value="${esc(v)}"></div>`; }
function Ftext(label,id,v){ return `<div class="field"><label for="${id}">${label}</label><textarea id="${id}">${esc(v)}</textarea></div>`; }
function Fsel(label,id,opts,cur){ return `<div class="field"><label for="${id}">${label}</label><select class="chevsel" id="${id}">${withCurrent(opts,cur).map(o=>`<option value="${esc(o)}" ${o===cur?"selected":""}>${o?esc(o):"None"}</option>`).join("")}</select></div>`; }
function saveRow(fn){ window.__save=fn; return `<div class="btnrow"><button class="btn ghost" onclick="closeSheet()">Cancel</button><button class="btn primary" onclick="window.__save()">Save</button></div>`; }
function val(id){ const el=document.getElementById(id); return el?el.value:""; }
function today(){ return isoOf(new Date()); }   // local date (not UTC)

/* ============================ SHEET / TOAST / MENU ============================ */
/* Call after a form, question or the menu opens or closes. The page behind can't be reached
   while one is open, and it gets its own history step, so the phone's back gesture closes it
   instead of leaving the app (and losing what was typed). */
let ownBack=false, cameFrom=null;
const isOpen=id=>$(id).classList.contains("show");
const inStep=()=>!!(history.state&&history.state.layer);
function layers(){
  const open=anythingOpen(), any=open||isOpen("#menu");
  if(open&&!$("#view").inert) cameFrom=document.activeElement;
  ["header","#view","#fab","#nav"].forEach(x=>{ $(x).inert=open; }); $("#scrim").inert=isOpen("#confirm");
  const box=isOpen("#confirm")?$("#confirmBox"):isOpen("#scrim")?$("#sheet"):null;
  if(box){ if(!box.contains(document.activeElement)) box.focus({preventScroll:true}); }
  else if(cameFrom){ if(cameFrom.isConnected) cameFrom.focus({preventScroll:true}); cameFrom=null; }
  if(any&&!inStep()) history.pushState({layer:1},"");
  else if(!any) setTimeout(()=>{ if(!ownBack&&inStep()&&!anythingOpen()&&!isOpen("#menu")){ ownBack=true; history.back(); } },0);
}
window.addEventListener("popstate",()=>{
  if(ownBack) ownBack=false;
  else if(_cselActive||_calActive){ closeCsel(); closeCal(); }
  else if(isOpen("#confirm")) closeConfirm();
  else if(isOpen("#scrim")) leaveSheet();
  else if(isOpen("#menu")) showMenu(false);
  layers();
});
let sheetGuard=null;
let sheetSnap=null;
function sheetState(){ return JSON.stringify([...$("#sheet").querySelectorAll("input,select,textarea")].map(e=>e.type==="checkbox"?e.checked:e.value)); }
function openSheet(html,guard,opts){ opts=opts||{};
  const wasOpen=$("#scrim").classList.contains("show"), old=$("#sheet .sheet-scroll"), top=(opts.keepScroll&&wasOpen&&old)?old.scrollTop:0;
  sheetGuard=guard||null; $("#sheet").innerHTML='<div class="sheet-scroll">'+html+'</div>'; enhanceSelects($("#sheet")); enhanceDates($("#sheet")); $("#scrim").classList.add("show"); layers();
  const h3=$("#sheet h3"); if(h3) $("#sheet").setAttribute("aria-label",h3.textContent);
  if(top) $("#sheet .sheet-scroll").scrollTop=top;
  sheetSnap=(guard&&!opts.alwaysAsk)?sheetState():null; }
function closeSheet(){ sheetGuard=null; sheetSnap=null; $("#scrim").classList.remove("show"); layers(); setTimeout(refreshIfStale,0); }
function leaveSheet(){ if(sheetGuard && (sheetSnap===null || sheetState()!==sheetSnap)) askSave(); else closeSheet(); }
function confirmDialog(msg,yesLabel,onYes){
  const box=$("#confirmBox");
  box.innerHTML='<div class="cfmsg"></div><div class="btnrow"><button class="btn ghost" id="cfno">Cancel</button><button class="btn danger" id="cfyes"></button></div>';
  box.querySelector(".cfmsg").textContent=msg;
  const y=box.querySelector("#cfyes"); y.textContent=yesLabel||"Delete"; y.onclick=function(){ closeConfirm(); onYes(); };
  box.querySelector("#cfno").onclick=closeConfirm;
  $("#confirm").classList.add("show"); layers();
}
function closeConfirm(){ $("#confirm").classList.remove("show"); layers(); setTimeout(refreshIfStale,0); }
function askSave(){
  const box=$("#confirmBox");
  box.innerHTML='<div class="cfmsg">Save your changes?</div><div class="btnrow cfsave3"><button class="btn ghost" id="cfkeep">Keep editing</button><button class="btn danger" id="cfdiscard">Discard</button><button class="btn primary" id="cfsave">Save</button></div>';
  box.querySelector("#cfkeep").onclick=closeConfirm;
  box.querySelector("#cfdiscard").onclick=function(){ closeConfirm(); sheetGuard=null; closeSheet(); };
  box.querySelector("#cfsave").onclick=function(){ const g=sheetGuard; closeConfirm(); if(g) g(); };
  $("#confirm").classList.add("show"); layers();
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

function showMenu(on){ $("#menu").classList.toggle("show",on); $("#menuBtn").setAttribute("aria-expanded",on?"true":"false"); layers(); }
$("#menuBtn").onclick=e=>{ e.stopPropagation(); showMenu(!$("#menu").classList.contains("show")); };
document.body.onclick=()=>{ if(isOpen("#menu")) showMenu(false); };
$("#menu").onclick=e=>{ e.stopPropagation(); const a=e.target.dataset.act; if(!a)return; showMenu(false);
  if(a==="export")doExport(); if(a==="exporttxt")doExportTxt(); if(a==="import")$("#fileInput").click(); if(a==="about")showAbout(); };
function clickDownload(a,url){ a.style.display="none"; document.body.appendChild(a); a.click(); setTimeout(function(){ a.remove(); URL.revokeObjectURL(url); },4000); }
function doExport(){ const blob=new Blob([JSON.stringify(DB,null,2)],{type:"application/json"});
  const url=URL.createObjectURL(blob), a=document.createElement("a");
  a.href=url; a.download="minkitchen-data-"+today()+".json"; clickDownload(a,url); toast("Exported. Save it to Google Drive."); }
function doExportTxt(){
  const L=[], line=x=>L.push(x); const by=(a,b)=>((a.name||"").toLowerCase()<(b.name||"").toLowerCase()?-1:1);
  line("MINKITCHEN"); line("saved "+fmtDate(today())); line("");
  line("PREPPED FOOD ("+DB.prepped.length+")"); line("-------------------------");
  DB.prepped.slice().sort(by).forEach(p=>{ line("- "+p.name+": "+servStr(p.servings)+(p.category?", "+p.category:"")+(p.location?", "+p.location:"")+(p.dateMade?", made "+fmtDate(p.dateMade):"")+(p.bestBy?", best by "+fmtDate(p.bestBy):"")); if(p.notes) line("    note: "+p.notes); });
  line(""); line("INVENTORY ("+DB.inventory.length+")"); line("-------------------------");
  DB.inventory.slice().sort(by).forEach(i=>{ line("- "+i.name+": "+qtyStr(i)+(i.category?"  ["+i.category+"]":"")+(i.location?" \u00b7 "+i.location:"")+(i.dateIn?" \u00b7 bought "+fmtDate(i.dateIn):"")+(i.bestBy?" \u00b7 best by "+fmtDate(i.bestBy):"")); if(i.notes) line("    note: "+i.notes); });
  line(""); line("RECIPES ("+DB.recipes.length+")"); line("-------------------------");
  DB.recipes.slice().sort(by).forEach(r=>{ line(""); line((r.name||"Recipe").toUpperCase()+(r.category?"   ("+r.category+")":"")+(r.servings?"   \u00b7 "+servStr(r.servings):"")); const _es=recipeSources(r); if(_es.length) line("  source: "+_es.join("  |  "));
    (r.sections||[]).forEach(sec=>{ if(sec.title) line("  ["+sec.title+"]"); (sec.items||[]).forEach(it=>{ const lbl=(it.alts||[]).map(a=>(a.parts||[]).map(p=>p.name+(p.amount?" ("+p.amount+")":"")+(p.prep?", "+p.prep:"")+(p.note?" [note: "+p.note+"]":"")).join(" + ")).join("  OR  "); line("  - "+lbl+(it.optional?"  (optional)":"")); }); });
    if(r.instructions){ line("  Instructions:"); r.instructions.split(/\n/).forEach(t=>line("    "+t)); }
    if(r.notes) line("  Notes: "+r.notes);
  });
  const blob=new Blob([L.join("\n")],{type:"text/plain"}), url=URL.createObjectURL(blob), a=document.createElement("a");
  a.href=url; a.download="minkitchen-"+today()+".txt"; clickDownload(a,url); toast("Readable list downloaded"); }
$("#fileInput").onchange=e=>{ const f=e.target.files[0]; if(!f)return; const rd=new FileReader();
  rd.onload=()=>{ try{ const d=JSON.parse(rd.result);
    if(!d.prepped||!d.inventory||!d.recipes) throw 0;
    if(![d.prepped,d.inventory,d.recipes].every(a=>Array.isArray(a)&&a.every(x=>x&&typeof x==="object"))) throw 0;
    confirmDialog("Replace ALL current data with this backup file?","Replace",function(){ DB=d; ensureIds(); save(); render(); toast("Data imported"); });
  }catch(err){ toast("That file didn't look right"); } };
  rd.readAsText(f); e.target.value=""; };
function showAbout(){ openSheet(`<h3>About &amp; sync</h3>
  <div class="rd-steps">Your data is saved in <b>kitchen_data.json</b>, next to <b>MinKitchen.pyw</b> on your PC. Your phone and PC both use that file, so they always match.

<b>Phone:</b> with MinKitchen open on the PC, open <code id="phoneUrl">\u2026</code> on the phone (same WiFi).<span id="pairLine"></span>

MinKitchen stops by itself a few seconds after you close it everywhere.

Use <b>Export my data</b> now and then to keep a spare copy.</div>
  <div class="btnrow"><button class="btn primary" onclick="closeSheet()">Got it</button></div>`);
  ask("phone").then(r=>r.json()).then(d=>{ const c=$("#phoneUrl"), pl=$("#pairLine"); if(c&&d.url) c.textContent=d.url;
    if(pl && "code" in d) pl.innerHTML = d.code ? ` The first time, enter this code: <code>${esc(d.code)}</code>` : ` Too many wrong codes were entered. Close MinKitchen and open it again for a new code.`; }).catch(()=>{}); }

/* ---- instruction timers ---- */
const TIMER_RE=(function(){
  const n="(?:\\d+\\s+\\d+/\\d+|\\d+/\\d+|\\d+(?:\\.\\d+)?\\s*[\u00bd\u00bc\u00be\u2153\u2154]?|[\u00bd\u00bc\u00be\u2153\u2154])";
  const h="(?:hours?|hrs?)", m="(?:minutes?|mins?)", s="(?:seconds?|secs?)", and="\\s+(?:and\\s+)?";
  return new RegExp("(\\d+)\\s*"+h+and+"(\\d+)\\s*"+m+"\\b"                         // 1 hour 30 minutes
    +"|(\\d+)\\s*"+m+and+"(\\d+)\\s*"+s+"\\b"                                      // 1 minute 30 seconds
    +"|("+n+")(?:\\s*(?:[\u2013-]|to)\\s*"+n+")?[\\s-]*("+h+"|"+m+"|"+s+")\\b","gi"); // 1 1/2 hours, 5 to 10 minutes (starts the shorter)
})();
function parseTimers(txt){
  return txt.replace(TIMER_RE,function(all,h1,m1,m2,s2,n,unit){
    const each=unit?{h:3600,m:60,s:1}[unit[0].toLowerCase()]:0;
    const sec=Math.round(h1?h1*3600+m1*60 : m2?m2*60+s2*1 : readNum(plainFractions(n))*each);
    return '<span class="timer" role="button" tabindex="0" onclick="startTimer('+sec+',\''+all.replace(/\s+/g," ")+'\')">'+all+'</span>'; });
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
  if(left<=0 && !TMR.done){ TMR.done=true; clearInterval(TMR.iv); TMR.iv=null; beep(); releaseWake(); srAnnounce("Time\u2019s up: "+TMR.label); }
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
  @font-face{font-family:'Nunito';font-weight:200 1000;font-display:swap;src:url(nunito.woff2) format('woff2')}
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
  // A PC that's asleep doesn't answer at all, so stop waiting after 8 seconds.
  const tooLong = new Promise((_, fail) => setTimeout(fail, 8000));
  e.respondWith(Promise.race([fetch(e.request), tooLong]).catch(() =>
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

# The app's fonts (Western European letters), so they don't have to come from the internet.
# Both are free under the SIL Open Font License 1.1 (https://openfontlicense.org):
# Baloo 2 by The Baloo 2 Project Authors, Nunito by The Nunito Project Authors.
FONT_BALOO_2 = """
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
"""
FONT_NUNITO = """
d09GMgABAAAAAJjYABQAAAABUqwAAJhmAAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAGoQAG/5SHIouP0hWQVKGVgZgP1NUQVSBKicy
AIUqL3QRCAqBt3iBjzgLhEoAMIKrKAE2AiQDiRAEIAWIAAeMGwwHW8M6cUCmw4KLu9ebVfX4cMz/iBWqWzo56s0yDp2XDxZwY5x2
O7jfx1N/Zv//JyWVMTQtPmmh4H6POksahVxmj8GaYywIM8RRiBzq/YwaPfj5/cOVC/G/qbnF3vdpezAQtKK5dyGpXhhlCK0mZYWk
QiZ6pcALkkNDb0oORTk0tCQ67V3miuZUjVrm+XHd23jx9Qpl6KgxDB02vC5Xm2huXHLElu/H9DxguifOryx9xY4jZE4leMy97zR6
JjFHmFcQSYjFJE7ITI47XrsI2jqhScSamabXKLOf6/Giefk8bh0Qj82hSiRtrDjP9+f5uf259723t71tb8E2xgZjRY/siYAYRZTZ
WNh8ZJRF2YhZzArCL5FGof0b/VHGzB8bnp/O/1NYk5ubpCaRWkwbUWsjTSppaqkKxboVaAtsXgpFpfiYIGP4BtubwRhv+/9hMjf4
onvrTXVvSJFwTyQY1Zgdy4n+Iarf73l79r4PiArYE2MSCwjlSTj0iUYNKAkOT/8d4t+Zt6lFG2CzWMAikhPwEAbEv/4deKfayyAL
ECxLloljh1oeHOEDpHq6ffwcE75x2y3FpCHHPng36wfvlqWGeBEPDSZBQxCtQM3k9POeiH6duq63NF02ly9e+sSAOxRAwKBuZiJy
9kS0MDPEPEYJlVAd3N++f9++Lcwt9PCMZvIzJnJFhtiQIStDftRZ3xOQJRnjhIc+MLXXAlUERZvxh/K65uq7CpAHdzeZgFmCz/3C
pqWB8gq3cIy4MzFrIv43aeXqGmvz03fVfxGRqCywWTXiBdB3nn+5gqZz78f38hfy7GyP2GI55cCJ/8upzcRJ4Y9UlDRFAkEaB2iZ
3It1XHmXBSU2rwNkoCAq8uvpusPntE8ZQoOZz7RFplu7x6JKdFrmYQoZEseWQYhPzAPvaZ9R7nb3RP0paQp6SjuAlQbmQSZ4OPa+
H9HUrbGZJugB+oqggLHBnENOWQD/VzazdPu62oA7J4P0qDVj+shB+kkizWq1NxqNZaDdORlYJ8OBiUQ+fIYQAGX5ASgEDB3kDp+z
HCgIgs+jDyP6+1K1rg2Jj4LzJ51+b/zc+Dmx5a25hxSOPhw3NkC02IAoTQNU+A2K1gckqhpQqAYlulrQcGsIQoGyvGVp6YmaAA8n
hPwAka4PyPK00g4mc0JMsjbFcNx82tt1j3u5rpX7+TbJigKhrKpXeSlcaHqFjyQB7UnV3haQhAsOIXR204nOdaxqcPYtHrhckPnE
450uxMi3wOoAiLLCj/p3zrEMuXLRdvYv3boXiCGTmcL/2/Xy5OVl45sF601F54CNcT//G1+qFmTB+hdaMKxw4X8z0fdl6aWHhTGk
hBBEZMf5zrdynrQ97sxeIQRjhFGNMMIYrxvCkB5fQ/7qe37//zr9+Jn7PM+x1ahRFVUVEbFE1NnWMgPB40xhVqSAlULw8dvbTLaa
PdfidiEvZoXn/zG1DOzN5b3Ua4xMlSV8BBWp76ACpmtmL9hQ/2yfAimkXrLUWGHa3rnp9yU/+WERQgixFmshy4rLOTP3FQBCSABA
CqAOwG1cmJYYgn1liRQkInoc2Ix7gRFgekOMhUQjYkYGi5WiVzNERIpcHVLkGZWigC8yxVeWmsfmA8InnxH+DQVEaMQHIiLkiIgh
BgiCAfgBEMAofWcIkEAhO7wDBIUKA5qJ3ABNBmhkrlYijZLeiwjAhrU2b7dlp607dQKAAaAY+tOV0+sf7ckjY2HhDuP/O/x/eBad
xZfJdXonW+VB4UhEE5bynBfCKBUMEC5dJ48pZsTey5xKFnAtrAhFJGK4KWOkjcyizSBDZ7E5bB5fwBfxLjFLdIkeeYw8Ts1SJ6iT
tEXbtMMYdZkASFkIOYueTc2m5ZByLpSey8hl5rHy2HmcfOaJW8ArLCoUFApxYrykiF6kKlaX6ksNZcYyE4lOUpHMVBfNQ387AsHF
v++EKCkVyHr1AqegsbG2pUCxu/IkNFRrQfc0ywzCR8GABSJAJFpc9dcAOadXhgJyrkBLAzlIAGC3i6zGxOVvQwPkt9ciQLgqzyUg
B0i2SuF+AapMDYzLkQQEQIAzSJLp57DdoiCZ0XlE4xFVWxOAOHnSDZYQfv/kWh0iYOt8dDBAPcYgvnDg9nAGvHee6G319Fw6ShxF
t14ApqUFlb1ttgL2zOPfAM3h/jK0kgrruFD//lFf2n+YnEZ+dDEKzROAA/eK1lI4DCI/A2AAEKAIELFnw7yzBJQ1mHMP8bmq82ak
dt4EtBRZMBPpQh48benrAAPr9EvISeSSJ7O3YyMyivQhdUgJzqciCZeWhYQQ//zU/YToR1xDXEGcQbyO2IXYgHjpUvoMog+RQETy
eh6ECaFA8BFUBIFLyUJA2cJcf/xbb9t40nX38nOP3bNqYev8ZGthDM3FNTu04eEd2PfOrmXnHLPHrVJab3zb3ATfvZaCV62a//mh
tBUAEH/Pa0B8Ny/sNt13W+cKzY7NntkypbNyFszrmc6lZc6wSRiKAPNvPc/RjGwYAvDvfdUXvdnWnuux1nZtF3Vmx+PI6R1Sc8Nq
qr7SYvTpsvGv9OdZvzd+KevhgqX5899B8P299L8vt/8WWcbzLB6YKjZ57996EyJw/B8gzpmlnf4Zux6ys6hTeEv/R7ZZG+CH19nH
FtBSJD3FSJMQVfFrXhLvDgFuJiGuAN9wgMxGQa3C2NkfIOgj/uANbrPZABrob4qZPoVqpE+pk8xC+pDE0gm10um8irJIzj0tZ57f
BRGfUzZ8nGAPmXgXYisNU6mUEMkzea2vLwh57rWTDylTh1TKXxdB0DVQV69aMp1/aw3GxXkwC0EON/pXa4KQ1kM8tWftbyYHgevu
FW1x4bQdbOFCw0ZhtcSJ7qnClDwlh8dMAwLv/Hduy8v3hK3nhcBnb/tfyxcOq0Mp8tlnQFDqdHg3r1cAfnMAwLM7EPdQ/2ue8D0F
PAk2OUXYWDuTHDWgMhhmta1N13lMq0TkhCor+S6Ny04Bfy229MxKRy+Rxx+7y6BZJG/nQYD7AND/vXlnU35yFEehoFzwE7Wf/PvA
fBtk2eMHmPBEPosFZ/jAosXz3J8hPSWdHSLO+78mWxVMY/ut/3jA3XlneZULaHh+fYqgD8DfTxebMbFdnImfcEI0Q5MTX3e7zsiS
Jsd7alYOQFii4zpUzPGw6xrsTYhuviWFnvEaUQ80ZqFBTK2h5XMEgH+U0xzPwCu6k1oKginFpHbVhc22fdfNr+cmlz4Av/G9eWe5
la79xCFuM0PELUpxM7UEqPRDIXyR2zj30OHOD5Sg4xJn1GmWPuD3KkGGzzAcxoHYx2xUoAWDMnl4vu8vQQSw6Wkmsn1UOVJL15KR
JoBTBgAShYBsvij0zcGJKBT9rVAG48KL/4CB530BE+D/me/3EC3AdKGXRcN8MT3TXfRKpasc6aMGQ263P8c/9WSRksR1L+TMh2+6
6dRuRfmts08hzKS0jClNlnh60cs1FbdaOCSjfNQ0IxvNu8vmUz+XoGuuO9NOe4akL61zxMMB7f+vt03fvI8C+CbvE9D/rG/ODvX0
c/Ud6sswTeN8ws2e8bhlcPUkbcW4lyXv1r/aX5vg7jfrJb56qPjgQ/nl0xdk+NfmKjdFhX+FH3i30qTl3sA/544+6lFoFN6OvCWk
LPN/Jv9eXssL7jlg7A3wv29OzSn+Al1vZKk+XOh6xrmOrT6eRs2R9T6VtHo8fq8ZhmkyJynPw1H7CtlkGjn+Wxf+1x6osXjKEoR6
1+xcLWXOybaoe7M7v8N6T5fyms+5aHlukBlpw7Oz4Q3JGrbtmc8UJzL4GknWlVGXtQO6052cJPf1UfHop3865jw/PKRZvOHd2BFy
7N1lr5akCu3Afby/NbSZDtegzHhSeLYWjWHJH/3ILOXUdUd91YXGmYgGrOwhKGNyr03YZIYm9O5zUI6z+OwddYE6Jxwqrn1wUB7T
kwx7h0wyJLib6Mc1Euec9HQ+coizHNBPZo+W3+8h4tj969t42NafNeca9Svwxklrv4+lNJp4Zb58L2O/+Q6e8RW1mHliOwMpa878
stFKa3rd1bSQuadHsk13K57NMlRWrk27QVbPGc87Z2rpHqvEqlDjb736S1GeM68uT0KvcwjFgqQd+0uP5ue2ifr16+/YGJyMRHPD
DGGPg45Zx94MAzJmXJnVVDWOE24L0rPcopJforHiDq96FYvuNUmaiaQ43719wY3LfZIx5apcJcoojYkk4UAby0ZbC1q4l3PLgprg
W0hJ6+cH1eqzxIRC5670vV3TNGW+FrZt1BFeuvxFDVZyLGw9oLBvywQW5XtA8DPt074rxDO3p2nfrsmgB/R0crv4qE6UOzXSP1cY
I8u4Pl3WiLsXZ+AcI/pEqkryLTuftGq10bK4t1035jHYbCqM4oMhaYw3l3pYDt0uL6+1uEdTw4ZDddIfbz19b9TIFTBzcvFvrB4/
I++yo/kxykYcYLy0fC17U/jURAb4M8IKidvu1VebPKykQ738MLjir4Ev+MxPw9zYUkAShVokfs0L2dxy2CX9N+ViRKwcXSJ0GKwP
V5HwhnRS/PISLMsAMiDHS3H63Q3PTN+B1bBHs+VhKKMmzvXBqMD2pXEQb4Ir7jo0KjVlzxXEyLQOc3OL8NFJWfVfBiMf7vRohWab
V5DekfhN3vuZny9/yBf85yask9FkqvXay2Ldcegj2JM9NQmrtyMpE2eSdWqehQ1kRk+8sgZM1i+LESZL3bdUTtYEvXX6BvSRszDV
L6G8Pbw1MlEPhb0LxQQKeQ36eowh5DrLlap1A3kjfZ4jX+5SCpczBKepcuzH6MO9KN7RvioEeB/TLkKhKURyFXMn/SRMlaVyzi2E
KnfyKpEpkvYfSdqnL+rY/22EvGmJnlEUS9EJ6x7LEElw/iX7mwz0GrXdyR4bj4uTrZEDbd70T6DwDOcOfBRS4wMyyoIbIYA74GKi
fV3WLnnK5UrO6tb+JDlnWouO31Mn0aV/hCE5LJG+lCt128Fclc6sftTkyDT5w3ni4GdJeiIJGoWjVMnNbh9WyZFzxyYZF26FdeZK
T1D2pqdXqr32cP1m40xJa6cBzzXstykDRLOAc4TlqCcuJa3IZr+vTyRPgXYS6ZrI89wWXuRHcEDrtjXxlec5Z6IP6cGtneEjc2fH
I6xvHGmYy8k7/jDXzHz8WX4EuEPvj3KgN0uYI/7Iu9V5O/cD/qeM0v33cQWkIyjI1e4uR9GHLZcVCmR4ZPjZtd8rFqdH5chdnvA+
IeEqcyMvrkRs5kQmcF/hTAat8qjjvniKtC9Yc/RlqYpdR5t73inwaY2ziPpgm2rW0w7BHQmCQft5F4OyOF5+OWeSX6Z8EKrptOhj
u/eXUA024sbCOTmAlQmye3kqZ8v84znPXo8K8dYc6XepI6CHrB0cN8CLK650pHSqDW3uEV67MD8EqdTl4ocGL1dQo57O3VqO93Ls
ErBe4c2FHYwnyXWmCI5wPGNyOUcxiMDM2PGlPKZELI2SujXwFuOLqAGywSvT3dWm6TW54y9T7l3ML7l3T2xDR+zLtV60TnZsirKx
R3JroTlECV7ZW7rFfX4ZvO/uu3LvHomiPHjP7SdRGeu2PHvUxVDUQXeaC/OwkzNkSVN6m2L7uReLNuBEaJNxAiWOAX1sYzyICIKD
iTT5nLmT2JV/+PX2T46oabBPcF/miOYMDoHLGJ3HyLAvbR0oy9Rp9CB9Z4ua2/t4lwaW0U7rlQqinP/1ziRqggfP3313sa7VimxT
8bJFsycrwDogPczfGfeoVT3TE1zPkhoYKImerCHHir/JQ0rhW5Oti6M+optnss927EK9o086BfrLVKn+vtRvf/eJF62F1wd5Kv+f
XuFrRk+5n7C/smhB2Lvbl8ajgJni3i/vJHisGrRzJ3Va98I5TysDvxWFWtKnHPQ+M5Gavvx7RKPc/XmNJie+/688/fnrnsezP/Cz
A3fr56oLRmKJMBovGTHnsWdfjzZHPz12ZFwn9iHsHXZeB3xLhm9Z7idktvscV+AN3py7c7bqMBdLZ+0xfsEVggTuMlp1u5pcoezB
+RpetpulJ+wwbtErl0rg+Slp+Zn60m+HvQu2ACG3oUlW7mij6GdhV3seh2zEjniHn9uGqdAYtul7R2IOzOOdPV+TdYu4R0RjIsmf
w9XAf6CA9+4dfVh3iiptTACJXaKFXI6PQk9bYo29VtjhiBJWV5Rr0GiTZq22aNepTrdHdnviO/XeeusCDN0LsBGYfS9qSiU30KpN
IxNcp5Ixk2Rq0bhM46nCJBEyJIZvQI0KbFajnGw4xJQUfDSEVIpOQeilIIWUkma7AoFA86zfoRhGHAXOF7V2EnPJVa5jiHABEqbD
Nx3gfH+837QMCcGSQ8j+HCRoYjFHXjVX8RchYCGLvgIv4I83vBgGIGck12abOuZJQipQl5Ny58GbD6EJA8yXUQmRkVJRBip5hnIk
7czlg1AwPkHPiwmh/bjFAlPypDm0bbmy79AUpugp7ESKwhW9OfZyjYqBZG2NKEPxYWJTKQElBqBmvoTMmaotrhc+OswJmeKQFwI6
QLYmMVDDAffImHHgBw4jwwoltxZ8AlH4lpgbsByQPI8LOBpePjlnEi4CYzkXQYKFiyAy4a8NIwUAECHjQgcuEMUylJb4eHDmoxhG
/BB2c30vgbHT9idKZgJA07EEZ26FK/JXRvlpjXA4vPJEvNqzd7U6hYF1Tinn+LwQDZMUAZWCQsIiqkRVGzBo2IgFllhqo32sTjnr
ohatu3B0eD1wc8tGSVEAWHAOjwGgiqYwgBYggMQsUtOOuihFwZJ9zZHtq/OkCmjSTe0bAmpboSQAMvlfMICVGMQQhPUokVXGgNXY
ip24tHaeyF0vilTYQi0HpmI6ZmAmZmE2jsGxOAvn4erXc4HGJlcwKrTxVK7jgl1G78ExuoE38ZaF+d0LOBjJP5+nM/RkQcAUq7CB
XRFMjXIbeBNvRUA9BiGG8SjBfMzHfMzHfMzHfMzHfMzHfMyH/Eoyec5LlnQR+I6ex6GcpAFZBjJIxWixVCymYvSGAIzayO6mxxEa
ecJU81d/NgSI21ZIKOi9p5aXivvrcaAJ5Ai2zYuPjiYO9AmbPKT7oTPaN7PLGCoWcE5jdQGUlzs8o3EVTP93Bs8DBleYBEHrCscK
qFww1zRxzVYNgDkaEykA0shFHjg0JbBExAzCBPHeKV5fxrErnZAZbF9PlIkt32dbcjPMyoXEPdKE6NVk1hZxAhSy3xDJlIYTeFhK
FQ4TB9s3T6HIASukTgMogngs5OC8mEZGf+WcfgrXXqmMtQDnTntzrMWzpGpajvQRiGvpfMxd/P1M0j3SKcqkcLbCVoCEc8qRUcIP
mLHdtOU+Q81pr+IjNlxBhkkGyeCQYhtciVfutiX2BGwaufQ1gGhQA3wci2MXMsg8EbayJnrKbEYqkDlL59UQjc6dY3xHyv071yej
oJapxs+/B0eFRSIs2KSIW2UXbjI4DJJ9GY0UKb4I0oBDxCixOzMrvK+tuToDB30KCrKFmOszd2E/KAD/dfO/01/5geV75m49m39f
iX4nSbhVZHBYYM80F/FOmThQcSSRxiGyyKOI40CO3S+FQArIct73p4AGIDepZ/MB85PPIf+G1Bi+/xFRC+TiEedOLE3USQajpE4G
IEemWCNGStJePdLc+sqZ2MFN4a0RwxGlgNohzrpwjgYyplowJSF/WkSlt1BwIHbP7nBqlaku+c+0PvEP+7umiDEAjldLiEWCR2f5
2DIMocjx45QzkqKPrM8w3HiH50xdpngkww9IIgCmUnVkVwtzxh3qzITvx9MdsXIBIcOXCOXD5cieAYLz1BaUUkV0I4tJ+BJtKaC1
zgaV39tJTB7AMKARzOAECYeniOxVuUNu/CqcUO5vUhGHWY1xvok1UFnA3XpwhwqIqVTDD2L2jAitF4tzJGqasCccKiUFd/9Vh7W8
sEAKUcIYRHv83UnDKwSAXABUAGQQAADp7eBTGcCywjMrTa4xtcaLG7y00fRm67bas8f+/d484uJp757xwTkfX3T1oquX/O86PQAY
AIoEUyKUMdIhukSPOklbjM+6rM9FfHR2j7om1eWm0lQ7Wk8f6ENjZGXmmjWz10sirD/BJ1IavsxMspCsZDvFQXFSPTQHzU3z0L10
P2P+URxgVDBDrEpWkB1hV3Gi3GpeDb9OkBA0CpulXfI+xaCmaRWc6HPdZIXpRgH8eLMBGDpz6BhC9A9DdhFSYMa0ISEvJlP7RwLO
AP2Ywrv/zwFyeUzPAHoFAKBv2gJAi4AulTiTwGtshO/5mVkd+6vGE2teH05Kw1uUZAG12gxJAQCooBtorEMmIMI4JKqZhz9wXtgH
2dC/L85u2c+7f39Cmx5AlF5uDcXRgZhyEPOJ6+8PuOjd1yAaoCT9RguKjz1BK4B33wgh13lLA+DiSFlCfM/I2sbdgqkAvlohf5EK
/YswCkxam9rZZ30xiCAJHmF4RrRn2ntbtU3btUO7bY/sbaFep3ZZV1jJyDxNHWUf+qa2cTAQHcEdeGfLtn7mlj3M/qkD5hL9UrAj
uzPHzdo/v0r+EPmDxxmaEPwt8p9AP45+6U3c2or+F/oF9L3ob9361t/dukBZxB4jyisGQLZba9Dr2eXrYPRyap0tej7bfLXHnXPf
VT9656EHWrW54menNLNqcNoZf/rdHy7ogzD4hERk5BQHCs+n4UpLz5uJL7/0q0OFFa3vL0qnRl3eaIlarCQWNg5ePv414/XFVKtR
Ky6pTbsOXboLRzHU7X+jLvhWh7+dcN73+v3gpe88jsoTRW577Zqn0XruL4cdibO3HrkUnUMs7jhgv4Mu4sBI3NxbCzgk6/1BSk3J
iQpLx52BkSc3v/KwmlFhoognXqov7z7EfYpJSCvJKyjqFL1fbdYYASFT2B/KtKAzLDErbhIbMUTv3wDYQsJNt3TrdUMPlGs0RmS4
mNkXTSfgRy3xgyU3Wc0QGhFCzBPDjwwJgJ4dflQoAPRrdnQ4AMmhdkzoGRhEY8O9WMytD6Fx4eFpPxp/ETW7RRXM/jAA3vCpaUC9
4BZdHwDyawbKJ6rtK3IIsKLtHYqO3e6mJpKsfKSXP0ydGCYiJwKsMytIIJbW+WXfKThZwLvIimEtl3kZiLi+Te4KBCyydTtiZ6KB
Trcun3SwoxdLsqiDGceSeWdHfpyWDJKgJOofIIf+i/nEgnqk+jDg8LukUN7szRJstbptk9TIVWyWXMNfyKO8uQvY9bxDjpZSiXSz
/6yVcza7kgfYbV5Vch3LzOEFvEEd+iy5gGWOsCuXyuXBm9vXKUmkG7MavluMJxWrfKYWuN+Dlm2c3SgmYUaDeLs9epyqcGZNzhb2
iGA+xGbBxmdhXti9xXOGGPGLnXo9WRYVHEddm3OInbs0WeB4rws4yCZHGp/DAnY8gj4vHzlBrmJX8DXGERSOrpGKSUy4DMO+Jpnd
x3JifL1WOquErJSgY9oRdo1go2u8Y6sgsuZsdpUJMXBYgcI/bSY7o5adyZzXTJV+ZlnEZ/CfGF4d4usT5PXMxnRd/6x0A7sud33L
ZlUStRuYpTkb1ItozpbV2pIITGC5XCJwiYqS+KanYcgW8c4BOb58AasOABa0RnMcu0Axluq4Yei6KWQc0GwbWesrjxW4Jy0r4U+/
jkvZwoCsLcYW3uh2Hl9tUT2f9HBeb+9Ax48uK0BlE0OSCla5DluQ+mfEuup2mu0YdjFFoLv0vQGv016lB792iMl22fY5Du8hH1k3
6lz90g8Mg8u7hQ9hOZFa0FS1wWU87MkS8rHO9q5PSbHEYklmuoTOZM2B7Hub6D1mtUdzzTXo9EtSQoaqKk2MAbk7bufOKtmhK0B7
lOkXhtfgf245NApHN4xsl2Vy9xOrPuVXjCRD6zeQm5yeoeGjW0zTsnx8evrOUJa5d6cme5k2lKThpuN2zQB60rXyGRis40xhW94x
0zA2w/cLn5qWYy4Y3Me6fjeoBHpXBVSJesSVy92vJBCcv2xSNyrj8P574F4txff0O1RGSrn9Qdi1fLqp4pyrX1nkJW1ce5x+hphR
wR3BM/4Yv29Lb9MpvIGgsWanAA7bUjU9pJtsNml4K0j9ZjB5krNpehJcpcqeTtSGHGMwy70n0+pgomDuBezXqSMTe02dPQRvdi6M
odnxTtQsZLfZzYG6PzRoc9WBoa2cNRbQDqshPF8AkxcCgZrMGwqOvFHUdbmgoHeJDZ5zE986sFl4Bt9VkY745Dw32KE2oS9kHfyX
E0qLuzFQNrbGqr/uy7zxPgpqKi2ZI0PHysSp1bjLoP7R1YA9L3+GaEvKqWy7zs0I3ZErvr6mUgthNRz8gCBy4L0RoRSLbX1Tfl6+
j5v/UKa2SHl/Na45VgvIS+QcQ+nNC2tp/XpO13u3jP15q+G1BoX1mQudc5Je4w2vrhtv6bpp0s8cWeHIxhLge0O+oKsiVGJDYARF
9Qrm0swvTmFNyQUZidIU7rM0HbmixaWxpGkgRr5r1MwFudfTVrpmYug8iJzeL027kUOwugX/4OgVB88/z25NxgLpPAj4p3nk3LFA
4AHyyGWFdMrhQNEydwkPmLXj95mgpWBiprA3DZBcT4itPf3NZeO7wF/ztnMBWuRQCfr9CpLfL4GyIuJVaEhEH26pHCGQlwNK0J/j
o7AeqLbGzGMH1NcNabTE+YfO4Z4/xaLLW2FfGJMwpnCUPwvjiVub9BTh034M0vuTsSCzr2VdE/f5+04NRAFTTiDQX2xGfSoYMyP9
Xjt8xDeF1Ul12zjyRI0GNp3ECQFlRK6TJUTUbZApWYyeVOpape4p/OExfeBuFuYHjolrWVBTPrG4u+xUhPXw+D78Max5K2ZG9KPh
I2GDckV2kXosPDKIX7BNGU9klCsQG13BDz+Q8evC0pZUCL6KuWzjPYCS8BoeRH+EDm7Dpm4/U7lHjvVDV7PJrb5MBnSNuobcdkuu
/4QvGXs36oi8USh0zVyU3WbPh5RYM2ze2r9pf7gwbQR/JJJMig0TPjiA4Rg7DQ0HExLB8XW4dWJv9ztsCT6f+/sxEbHY9pSgoINW
/xWVEE7Gj4fkYCAvkPTFCFUko6yihbKj7FDfW4dPeLaVsjQLRqBJCkoVh3Rq3jfbqSVe3DeyZe162rD/yhElZtvBUY7extf3Tz9I
9YO20jU2a2b6NCKI9coTq4q0YKP1Z+jj55i/s+3Jk86NlRGK8yVFM3FZ4mx9/wNwbQ2W3MFPTSU5zPfDT8a6XgfdH9WQOxbJNSh1
XsYxVHq3YtTsOpE9v+B8f8pG3v3JIWZvdXUwvtVtPqIKL3rRrRInm4+plZ6P+XnDiyNBcftBmUrhiv4uTsfYWw8fBL2t68bcCNjx
rQ6pWxt6gs6Wjdk3FL4GeLTg6CmkDbbDQ9KqG0j3U6nSrKd8hXGvzm0x9qAMGo3s0vzq8XYrKd1WspDMDlrEGZpYWwjntjzzk0Wh
l/hPHVYzB97027NBNxsI/1ALIHkjHYB98ajrBO92JNla4dJTsSRBArqhmUqkWfra11LBOAUZCguumyGoPLOkDvpzABjbVYqdfPAE
7b8YaH/+8+dVZEbZQ2K1jXvDL8RNNMoi3UQ1/XB8XDVwawR6rdb7OZhQ5FCTtYvfv/PKdWw5KI8By//gAdJQxkmC58RveFEn0Opk
Dnl7c9fU0a38Dy+A/zX2NSrB48iuBFL6onDLtiVbBpNL472z6Di+6aarYTFVIf8vnuaPc9/zNiN1ciunwa7NBhv2ZoLtShuthWDa
pa5xrsiDniZxvrCVe+kzdG7SHsgh5y9LA+6IfGITfclTzf9JpXdCkuIjize8q68/QpYTo0vWv73BQlySq0qZgarBtGIwV2HGT4z8
+ZyRNewq8Zs42RBfjO0HaN+jxGkKIF4hhvDRGizyK872jrhIacEcnxaYCoQPvVLwLm2003RtXxbyy0+wpyik/ZlMXnHvkCrlz8Ka
Vcx3anjg4KKMdSPnHSsUulE/b6r0boiuv/XO86L1lr8dNqa9m7oGt6K2GGy6nbYOacKdUuLyllv6G8Uno3M0Al75l+KX1Sbnghwz
OpxM2/Y725PZI5BTtkjR7FiR+a3k6+oKS5/lbW6QGAldpbXexcK1/uFRHtGXCEE7IrWSpbB2l9IqIef6B6NfUz0uSei66LLdUkTO
6sTkFxYGwUJGYqy7SCWxwhmHAYgxNNYamWwecdF1EKxTLfqSRetQbcHfr3mb+Czuq9p3WMVAyf45Ji+pG8WYeWzwSKJNDTsWJc1e
bAyODRyOx9UwuTS6HowMfwVlnHNewor2KLPq8fc+dXzoREVq4f0V7UIDqVqTp5TrCwHsp5fGFobn/aa9XGW4Mtwo/VuFs7D0crJU
uUQKEVRKiJt/lajUIirF26opzsSXytOOlWiDTWLUPJTVXmzo3+LLbjNvSCGnK7Xl6TPDfuKLp4NZLNX/uyeRDtASmRBokWW6Xjn3
nmdTcEMY7vNGtpXCNIH7AovmUpTyYhFSuyzgQxczCQE5mDYuW7giW891X0i0UPJ3YuEwVt+B9oYbjbBGp+1lQToNUJNbRRnisE3Y
Iu8z3h5LYjXU45DICKIuEnGD5Wd5OcP3gfJF3/+iPQDH51VXvVzlBzoQoHMsMyfTaPPRL86gQq5WGDahZ/B66imIR1l7dl6MIxnM
NNzeU5MbYWc4/NB5Lgs9C9nb3TPF4ye3Kl4Zz/m2Dk8ti3xWubRBWfrZUp1nsOjjRVW5ZmJzuRe65Qy9u/mHv36o2L2NqQL+3pp7
yOVlV96HzXp/xKKH5v4EMHToVirQ0tEbj7zP/73ptfTP/hNG/52fPVD56GJfxDiJz4Y4SX909ix8dbuJjwauXjxz4vU5JNvakDjq
2/p9d1v7r7//75+/QOuaIpFdYIXgfczz40fjY1sDU+RXGb1hIzbNgYhEXbWD8a571HvV1TaXu9pafY/2abTGYbHW2KOfgkV0w6qQ
Y2tPJWOZr3qg3GEaYEw0a5xrPh4aSJA0oWGH+rmm5saUryWkaiAvG/pojZPYdLyXMdBbd2bX0aMHQpzxcGQpp+Igdc7VS3O6KYOe
DTMb1s4RyDF4L0qvh7tLY/UFMVa3Czapd8lpMzD0z5qmUv/1Wv3aQvAi3Tld6dzaN7JrtSxgzAUJzpkzwT3J07xseH77i7KGnG2v
FR6A96FQe+Ez8D44F3IG6ofzwQAFz8Fb0cIc1qNlX8iuya0QG57W8IUBXt+Z3BrPfmHfKQix8oV5A2qn5p/L8wPcBpeZReZ07POa
NTO/QMwMYWissviFqpnivTB0fWixfR5HsZQ5OSfeZ1cm0aoU0WCNQjG2moVQM1KGlECTWidQ0OxwNmrwwVMFhBLpiUetlZSUFq7M
gMW4ZAt6vW+59fZzeRPCQaFGU7JVEHKXJZM70Ucoum4q7NjaXclY5q3uLbfFV4bsWyLKXO6taWylVw461M81r53ctbTi7yxNM1N7
wK4jR4/tn6qDYleUO+Q62dRX+l9x9VKdHsqAZ8PMRrWR9egT8OPuwdZEwojuTwvjACp4raa6wu+H/WuuWWb1yKc4kRdv+T+/Fg1s
jaQvOHcpWxnnfc/q5+tO71EqMFGSNpvq1OJQM9s2B1FbFvV9ak2fQqL2SPo/e9VYqtxIZwRQjR/X1Xg9bvPJX/cxENOCqkxX6aMm
t2smrelestTW2Og1SOyqioxEdk1WLOzklNl+CjuLDZ3Ud5s0rhVpzTvryhTKMJVv5SuMBmdaIrspp95nZZaabkdxgEzBc/DKv+EG
FOo4TJ7k1N+Om20GbWgkGSxlLaZt1phlw8K+kZ7e3pGFG5rtb4uqFg1rgZtCf+EoWk9n7kSi1kqLN+YXbZTuQUErcLSLY1R8AbgU
fNL5YFZxEI3ao3iwuejBeqff2kq7HeHhZsZxGL0xI5Un0WjGx9it1Tm3VyvnQBlvD8byd5j5Sh/B7kFCO613xZhbYutOCFqLjXyl
h/8OJ2P2oBCXLD+55T+5ky+BYgqeQ9fuml8bSZ9BQq9Zf7CJfrBxjw05kZacX7umNh+Yubuc2sjpZfnH0EquQl9oDpyLRe9X8BnN
c1JYOrrENVbQy6DQGjoy9tH4BpWca2LTXOV9NqleQ7flDi07O8J2NkyG81lSK6XMrWbB64PwPduKnvndpAGPaL6TwtbRJR1j+d0c
CquhI30fjW9UKfgWDtUnTDoUBg3DLuCTLpLPdnnMKGNOgaHZYgW+yUWswqAkFbUP3UJp/kNJqjRzRWKPgBnVIBtruyMkW25h061d
DvXgo2ARL9wTzPZnoV0NUeBDW+I2DLorIlje+4Y50di41WKIq4Tdbpeop05loIrd5YxaQ2N1l+/vR0eNsbGmC0hoc0Ir6nXJidHn
/aUiqgf3jQntmP6o+fI5F5YefyHPJWiM9QaJ5y5P/2jagTZ948EBNK2Pq0Q9Lrew2z5vg6Xe+jd6aEp6gbvQf9WnmIbCBLS+XiZq
sVgkLeJtZRC6yUL7m9mgK3VvhejpDfqXr1XXvrxYBFffndm22PXpNuaJw7cWChOvp3tHksUYtCcp434bvl1i9ZObJW4OI6Ssqm72
id0HK6iKRRuBC21rUcq63C5ZT6PGwLMVs3BBCXY/epAyiFaTQhauWOGT0GtUqY2Jjiq6OQdny+LjKiJYHATcYS98HII+yapmmZFA
PIB4sWcNgzns++HnocvGWTyJ3gtBe9Fjh/NAaaO4kfi8kaWY3FJx2ldQ7nRXepfDNxtsZmO9StRhlRDDz3nLhOYG2010r11Cnk7W
tw58LXGXM6Lq6poOn9jDZ1Rp5CN3glkpZ3YjRlOv0SlcdIpfTbYkVuJWW83u6lofIq8sgjtOI6fh9XBbRllGZomO4V6zHswODF+j
dilxM6jvvzI/aXnpjxV0p52cepdOUx3ORJneKQfmfXd96DMYWosdBj8Z876eKV4Jod7Zg7o97//zwA1aa/LZi1HrAvVfXPhjJLQc
hT7+SfwMaBew4MLrOotuRhODWrXepTmU/nt1ol5sppN8GhV7JFad2T+xmVB5InvCOhrtNml+whjaEFeLul1yYkym95aVNx6TpyzP
H3cx8Q5J6ye7NDb6/N+Vad+dnrZoljc729dd5VWFpJxmO3Y/uo/S+5uSFDRzRTK3hF6jRCRqu6IUE/R+un8La9jh3mCWPyvL0xpx
Bc02s67Cc/CIeQe65nVXnUpEhD3xvuDXyqb3+g22juDt07ngVqosmPsiiehxuatMu1Q/4zvytJErvMI2ccq2q4eZca0Odcl/cR4+
bEcEgtYseD34neYGC58zsliT2MaYM5eqN5Wzyi7hA9nfHChnHPCUitg+/MkgWzl9pukNfR5JbRSxy9Z9HsjWpf9erq63gSU0K4T7
vdHEWoMdQFpzS5VGIYvkvusv/Iub+7P8kepDAi3Gd/mjFfdA8k6725TsqeHqCGIyPXZx/PS+jGLWj16lQSem7XOVgn9EkJFaahOR
/TFghX9CuRUTz8/6N+V5vF5oUufuQSGmUKmO+pct4D8R6WRQ/GoS1izFLrXdaI/GvanN7IW8nJXh8xDDrdODfxj/r+qrR+VFe2HU
pPStywWnL0snYXgqTfbmqy4M+IqC0a61ryo1u5GoGcaGK7it511oNBqv2nget+WKYgUML0inz76qQsMw2rX1cvGOyyo0uI2zO23B
ya9wh75YkLYbAb1u2f6f9O3/sbwOtX3rgRvZxx95l0IHv8jQ12O5BF69ilqXQTNtynnn6ii0K+dfkU2oUN3yGTCcu1yhDnF3Yell
TSFoHUqN2ilnW8r3pomys8I3AfyFlsaJ7EqVayKtieXL51YE/TZrxB0bzx/spJvNZbfXOas6eppbzlv8t/Yln6Z9UOK3NLNlfrnR
Uvd+mtjJZThFGkGolp10ubCvLpB61shkDSMyf5R5zHk0vA+di8aKnseBbw7nzetMXe/zyV2cI1R2gKYzEg3SlYSCEhrxzedK5dRB
asFlxbJjDnVDuwNPzX+efDArE5qC6PPSYPCvXfQLJCOHSzJcoDth4HKi9i8s4VUrFNU8bodC0QF86MGRNw4Pize3+j1Dw68dHRJv
AcRNT9Ru2L6jZrbBivXbt/sVoE7jk3tpFP98U2PahFI1MJVofAYJnUCvnNwyh90T/j8q1Sn8EVlQnpRa/DafpIrcN3SGd5KcoKGL
ozbEmDy/gokPSCr3f/nHspzhTTHSmgHqzkoOawI7eLW+RCL3kOgmgaPWFfP09/Z3iRxUhqVcHzC7RdVlweaPp12a5lAXU6mLMvge
KbvEdm4WtmN8tTaVKJzggV0mPoE1BvgkjLBLnPctr0PQCfS9ur4+OHVr4PXFn1ySaT/GgBit7qfdMLGdEx81HUuUiqVeFtMj8keT
PnGA/qV0Nwo+BXejT8A1dB+NdkfawXqhxlArFTYYdeJEQgYMtK/LK59pryE9a443lGv5zUyamehcc645J1DKtDbaRS93dSE8smh1
uVwXl0oSep2ksV5moIs8HLZPLDam3VN0mw1spxC71LLARsKk3vM3jd6LQhZKrSulM8CHdnWwZUF1Oc1p5f2MSsC6anVKaaCJZTI3
sgSuZJZZv7uMsqLCdXZ1iaqd7aIlGpxud4MjUd/ogDem0RmPyH0kloFrqXOFgnGXxRL3AKADmlnyRs+2fEMZ09ZwI25ZLFaueJkN
Or20IS7TajktqlZ61VuE0dveIcnxVUbLTJ421yrb1xTNwTdtwBg4VcKI+BTRfxJVgZWybGgdbK/LqZBN31nIW+4RVR5DIgZtyC5t
ThZqHQyamN1IKGaamP7xDQ11hlbYn1jx3SrR0BpzPokaO0cqKzbkTL4Mf4gZ/m5MM+Uvby5edXsi0VdECbFYy3hSeB0KSj9PDm8B
g3SJtbnMqOQzr37OCT/FpopOAAoP9d3H4JVIZExyPN2yG1lTyBLAa1GpeRK44XX45V+h9v+RDo9iqjF/sLl45fcT5gYi288r/5ZJ
eKE0+AYyvwl+PyfnE3zkzB7U3ZVl1M04Fs37N+Bd7PC11dtojQ6RuOS6sSlt1ccrSlLy1fr6qjJkjGktUdrsShr7k36WicvTw+ES
PF4CLMLQZJr07SW4myZq8zt0OZRaR32zWzIDmrHJr5SyW9egph5SxG6FVmuCYsrDKdSaVrY0uYORJJyl0WaFnxDBJa6TTHZwuY5m
ayc4jEveCQx9hvaHaCJynlNxSLrD15qw0pocItrFEbRmsYw8rgHMoSTHXhzGSF4+8QdBS0ErzghmZFbq5qLMDDFoT0/emUlrPbwj
g551pYmejrUgs+U+wdXN2Ii/H/bWe6x1N2IShv/A3sJitGlr4eWpWx4lryb98DV4EoEYKdGu7YeuvPxlOL8HuQCmZhroZsa53Dt4
gVmhFoVLfRM/7IqpG/K3MpRiD5ll5JQUdubfW8LgoRYit9I6HzZOjUhvs5gUl+37ytASUBzDApj815Ksm8UGEs8sU4tjJX5Oz7t2
WJdk0kNSTfmxMY+pWeV+brlXwOX6/AIRP8Ap9wnL+V4/D4wtG0hps49YnpuHfYxCPcJa2wzh2rIaBn6PDlyAMCxohxoHstpsI8Hn
35JHKNgUTsgGgcyBAShqGEEMJx/9DRgU/Byn9EBuPXQhgoD/i02KhShoxbPWz4pL9hE+h+EuInHzqaIdhCdPZUU7c+OoY2EkZtEm
hPNWXPrOeNlRwhU0/BynePfJkv3yOiVfneL/cQrKPdZgp5X5P/74R4AH7jBGUk5j19DOjwIgStdC1XuoAdIDX/1GAecTdBWJfBO6
Ab3Z7HG8Ce8P1PwZONzSJnjKym8vv9HjzH2R9XyJVXb34jg5wURblb3KasleDaZH7J0X7oLbKr16LUmIJmqv1RZrzirq21Fec/Fu
hKCNd6PXmfsy83nw6jxeQCGkMCUfQXNIaB/0kYQJmHV0M3R8VEejy2vOTyXWRHBP4SLVRYj85jxdwkYOAtSeP1LIzib5oXxEUXWy
8KnCZA0xNYqfYzdDm/GGXAJghnOhfRByDuJKmSnMlQwwfsc9CbnNwLjwR+lkdQrrfxHLLBsnqi5wrtJ0pS1ZuSXO9i/c28KtzX3j
6s9Tgi9L06SVL0mOJfq8NttztmftWqAb16e1OzPyybyJxDFJRljTrJz/36CcB01nESNI+BH8LRra1Y6EHqEmwE/769apOnoVW5vj
6s29Axs0tb1z1fEdnWHuWIVFrpBa1vW9HJXznYGaCoesP6HXyCyS55EYtyQXXoVnAZwMRc4uY+vU5B5nffil2Yqmvv0N8aNDi2NH
d9f1+54un5rMOJE59e0LkhfmCzxKTote96yy3Cvl1GuNKguQ0oYaBt8hLM03vNR+36qgOuksis5M5il8Fk3ZrF5zg3D5CfM4z4yt
KIL3wfB6ODerhuAtyWwZaSbuhpDLQlUtaS2DagvV0CSj5tz4bfqQtXeKoq409T0jeMLLvxHI/9H4aCuO3QSIq/Ac/KOsgsepEIs5
FRU8+XnM+xhXXi48B2untHngcaMsRvzciFdOYJuu+wrYHHNRO4vD1s3VchbeWUmmkG3L3PZjxVKhK8KQCCOEJ5UcxcyZpte9BQym
4Z3z4X68xMqrUxQKyfbK0UpE7ijjcg69yFzqo95ffL/EnyhiYC3BmddXhwLbade4pL5eMu5yS56pjz8jcbuNE497zu2SjMfrMRfJ
NMgPR/iDZjM44TCkTeYYwlrkz7HdHbWtI4lEa28t1YpfYcLJpw8P7ujBOSpiFYGKegfu6Z0Tt1elBXdbcT2919ntuXmLMO9jpvRm
tUJuUenpxIlT3D7XC2hoLVW4cO5ocWTPwbxbAwIki/mbcACcdUTtg5chrQOp0HLpHnW29qTLIWjd+ehys+FZOJYxS5JMIxDTko2k
rFhuXpPvmYDXPRyQ/HYmel4RcLGe/rPXk+792fxC3vMy6GTdvWF2hMOJsFlJDicJ5iH0N2i054pS0AnmhZF5HZwaTl4ODb0+QLkc
Oonq2HiuWifqsggJIYneSb26fAHqJJT6bF6wnO7HH69kO6Zvr3jlxzKGgfhLgYtXH++uIP24fdvtaRar4nKAQD/YgZoDXstyh/+3
FO9lsXHe52625LS0+EbeeuIhslguwuP1I76W4ZzJky8QvBwOwbv51EjOcHPe8IbHTgKL5Sb+/p9h/ndySUgiqJbLBdUhqU/sI0JN
+P6QAPFy6CTU9b51IX08qHbOnBmsqaO6dJUkpo5Fuq0vjdZmV2WFwna5NNIo0INheZDcRqirvaSNZTVhPphnmg0RsibYHLTK9Xpr
Wm12fXaNzyKT+RNs3bz/dENzoIi2tOuMC+HwZCtyHxLai2weYQKX01Dz1ddxHI4YR7PvHIsyTlNaCFU7rrbkuAkcRZVQ3gK7kSeh
dRByFnrzHblb896b732vroBd8uTYUsF1EXJaru6IEsyOOjrQy+WdgJJJhY6nxbaPQ8nGDRpWZYSlFzaQBU3Y2K4zwVIfQWB32h2b
TG/IeBQlR+nWuD4ZYH4dNLv/FLxXHYZP9dUjO5D3JceiyC8e0c/uQa9D0GRTc1eM3EYUvzy9/fnggvuyti1LB8/C1z7+v0T64w+D
2KB92LUXBWvX1oBk5sHAlZchwFRs83d7Rc1nz7W3ZxCiO88GbbCtfdntE+nD589PZhupOuDZszSZJ5/t6bTSSOZVM154ZrJuNW//
y5c+oSDr239uBBNtuPyZQiunRDEj5/rfvmbPQm3cAQS+znNkog68sse7z3L0n7HYcXnAyoNn4TmlOuZgLt7cyzd9vnHg39/hftpz
7O1M/NRfNtvFGhn9IhX30u7l93PxK//84NFeB/xtd9bAl45U9oVdCd/IBa4ybE/1Z++E70SmdzbBsfE05Az107MKvS5sGJS+qtN/
dBCx3qba+dUIPWRh5vyf0HVAyrVdPLoAK33+pO21cwuI1rfWuULdSTOtzlYucIa7W8xUpxaQqRGCVxHWRWWUJMGjiOABU8w4dlxM
cl4PRs3M+JoE3Z5Hbr+AQFQuOjyNtwaWVN3/ZCU2fPbOgz1fPBfB8hb4eIkW+eGZQu1Fv7sQa8rMXXzTbI+WfdaidZ/cHxw9KFUe
O3ryxEePKaWR0n7/kx1FVrAyXKrccVRct/FhXmo7Pg2q90YfoVCPosDgyvm4qPgjTnEJ8aPioo+J/5KQ0tL9pLJTpaWnwLaRyCmU
/JfRP7ML7OBzWvCgIX8FArmuUL8pUvjijUPMgCJdfBVzYLyIsNidm20I4vb29LQzG18mEp59mknhLH21BjtJt/9kk9Eq2ubq/L6Z
VYClyw+zaBD+5rNZe6sp03u3zgW3GvdTOmmtXxLGjn5yPyewxIqfPtx1gKR1jH8oXLlrUQTjjCU9/Xk8+tix7a/m5bt2XM/NYt4u
Lqy+FMtHTYLTk/cnrKeaM83X+92u18Z3XMjGU3LTS3Kg77dtesEggCGMn4pxZB5tgEs+LibNAcqhHGCPC0Q0Vo8LevPmqqnM3kUO
p01dvZedeM7Cmj578swb0yxLhETuXV2XFgaz/wvFCN7S+GzrLyjeL63WseAZf2IOtT0DPj0btmJ90CzyqQZLKmwwi5hMiwhlSLX0
z0fuK8D6wlbwCXguPzhXzdY7Qcf/fmYqB28NPDk9I6du1OF18fff9H98Fe7MhPjcGO7OBsxVW+rq/HCXT8JiE4G3U8RD3CmSDx2Y
g2dtplYTR1YBbPt3GNDMAWszAXzvnI9qB5zn2KbHYp7Fw33Hzn/imN/x8qe5Gcxb+NzI4WAOci3YkfZaxoDweOEnBx5VSLYfHcZI
KLqLRtZFqr5xEGDt0BJh8I9n6wP8cmBv8bN/APPcQQoA0Aid0gI2yMQSQyRhpmV6oHtEyqLA9gXgQKS36BQdMUQmXPJnHIQeXGtM
jQzYJW6iy2UF34eZGCIJt4UpI06Xzbd7TxIxRCZsWc7K3cbvyb2mCXgAAZ7I3aYzLaxyzuqgvYR4PORZXuRRlm3pUmTaYf4uJx7y
bF4sFTMOXPryWh/WZ+sLcfFca5Jlx4u/C5mHPMuLWXa3wVUCUsBDns2LMby81E77F6x3lS0Jfk13nzcAHnJdMw8OAABH6rEJIkxN
5KQNnKkAaGJQJVVRNdXQRtpEm2lL1dZDeajU+1JQwqwqp0JSoCZvjra6sJeYJmH1zOeuOWpwmgDcF5qrwm7drSLAm3QTb9EtvBu4
aw/eo3v4QD1QuXAanXzUjdn6xylxDbVf/Di+Tsv9f8PMBwfgtcmB0x8s/vHXfpU3D//nYvn13acA0QrpChZPJ2Fi8Z/Aht6N9sCc
Ah0ma1uLU9T3amoNbD/Q2e3ZLfDzbTGRvkOJU2RtsVha1Ap2uu+vmRVR87PbYXI9ZrXAcn7WejkzWVsulgy2Z39itcbAkhjImlqM
NYL2pWHWSU+ql/PtYmZ5Tvcj6AOdpI9oL3e2D4S2T1KfP2xwnuf9SB/o5LAfZbTa7123Zf1aH3ZuvaiTBlmVZd1fytUav8gjy6ir
l1b0kl66UrQDaemb/TTTx1Q9hV3a5/LMQcOTMtr3pdUNskHj22XQ/uqm1sonioxuh8lRJaZt/FQzlCjMMQPAJCZkIhqd2hZAKgSJ
ITt4Qjp4J0ZYNGnOTO0DhlHkV5T1syW2umEGs/gluXF286NVkZfTpdRd2wGqcu2ijE1GLgsFRo89NOfCx13PPrVmJaUnTSlXr+uj
yRh/c1icSf1wyTIksfbMqJzrA8MrUtC9m7QfiIZsKb804GNL98w85dOzZ2m10LP2OqvNw6Q+uMil/n36v3lVX/SvAWLkGGfe/LES
1qJVuratY6th2alpB9iwCYFBNCGGER8h7iB+QnKQBUgmUoWcQ/4KjYTeQ6lQF+BUuApuhxfDz8Nb4cfoMPoUBoXBYzox45g12Fws
DSvHOrE12G7s02nmtMPpeen09OmM8ozZjP0ZpzM+yriT6c68lsXJ6svanHUk63zWp1kPs37P9mY/m/1lDj/n1VxMblFub+547nTu
7tzjeWV5orz/5pvyDxUQCroLHhSuxgFcDq4DtxT3Em4n7it8Ff40ASYQCFzCEDGDSCUeJ75PvFkUKFpf9L/i8uINJeyS5aUppWOl
Z8sMZWdJGaQI6VUynzxB/pVST9lATaOOfB59J/VN6nvU/8E3gX9oaa9EThuhnaYX0Nn0EfoFhoVxkfENfx0x21lklp+1hDXHusF6
xM5ma9gt7CPsPzjPcJ/i2riT3He4n3O/5gHeAN4y3gxvH+8Ov5DP5sfKS8rvCFiCX4XrRA7RAzFPXC3uFs+Kb0rapJD0iGxI9qd8
pfw1xVMKnmKB4poSrwwpX1T+oXKrFqneUBPUb6n/1FRqDmmua/7R0rS12p3av3UFuvt6n35Y/4kh31BtOGS4bhQae41XTBSTxzRs
OmD6xiw2T1gQlm7L59YUa7V1q/WBTW5rtG2zHbNdtF23PbT9ZufZcXaWPWnfXgJ0UIQBD2xmAGAGGGVOKQE6gEOKMhFO3PgfWhOZ
3WmlEYtIpjD2ptjYkMXkG80dcAY4PrehqbmNB0Kcxxvh61wMGqjbRzxfHJFwATxlgX9ZkvYcc5Ux7turxdpfLfLWBFjstdHtk7PV
39cBC+8nS4S/qP989hIgn6u8mt+sPSf3i/S/O7+jz11UvLf+46NH4euyxfedxEjkK2voxyexAikhCTlzDNel5v7/5jFA/gumnLpo
KH7BRVIxDOiektKDDbGNUP5VWzJzf10YU8q+atxSrmn/1E3TF3S6LisDskHO+0cgdV6Cph60drJC9oX5Y8nhpk1p4HuBFI/M2q9b
dEYcO+L5ZIjBF9BTFvinJfEvwAMl/s63nI0bZ6qgpP+rUVCu/3HlzskKYzDn1wYbBB/bf+4BVDxjPWtpjwcs+Es5/0egal7iVe9c
4nMXTt9//ElYIoj7iFrAnVYSfnzvOGo0dga9cfvRI/OrhMX3nVSSJI1DJQQhmGPKBUeuJ1tOUGZps9mocLYxJVOCT8LpFI+xtiIz
BfLm86D55CcGHCklZowyhDlfSt6FhlQua6/QUsgc9MCVL4Eb3Fp9bdPhYVWJRK2f0w7/m3D1Cv/VS/+9qODyhba+eO6/gWk+D3r+
6ft8cCQ0CqJEgKm2S8nPQp1FNwbad1G8f5dqYYfIolZB8NAwBaFlDEk74kGX1/tGddNDWAPbgBwllKJCqVK/iwKyc08SAAHvDs6L
tOpFVIt8un37X+AsJkp7pJRuH9ELqY4auUK0SS4OOc6AWTb+CZ1FTPwzu/risN0EMLKiLXje7mc+nNuzCSogKwoUcihzwICTKtrw
uBNhbFzdo6UM2JfhkrnlIVT9ZQDGaTNa7ujPG45XJyNemGs3G9mLBFAISsgsl2tNSHTOQmwmpYTIg4NDki35kAAlHRUkjxHK46sM
IYdVauDWyio4XjfClW0S72+JdKKAMDRXHez+HekfzEHBZQZuOlIakIcIF/DVBCAuL5lrJSVwZuBkq7pLkW4+UC4ygROMQCxXF1wc
13TiT4sPw0dV1WGzw7KsQrP8D8jOVv29RG/V1XoC4tKil3jRpV/ZPT/ncvjnD8uyCj17AAOyM0p/L9Gr7tKiuwLNSA1I/ot5gwKI
lbIuT+KkaRJfLa98kXWDcODKrJCJImFgetUwxWVkHwPK5g69zTNLk2ygl48gTwSxaz05uQSEQfaPen6zkqNPzsS7ubQZVeb3F4cB
cRvZrU0FFzZuL7vTNKEDdj1XVWeRYRouqXnsjlyvEdISmmusuAvEITAiTzw8w1Lp6aiYczpUfLpUR6kgElDup8/2kLZcxPD3id3b
/xZmNeCQoOGh/iM9cEZVVLIT1aJoXSFKTydDjjHSKcHmZa6s3YX7JE7WEIBFVGCnEQY6ZK5dW9IU7DmHo70zo+wSpwfk4fgtpMCY
M55yWyp3bx02MlLrYnNsf1C+0gLedqcv91jpB3zkHMc79079YbjtTBss0LxcZbYOSkR7WZ9AZqJccrLQrqAokMeVhBx5zSSMWOhZ
91f2WYG8Kv0ea96EbUy9DOuN7uqdxX9b91T3Fl394tHMug5XN1RxLfMHWvc/6mdk9UuJib+y6V6Lq5yTjS7BCWVgvOXqOKp75hNW
wLDQmKjsnh8jtJ56ctPtFgGfWKHuv1g5iCAqRZPa4+7REq8i063rLYSLO3yQU5CQqK24Phr2uK9bBNTG5nHMRUHFVcf05Kih2h7T
3eqMg7hohxzjGXgTWWYnRE0MQCDA+V5S/57HfceunTeJaYwpBQIwNpWn9BM8wozcFgk6ccCCObdimFHAzGx9dDsZLDz5Fv1j8ctB
Vt6kH60leyZaOhtrafs8VIPQiAXw42t9O6GlnISuAHv7nS7+p/1bpEt3xvJrUZk/UKq156r40CNt3Phk9a/IckS1GJOjX4Avm2wd
GFfolEMc162gHIHuYokVNrykCcjZ/HPX7PK4V/doObzUCysll9B7N/rC0Y7ttwqLP/tkAlCLEU0ktDqEOEwMIS2orK5kwGLp/E0h
pnJDUTEj2kN2Lrt8No7c7xyBGqCAioRU+45D4LPxr3Z8keKiS59nyasE/u/0KPsChWWQ4GeSWlxnInogxWa1xoEo4B71gptadKPe
WdSGDu4jC7cnmQTKkPq5VdA8NGDK/K70my/61LFnS2DCNHvBquL2rRTD4mqhJ598yXWJmZTDpLIfx+4uWooEDzR2qzoUP+FUVuz1
ResjFnl8DXy3v3pnrZEJMjAkpPo37eZI6/uBPGZmb5/JOtS5JkWVaG/GkXvypmOiSOEnQTSxce3h1u3xIskrgZvLR99YmW2BPOT6
3bkjTz1ntUSRjC7nH56rb11PcoumZtvzILsXtBbeXYHii6rRIVigfY2qyWZhHtER623Nm9XCupM+xpJUF8k/tQUo4zr5OhTy4JyE
K4RLYiQ72k2U/zmu1vA5l48oGnu+rvg2AvWOb5zf9MWb5xbHRvs51AvXkJQ5kInW1qiXJQfcsZXFZAPw9se+/dkXOx5Bfa/j6iTq
roUyogLzf9PlUAMz0lLGUfP7XuCxwvG0+A33T4RxqOHGuhRofSK3LHfcldMFBbJYgmnId3KSFeeN9r3J7mJ+57geQurK71Ajfb4e
hGeO/mL6k57r0Pob69L4V782OLU2bQRyV50u3VDMEsxAPXeTsMzlibwyMaEcnxtOoVD/C4gnoNprkvMKpQ5tolMSDN3C2nac2Joq
ngqdkSOe5Lx/yYU+K5AnKNPf3DHHJWOTiDq7M5yLxsdH/4NB6Iu/uOPgF89PfLM3EDpkpAzs9cIJFrd4EHrXM4vv1LG9a3AF099L
kBF0rak1UVauZ7Ds4hLpv3F6SbQFHrVOUaZ1shRj4olQmHQ+fUktvETlvL1cIi7caj9Xcj7TVOt+XlM9xYknHjj4zcuw9S3ydP2p
542q4sGV4lBKKUX628LSt1NeYf2zCQKCRljys5a/7bKItDwLMoO56PS4hi5euyAXYi9XWQSadq6cZMnxLQacD2T6u53FVHHPuVsV
23/cqEE8xH9Ozv9SOWSJvvTZRXXW9eoWD3HonMozHTseDm/2R+tayTTQVJ7sLRiPaWxpmjFp4SLtdkVZ4GqiqDTTviEggNWMlS3S
rxCWL2QLLmFet5r4ixX5SodO1dmvA0WCJVyVIuerd3dM7Dx+E9akIDw+kcHHBHiIudcFSF/ffX6rra03XM+tqQ78X0yW//PfCzSN
8ZeQpn5xZDyhVRiCMnUkk5GVmcloSdSGGno6muAyd+0oz8MIndMEjlEdmwN+yGpqee0CTBrUq4k/1BmgeN4XK0InFFq1Ve1viFNJ
poqKantbhjCIHrE5j6eF2UPatimx9kLPU0Uawg6OZ23fdZE4rrbvNsj4qxdhZ1u7vqfKddDzLLm6YeDC02p4Lv+mz2gM+GvfZC7T
39mWY8z5XdDil/nu/8S+Uis29CzHAAuKQx6/d3fv1p3NvXHq04YLqJ6xe886JRiw78MRZrU9xsIpVzLprCqriKuFcghIJns8ivEM
cwVbq6J1tKSO9kHRACQ8rdr3aHSwnsn9nr3/7/FJlixpD+9q/ER1H6uKpbqliA78pWIjXIfQjOX5/mDtbDqH8bv3dp1/SBpDBhM0
PbWyqBQ+E8wZUHvW+pBFwaEVXMiiIQEo3nndwbtYvXLDShNx7hR2UAwmymUG+9yvsCpk//xjrdvig8ycoQDKsGUOUtayvJWq4igy
PC1KLh6ckUsNOXRXorSLC2X/tcpBBsQ8SXqs0F5faqop1BzSUNtSKkXEZowpI+BSkqCVx7EQdzE8+I3uj369HaP1QRcDE7FUDfDm
qtJqGcFBCTJKyD/eYTaTYk0hCrhYb4KH+5ovd/zs9Kf9eEc7SzA1uOOH5dnm4aWqRr5qoBpm3q5Il+FbnaNGhBUCCuErl9D1Vjdd
3Jn3Y2UIzbpaSrCDV8mPsRDyJvS60V9QeoWHfzX7aeTE/U0fxmJ/dgyHMoH/e/CV1Oz9YsLmygOU3D7W3I+DCM05jLzMKlZgsI31
+bfftKvNjMztTk3+8PbpVFkUgLGahxpOp4+9f+/x+ntLcBg39BvAwfEw74r5slK88dEwUfkuAv9HlI1jyQUh6H9fmXYyltJIErnE
osGZCqjBNTElPIKq3W6pXlMl/L/Py3anGwMYPEiIGzDuZ8On/muvZPR28HlcFqwOhzOjhhp/hakvzHrYex3v9BH68S/15hGuNiZx
YKPfxeFTbaZWLkbjU1Oeu8zSo91bBxOjehhDolW4k0eZH7b36779/yc/7Dc/mXwp+6yhGg++WGN7+59CisXlcuff9zbxLQ00kJLy
DjwxHLWl8gl7qFgtox5QLo88jdQWJQ8V1BZfLK+OHzvdMTT6hlbNUQ+9ucofJE0Mgav1hkRjdts/NIqDltmxr/6fF87TRcLm+z0D
gEXRwF3UW8f53/7sRYZpdMl08t0jz5kb394XNo7+0fpeXVCsg9FZAWpoQWVzHvyB8duHJwneuDUvlg2NrLYYgIQJsvZyyP30R3LO
Rwof3BOzs57JnNl5/HfBcZROt+5qWYa+DPzhL7u6JBfApoEf2oG0wsWBfHAdrLriGFRz6GEJkOfNgEPR1h+G1trReA6jj68l2Xfb
MM8EORvReFyDD1DACXVZimwt4AVrwADrgA7UxoB7VsHGF53qskFrNmAA7mCdwACsej5j6zh2zTY6pmzb0mbS73FZMNKbxz6IOaTw
Y6ljQhsmPahLLw2lZvgVOp73oMGlIDAR2jXzvZnVOBth1XCG4CzJe4gVqBIc2ttfxi3xmei6G7VgDlKDRjESyyFB7J95+lyPkYwO
kOZ6E7s+6fFynes8+tzT2qGm4qOFcrIQXGhTK68wlnG8iPb/TG1G3edwWmYvvfNRBJmb3GBb3dNIOHJF/Cx18cK9eM+PLEi6uMuC
M+Q4YPhvuhyOw4mstlBoVFiGVgkoOEzBlQ0ZuArDozRIkEkItd9i0WpQt8dJ0SYw//rmj1crLoBw6Dc5WZVQu1QTTYOFVV/SxKun
EL6M17kdq+0sgQcH5e1Z/VmSqJDOCbCMhdf5tmkcNDz8c4+WAhr3kNSrBHIp9WOg3BEEuylmWtAvBL6amICCoay0M3CtXEVQn4Pp
Ez41DwZly6napCz8Qf2e4eGVj1tNPVPPSYtUIrN7RsWnRGGQGQqbyw7Qms8Mx5bUHrDg0jSEX9+t/+zTgmKybhXpi8S5Lna1OD66
WHz6ncQSj/01Uuf2a62FyFkVIzs7OwTlQBziBW69P15Tj4ScTTtCZcZP1wb1WlrnaikhNJrF1mhP5/CBknkVmmjas5Slv2AgHvGa
zUHBOSPIw7f0IrrgTanHxkTuZbVv7RweRfczcmu0Gz95Mb9otLsmGq3hYtHCo8lN9uXzwz9ZOIcNmFXzarRYs4q+WQnfny73fRSS
wa1iqK9+dM5XAm5/mKe3+NVa7W/iPp21kkGob6hU6gSv2LFjS4jUc6Pc37DQqtwQQFkemgaHlAy0wS8kIowLnVhd9kUyyy8mcksx
Rtog2PRDi146RlyedJ7bk3RsaHMsSl6bdwYJvThVndzbZQQlQF+3w353sIrz7WTQ0UEyAcjziFdU4KKyYZDjbpPbGd9aGZLADW3q
3e7fvzLr3QEdcZ9Y6dbfXYX2RXMAGeLQ5HFvBmHgt0RRMBb0JDA7uoVlYkHSnyw4a6/MvOG2A0wNLmnucGbba6tDHy08DXMvOlIV
qXlVlZD9vV3deWb6F7qu4MYBN1q8C97a35zed6bf4BwGvtaNQwKDUg/fO5utLa0+2nSvlvet4Hl45Xwtqc8j4EWaRJYZJNgClvu5
/pjp1fIGmJUWgkRVgsG6onbWrlf0m28GEld0hY116gxAaQl9nvNdncm65L43NN4wimsHu7v3txeKKTD4fLZUMprDXV4IZWHTGCeJ
WioQjty39mNmJe/TYG61aj+bnSTjzp/Hmh7qsoaj+gY2hEPgNr9esYHrLwV1l0Nb3IFtB6ZWZgcW19dXFuRHCtaocmd3A7833qua
bAfcNtB9Hij2Zd4bqoxh9H8+rFGKlJN70//5twvDeqMzVHkCbAsSuHX08PHO2hO7QbMJ//GFNtXJyn+wjS7ojfrpBZVBLfTraPtU
IUpUKkeuSn0u673A+/z+RBjdEUStF1VqKLQMemktp4YyPm8+IEVVK8lpmBfb21ybqZJDnBtLFO55llloMLBzRYrwzhzJewq52BCM
N8TSzZH7Wx4/YRNszNLDNzpMjtJ1RQIGfp0W6HzKHDhsVBtyZZyFl3K+p0qPRyufs86qX50zN1RoDr1Nk7VsoJuFMlID9P9i5RCB
SYlMq4taOp2op1XuDg0NnT0S13vSSNIVGlfVQmmLygx00ovIjE+Hbo4z1tzT0s550sFyZeXm7SEjx242Ji/Zl0vyCeKtWvoUK087
dbvjSV3u0jAOeCDN9y/GAUT02SP1Y31btbIvFhApGniHp13Za0KnXHal+e5kTAEVgwfnt/IEInPCjl1n9neXlot4m4JhFJZmlAXW
ixhmzKnIVt6gh2QJEEvs1xzlVJLk0gvr9JjKg568phm4Ywopmw+ReOK2jBk4cc9eLncZxKgHU8YFlznwbiDQG/ZFHL59mHBFZ0pI
OqLaMOuWNDs8ZAltTZaxQDhi3Xg4lynHVgZPXg6G4+jxfLuTiSvY/ugJqgfO9I02JFFHubWiiqP1Ck8tXytQvjc1uumhQpmQu28z
41MPnUH/c7dlcfHXK2EqtPFhnon5Lza6/xSKn0JxiKPWZqNuryt0G89FPbbeLPa2p7ch7HpeoYZpn4ylYpc/qpei1vdjD2kGCNX9
jdraX5memQY9In2/p0+7ZxY/IfQzbPa6Au3yYaOwKFM8fPRbWW0vdAcKwPaUojVDTXyqS4lgDKJGYHEq8wHytq/Agq2v4MsDJaGc
lufKpScDWI3MlBaRwjZV4uYR0Qx3P+S/VNzX+vqP58Q+upHucXhrPDHCFNekhyfj2GKnugIKB1hWqPgAJlWZA3dfrFBBtQkEC1gE
gcr/hsrBBo1j1WsZW9WbsfqsZI5+ol6R5lFFNIWOZAI2LQ1Xu4jXhxmrh0jt8xzH0FAdNoFgiKtG6ma20dI2I4CFb7E12ADuSrVq
cfRIRbiflqkf83V2LS7m6g3+iQUZuEytAR88VyzA+cQBNhm2KvFo4cD9D0yOwaoWfNAxlWcwx3lGLix7zOjfADRoM1fQq+bCVx8P
uHs20dM54Zt8h1KyM4ewpqFjV/nWfrsV5o3a+75bTrcngQUPuIgoi7AoKOP9VjfVX9ndU2OCXAvfUm/kjbi84dw79I+sxyAILbj2
N4m3KvI7rjHhaUA6arP7TEo5D9iOkGCsuoqTaTh8KBwVWrUnNuSOJT/6x5JEIlXqd86sb6CGKooyH4XQiOiuUbXdsaNhh34V/slh
BDYBc3lDyIaREOZyen3BgMcfzLQN6evIiWaRx/o9HjxR80Sn0mqaCEe3XjnhrHVjlkdnnTiea6s4V0uaI0UvxlHTgi6/u7U6Pj6/
sLk+u7S+QSivXTwMJQfJ0VCTYfVE58eZdvdvFfHGMQ7vvV261seMRuLrlHd98vjCbME5roCiiTsGxYPbWAnBySk8V67iwW2CtMNJ
l/JiY45VJf3UoCcL5eaqWn7NIk7e4O4rsxkkU3uTypVcRHubLG+h1QaeF1NPyoZAV3td5VCTewJv3srV6Hyj1oCbrGgEOGcvRopq
LlCZATw/rfL8XLgkhe3NV1RB7gjcNdmUd6x8nvCiZ6eMbCyIqlGZAor0o5pvN56LypGhvn6mfKQvZ3CNWrBnKrJwaxVo0foo+G39
lqLSwZfyI2jHXo+f/73M231ODitaIYElprW08SAtVaorgkEpHvGA1l1yDsX8ps5PlrK+t6s3pCFQJAqva3RJwcIGNIEriklt9agz
opbxkRMzh4aNxL2EHhj0ReQ4HjBZPlkuQbulNgwvNDtNhs9glanNk6eI40i0btW6vC/9ceN+o3Fd7bl3NfKK5Xohs7tGxSdpVadN
h/ZYMUK291G9Pur4UVXSBqDCgbEufnup1/R/Dq+2MnrIC51SL8+KjBDQlSwEpuKjzw05q6/N+UtL2xum3GW9UUSIJE4jVVHjcb+e
1ur1b/5gbTq1KZjP6ZRHlIXNnAmNRLzpcKi+i83jxFL/3tHR0dHhzjJifIbE7x5dNDEq+NEdYxb+3XdDIxFv+ujw8GepedESya6z
2jPgbMDOnZdA9lzangFnM3eutkGnJh9NhU8JMBvCfZbFwUQSE0q11WnDHPRxia73qBq4gEg60ZcdV0Asiuav7fb8vX2kQDUUbzE6
0PfG69CuZhR1mnW99w6lSqRP+sfaKyDsFenIf/kiKe/M6g8q6fCU1f7fs6obfUMWoBe5Gfua/zEOe03sFHTn0cN1TPkybgnTLxTc
V+POeKzfAMo+T0L8eEb9DCOwPCD6Kpij2BLZv3pAQmHYNL4afhbbL5f4xQy0mj8qpX92dqjgKqK166aMjFF9x4XZ0PXXl+qI4EbG
imNJiORr5LQOc2jH8bM8gIXtUyfEjO5a0SJqksrOdUxvyxQoSCyLCDUVjUNB9JzzqmYpPByk02yG6aHI2ZsHUsCn98NOoN9+t1Rr
a5JCS/HatCnk2Gm983yYvmRTb1XTANy8xSuHEqr54JwlWAeq0sExQ6EciBkJcphW6Bvznf1bo1yLO7BJpzdpRbS7htUwp9ROp5N+
LSg3ZmesFh2TtksPIubbBocNTf2G75OwMm+z3LsYCqttau3spk21kVBx/h1JkEKsSJHQshqllVpXtUUXE9+LyqxgPHdU8piVjMFH
xM+drvPdx264SVOKaDgzHVWhc6pzuAm8+wYQKA+m2zsmCcAjRAT1fVCpoMuX9bIsjoWCIXc67m8lbHOH1l0dRRAw+vm7LmEB3MAx
cH7jZmCZCZDRamjGAJtmkZv/mUacjpT6p1odsSum4s7Ycb2oukPe+btdrJz3TnbEoRd9fynRCT0Y2k7sh7o7gIuaCkopEN25LCdc
+E2SswoihIs0dD05om/HiDPM8bizbrG6g6NciEENOlhLqN6sinXSP5ciFivhNgSCIY9OQAWuYAlKzicPVockin8YNSPaYyAobqTk
xmMAry/jOeJyEGg61tvTP72ZssnWJhwwAQ3htcxwzq9YNNU/qyLqigvbvPaFtzWTMUPAWWnu3782o6PkVVhH+CQaSnpm7B4hqFLU
FA9OoICR6O/hUNywW87Q4Vrnln5ZP3jpmJM4M5iK5LZDLsRaDloPppudhLB3WJwdCdA2Kx0mjFmI5M/2Z5Wapp4+TR0475eBt3Ph
z5EWUPZ/ZSBGGB1vp/x/B5At16UAvCmYAGJdsaZd27BlYmtsgIgDz+jUVCA/kz+TCtF8q/5u3cNSDDUyBg3mD2d7+e1kMXvOcGnN
ZM+K7/3Mxx1lvC3785gI4H7wLbTe+7UwLGd3qN08uszdaOZtBucb5jMVKCD5TmdzxcAMb/tU9LoTWbuTK+TECwvGv7Sa82HFq0U8
mIpMNRx3XSB/HmOL5L0a7Y+bfmkdl2zOeFKsr2Xs+a1Y953vzKy3c/UivL/UWWkjOdU2yu8+7gutse1ExH/hONfRea+x2ktDrL1b
fyT/0moE/th75pvv/Yof3U569cI3OU/Ug511Zg3747gh2caFhZRi49+KryxulqWaPP4/j2UJ1MJtVMuTPOic8ZJKW3JChTDU220t
8NlcJJIbzj1WCUCnDiFZdcDdQpjEXi66HO02IXb0zMsHKZ8nWOe/YZ7GiXW/aAS18WXwfEl/4DxtbACp/LOY2U5zo3LBJfvTZsXd
bgZkDW/FfBZ+B5Dw98PoOqI+/eRW8sOfWPz6o9iDn/M9kil4dUeDfsVfBEpO+vlreJ/8ZFFT5J1mD+GGYj6vqsoec84qk08kIE9s
qTq1sPTxG34v/rCIvoTWIzoHqzG2XKbX8ev2S3Wgij0jvOfTqzqjLemfhbkAZ07yBFs1Tuw/5BqsdoTTa5+N/nfXYP7CBYCz8+Wg
BjWKZ6EszNFv+7bzUaOEPt5UTIUejQAic5JXIXk+T6+f7k5/PWLG5Cp5OnjXSGVQn2rO4a7stG9/e746BO3bd7Ybk6b1T/3/ysnp
K+j+Ozf31tsWvkF9sXCr0Ufot/yM+aCFBZbDOqW2nA4nzTjpbjrNTHUlhxXRecWEUxZI5OcGOmQmYgDd886XKlVjdcv5AwG/xxXG
bgagEkfC7srHnNqkd4TQtZxiX/ckZVCmR/zvyg338An5Tdhj5w0DRyBWNU3VFAxmrjCAAwQ9Vns7x2MAwQM7KDpPbmKIDqKAl7vd
hvUokAco5fZafk/LXlQrzt377PmsTidZOx1uZW1tcWYyxHAbXBFX5ueLDXocD5cmt9HT4lv/re+KBUbZu1dK2MTpL5oW3AOlG2pB
fiahNkMYNsqGXi5hbiZQfAvfjIP7okgrB4CdEBql37cdiEHsRZc3hAidp+YjMq9xeCPB4UbMj+7Pbw5XDYabE2s3NQxPidwpsWXS
o7xCp8SdYzmGOgd/li8HbXlkIjcM2aYqSvGUURVJd2yvj5Qm9nI7KDZAyhbw3eearb35sZJuRZQsUuVOh4t3EqD6lF+u79oWaIYd
KDKGUXkiSLEUP7lSJxJLbFnd1sV0j8O5Yr4jI3dGs5g0k2oMmmGNHIXuUG2GMLR2QihJk3FBzqEVyzxtTt9PDdbrUUi9iZpyJENN
mgwpE4hYd+kiSFkvF2g0b7BSIoq2o1xBM44gdeH3jZph+L0Gccw8S1vHxGCWvZjZYr7FnbrmnPVO9Qg0LNKaphAuxFLko1TmydOD
LUhh0cVtv0KPzhtJLAgk0S5oyriQUwthuDs0Hi8WYqbJgDKfOK/tPV8t57jkCUV2aiRZdrkclMnMcJnBkXhDMTmNhArgHc0rAQhh
KEcANT+uk8ijR0Kw88w4Rp8EcqKlhaNtpgi1/JB2tfa9fiEgmWt59p5ojR0p8rzI3x6oMdYRpVUGaEAGMjmmzO1mQYtkxkgdDtup
AFmTxa1MgUbJI4wBIch9z9TK93cwKl1rml1K90kmxxCHTMfQtbV0E1r793J1pvBKK2KCACEUdX+7py7cgB0x99b+B0APPlmcDwVD
BPj/+R4QC4spLklepIQ9CO91jR6fzbM6bnsLPTa9cXd9KqW9E2HIXvvBeBKWtNSjHUNIfajPfR3CcA7+7OC09WhbNxIdEMOZ1kYp
Q2YJVBONKSAWZ7Rh/KpDbX+8q8Phq4a6Zu9hwg0bNUpo7kcIYZgaRPIvi5PwO+v/lPrJmKdCDnP0oCernJCzGPh8Xtz0E+GU1NCc
l1aftcR89cyF8fK/KPc84WZwxmxZmTXGsUUUZ7R4Gbd0urvLMKt950sh9ZArOkr4a9jS6JPOU7Qy2SQpT6U8kNPvh2aK/WZkzjZt
1McqyfeDnennEnMD2SveP7JwDHlPdrFfhgvGmumtv6NBS4ECxmClWr1XA/gDPbWqsPJlZBAmNeZI5wqzqyL7asqpJzJBHTP0tM8J
lcOJiqrKkpKU5ho00cRnchgH7Q16xDZ9QOt2ba08cwBWTX8onhYDKmr0YMwXAqGoeDjiAV6bJqG0T5L+tFNZisNP0IvtlpP9JZdO
Lh9+gqKeOc2PyvQOQbhbeO8rRgyXNjudenokYwWjvBococU956IVbSnMJdIf0lg37qqflbPJiH1j9vkWOsTkZR80bSgnk5Y+XOe0
gxohLlXAXFWAC3ySdEc8LPJMbmyI+LdXZq4dcntNImD0uo0sr1t+WZSFuu3/j8GB0Hunj4SY3MbfpGwu4PEv45ZvvuQlMecyz9p7
P6RaWTUo2bfe6PKHE/LYekSg0XfZbBBV30eZxauL976jwTxXvrv1Q7NP/nSpl1r54cD/c7TF92z8Kx+Gc90pWuiAIbXoetoLT9Fi
KZCZzR89Th3c7iqaCIIrwAJyvWXqrNxv6jg2j1TCWR4pYHO2KWB3xCAOuhthQhUNJlQINzaS8986cILHTu9Dyy5pRGijNQeAO7t2
0R2Mj6QtV9gjHoqw1Bk/6dZ6KYH2O2Bg6zfNcfmS+cMGgyZg+fE7w97usFsczelu9Z66UKdP/L1C7oH3x9RhcQ/g6329PX1LQay4
RRYFTGoJ+mA4KynwYAhxU6roOviAhWIAWmycDmNo9xqeJgs8RyPIx0cc7kFc6WcrdJbOWAAVJ1gktTQkVVkReYjBW47H47rB+mii
JrGb+VIJphIqKhVSSsdZT0/5JWFYd0Oi8rwVlvkbKAOJjWf3Ymhuj1sk9UrEWcyKu8DmTJetdW9nXV9xxvEKoymmU8Yf9BrUcPfC
lKh/Bg/futf416Faua/CUmVK6d69FuPQt/e/yDY7YZw+Z9ARgwCUWD6cyaKxv791oMkytb9hNubJd9tqhkFT91vfTl4NzThwmMsc
30TSKwBLrZ3hAfof5AR/IvOSnTPjucvqPzWKMpBX3bMNM2q/XixpuoADt25L+2WXD+M6pg1DnUMynAZ2emzbNB0uaBCPsnjSXbzV
c6QGg5WrQNqTpwHfPhr2oAIdGD06G0CDKN+82l0SL1c+FuShokwYsOAU4DtGAZmFGmUYjMwnCfxAHxRCB8LMLrUlEg5HEChKU72k
EMwiyEa1Wst7BoZubpaaod7fMAnw/yeZ1Ap1/qG1KBvwCsPaxgy9n2RMOM1QqC+zOClaNF6VqPubVTt+Z1fMfvHcgHIcrqRbNGY0
//HpsfEpd3N1FVtObmQ5l2iLgYbJ4YxWdNPi3KzXaJFnEN65SYw5wkdMPMjEDCAOLydKsY3ahgZOaby/j0gO523iHIgKWEoFwHOJ
CRfm8gDf0sylmaic+BJakYS1HXvAkzufZWqQCFQLljmGc7zXVOwq7zKHnQcucbnxDzvOk7szgVLru8WD0dSbTO51tQQ9vxnt+k+K
Zo+WE1Tg9arKp07ccP7VNiXhLz5DZRuD17Pjp+VgAlN2TJOh9XYcqTQGqkoh1XmKcyB0ZAc3z2WWbAEJkP5EwRYRfHMFJlg5ooPs
Uq5Lh+ONDBLfYIkIcu4/nOVOIa624eApmQUNQgtw/OFB95M5HZvJHV73hbGB+si+MO6/CeI1zBCSI0l56++glGaGCEl0hyh61iCg
piVjwauXf3O8mmKggMbbcfvAOvRJ+Kcu+5cTwsIfHPi73dvDM46V2mHd/ibRjFk6pO8UL56uEXuFNyg3OkMXMwW3VtBayZVdLvjA
J2mEsglj5Hc4omSBRzG88zKc86JHZHA8Ox4vn1YiAM+T22bYGhLKzuLmXDeliGYRkOKUD2VBpX+8fhmP7ralF5PPntZEueziN2TQ
AWVC4WZDCylE4b8O/bpWEhk8Tz49vpDoxkET7IHOn9z0zmM8Hxv0fRhPgpjJzyKGPuhXSU9qEKHleS1r32FkEaXInikUvqFHATfV
DCiDlwcZDGSExsJcRZdMT2iyINEEXXGr6BZJNT10FZHmPH5+tAyQrTIgRcGIhgoFYhgDwP0dtrI5uQyhlUjekX2+KZR8pgvFo5sq
J6Nv8AUH5CGF+yfLMBWtzMsqCzM9Re1JCmR12htedKl0G9ONKnJp4XB04Rd71T7mmonB3IdJWkVUJxShqIc5ALgyY/rNeHrz2IBX
rqKgCs0iACIjJXTSJpeF+5IeT7bh9EoMGcUm7g1fIWvhOYrjGz3wAikXf7R4UlYwYd/000cGWHBx+TLNGpJC/ZgQyuOjhG8fjb+8
8jRi4PxSgxdISf/Xzho5O3wX5YCvn417nV+9661vrblk6NAEzY35B3meOcBKnYj9GGIdyUxa5MskdEO7u0213EUXAlWnsUq8dEi9
r+4cn8Jqqh2FSlCqnGlHxkzYcEKsM4j+giogKZnCqYSbbugdINjAtzp3eNE6Oys57gvXkihobwcSMODr2LVO11BERacxcwJrorY4
ueP0eh0iOYQ1lqKyCoxO/kc4wSYOrtCySya2wYah1ATUQZ3k5AtfZaHCFKSy0uW0TM0CeD9wNZ5jGGmgnUwjRBxkCZNKw8SRX/Yr
bQL8MRAw+TSSZRbCGOXEw6sWhQIJGSDaGpeqWyMqSRdt0DKkCIq20T0X3mY3iaPAZTqFL4YUdNSJp2SgqINjv+zPejY4OBzfM8p/
93Kj4VMEk4Z58T1TA7jbyWVyx+JswAc+ksdCiZc+RNauyQp21BcbMvirNStDpZTjgCLC6nEBhSozHWxD0hTP4RPW/Lg6clsWBbc3
k6Il/VFMfVcvbpw7pNUczfD9ozsSSn4jUSG0QIscC8i9Yo7jBGu9QCLKpGz7uTCKVoMh/O0Taxs0fpoi2UReBTGyTbPJsgtphOdB
Rt2rFluituUFZy2qiUs7SlWaYaooqg92WYqmdxnmAogOivp+6GQoxGkHVBaQAnxVqULauHA9w0StIxQU4hlk2WWHloSAqnj/vbOQ
SHahBsKZaeZd4oEvhGOna2aAodQ/qCQqw1yBWOUPHvEzNKvajhsW1FCiGczbjTgY+oVw4l5vMHICCMeSEYUveapqpc7HCiFP6f/m
ynY3SAJcvkJ53s6z1K9m5JwXEJKvpMOb8POzy1acZpnsdw2LkXn7/z2qtdJAIWeKqMckk46a7XUffBo6mRBOqU6CHJZpkTIQb/WV
BfuQGV3Wk34aoPKFts+WiDyz60gzZaAURYO6Pu1Wb1Vk4TJLlD89aSXjWvJdslh0Jw1AzxFOYtI43grfSfABd284A6gTcomKWp4b
7PI15bWBe6q7w/nngHR/TIJrIbWTIclQ8qk1/CcogyLQSA5HcZtiTufDdEDBJyHVOJIYHV4daRI6yhbFQaa7cQZuRB6LuxNNMaAV
TyfGEtoTtt3pRcdSDkaC6tTxaG4o4fX+4/CiQCH/SjqYZI5zQhKSZ/GsGu9UHhQXyzRkDa3WwNgKVcq53tdhrgtuJHz14Npjl+sA
PRYnz7xN9nmiup8KkAA+RSxPJdluxXHdf33OK8W2nuZo8V8lGXLunMypJV/EGx7uVOsthwd/YJ4lcIAD2vZBo4RKiPZBp5CJ2Pah
SDkTUO6MoqrCCxCw1ZQg+zS8phy44QW8ioGL3cTkw870T0GLSfP/iSwzEzq0qpDHtBeKBtPvSU97dPiFYGpSv4Rg3WnfQm6k97Tp
ALvaqusONwHDXV0bUWD1f9fR78z19/z5YTa6et5UANOizKk9OlTyhnMK1BKJsTI/CQv33d1oXcONfwuV6/+XUJTu/ApiBSYId9Vt
RQGetwmMKPOXpnUna1lVnyRjMyPNDpgjC5VCDyzJSDR35/O5P+Hpah4Q6t7ExBBsCrKMz4d1WC1NGy0aKFBMS0oybZ0ARfPOC+nk
jE4UavTKUcJli9vIFWXUkUidkj4No1Ro5GG931aw7L1hFsM5V0AezjX/eN3arlCIReOeTTNfrl6owY6NgfrmxjqHgBxLz7SevuhH
FgIx8/w3dQ/rQRWA9PfnxNYJNZpFq7N4ybs008drccvhhm1tWTXzQJs8t7MpqpfJF+uSLFx4hYVB4FmWnRFqDjOD2nhLydHwyCkj
TWeLUmMbARoyKRmSgCJoAGsTdJFFH031htw3LzmzSo10I4cRuKFFcV1xmu9+ziOmoghx/rAy52mniskST2E44wl7UCNrF2NDCShq
1TdKhCdAc9CoKzk4jZ09lmon60/L8gBV2jqq0JLEH4LZNbnW5BxSAtewdpDeM3qWP3gD8X6wNWIs3kcRsfMrEe1tVeTb4wLChnXN
bCHkwB/1H82frAUXvSYK2L/vU0MfIj0J3egyTSDqSZaYfTO+E7qSYkCgW7VkJUalJrMfjU2VkVhY2HojdBlC2jLUjSi+EzlWj8Fq
sWHUuMXHfhVbF/g4HtCRwCwkBsuJsSluHeBk/+TzOzrcViissbRfJ2LD151rqMmpZVTvEnxFFpFftTrG5SrnU2gBXu5YVZ9iDFrZ
dpVA5WXoNtiUr+w9XPbokMSTg9tWI8H74tPCgwna04e3Pj/DicDjB/fWtvXn4BE1I92Haz/+GpEaDsJBTItBknkbtsLgIiObSt36
RONI2pi4YOJFYHCW7j7MiVaCiCAi/1TdCGTKl4ou7Mp2AD5zmS01TZLakRXuOoXN+48wL2UzaKr8dVvmNxjLCfuEybwaBRmlb+TE
2Vtba5XcPpGjdMjOm8auLDAQrp58TLrbELRT4bexlfO0cAGF++aODZs9ve505ULSdeITTP62N9Rpo7mN+oaXyyiY9E9dvr+BmV2F
d0r/PWEBcvEoSSf57z2kbHtPfu/eb5ytgyF1ML7bekUbnXnvTqs549Vc9BsCJsZYiIn/c5RxgU/L1P1/nzrX+NZaJd84kTNxaZ9P
429fWXAocufJxyTzGsnbmY22sZXzFfGFqjiV8rVJVUUV0dQNq95rAXIUFZ/EMtb3uEUaRas+yoPNTrfIakZ0GuptH4E3+RnEP5ma
cOz7CkppU/YGT3qYo1Kh2jMHIw6PVcERWXnfgwBDu+M1j296mDNNaN7dOXIwMtMbUg+zU/c4i3k+PGl3SMuQ1tapFx11ddOzrmSV
SMIL+t6mPEl5GqulR5mc6aRy62RbHBhMFzjDGPBC/NsunTcHCWdUv9y5gVcIrFQmBLKqSzag1JJP5JQwakUtLZ3MCFO1HdasHM37
pOAIALrbkpWB0bc2FMXF6VQNX/OehsT5C3614gRASWeJSBFoVmavZ7hO5cIxjp1jbITASD2Z++IcuwjreL9x+84dxpJN0idCqhAK
wfQ/Fn5CKLptirDgVVQ0o6IYm+K28nss+C+sO5gOB0+wfSvF5MDq4kjMLh8DncyT2TmjDWVb2skpZu0OkYQPbkr2A2ejeeLIcX/+
SBXOZMQiY3CcMQL4TR6plaK+tDgLbAiwUL8CzVb7uLH92CvqAF2Ia7qQoyCXry5KtrvySasrAt1orfHhODUrTmc8+PSpOGpF4xnZ
nfWrjXO+SMYPKxqT7Xnhum5BRAzUjNFHfUaWie8QKuimGeDlqkUGz1TkLjhFIJ3jyXgrgBGiXq5XwHZuVAxWG/RV2jC0fXD+4F4U
jp2EHRCkwxB0wjUF71hAo0QRApHuVI6yyNE4iB5vknYUnEzcZ+KZXi6bNvcvWzg8sLMknOppP5UPDx8rrq/L62WSdyxT/b20tkK9
btxs4LrsVYTr53z+xU3ymqsdcRYUU8QeDXWWUuKRQ9w8/HEvc5T5thZgwkUyHuJAdLSJrt9qZkZYpW0+sKfhBGDG16dCCVxX5srg
f69dH0rJhwU8ztsfw+r3D/6iknox2dkiNvS6+a/w40srq0rY56hCO1wpvQsRE3o69RTgDjCf0VBPOmTWQam+qDe6El5JM9F8ezYf
zYwz/oiLfFSN3ESyoc/7Y1gXGLPWuDnkoa21I8+UXBjRPV0hl7FldCQe9Afn+at1BT5OPedDVMgdhPpMBfdyjqxpL8e/XPBPtgAF
xfLG2YAIQZJCuZztuEbLLfTzWUqsRKy4tPChHFItaln2y2ryJ2vc5UzJt0f/FOwJYj7hyXD/2v+s3Poi0oZywLPiEecUoFvN4HE8
5fZELUDw1qA65QeuyT+O9XE65blFnS1j97E4HU7gx1S3WPhYujVIi7/9AuYfL/J4QBNQDv4u8YTnzKpbS2QsIabvOFSzuN2a+J4/
zV4tYdN5udBaYm3NNsHQ2dt9HVEWI/9bE+88HGC8H+6ZTv6Kj24vVEfmYf4/TwAQAIYLs7WezqAU8XhcrZ8Sd4czfkNVdU648kLc
vHvz4ODef1glwpvcOVobAspecGXdkbrRqEv3As3q8lvpvQiOi/9V3l4j1/6+jrO58/tJ9u3W1Zzj5+e7Yt12ox3O/EpG2Fb9b69C
P7W4OX30rw021iW00cIeXP973EWqDJVkz7fQyXsnX2pjbUXFu3R43i8HJk+Jm8564oX12/NKMka2st79CtAY+S7o3hUBgA28f8xz
PAWE9ZNaP+krXq3X2OJ364BwziZeIs/CUCvUE7y0ljs6cwSTn7PDxamjsrbfb5yq7mrQgTLye+aqwXSJU85ofqa91AW7rkwcDLt9
Zw/OqpNt03jY3s3eyRqjNftpt5v26ireUUVbz/V9gSeEMiNjrd3zTP40SnsPrB1tOb0/7I62dUQ7a8WDX8Hi437+hnBadhXwDf2x
SXPJvfb2giWYfWNvQDF4LUA2bQKfKhk8nES20RGc7nSt3XQAxpwcKAn9Mejm8V5Y9vcVOP4yNVUZrFfZTC4YbG3Ug9Fib47Mjbff
6Rfp1c7nwpxR9nB8+Sl0z+29PO6SqPmEKUiY8ShLNTTEJ3HNgKEssiwO4qmqd8i54rkOTGFKqc1lHAkndghFw8mW4UBcx5ZVDNFU
h2WCDVucByCXYtEbWMYRwjZUfVgu8OYYthynV5SQKc5vdw1b7V2urloBpyE8m9CcEpSa7CnpogGByDn1/ZFWYiYLarTYJMpmKi4t
lXVGRJk989HA1MQVeFoSEZmoDF1bF8HiaNU1es3TJgNM4GI2yXma1ZvrIQSaVBzv7RGOQ40m1ldyVxGYe9q72NjMAthlPC0YS5zE
EwrzWc4lq8o3xVXKtJApS/HaX/qGs+OfMUrbk/OchNl357d4s2ifaCqnlXRGBG62PDgpPtYsxpLVXTb5mmHzXrODo/CWp1WZXGbv
PI9c/78WSyRfHc9vvz9dM/CKkIGdx6PzNrNeNRq3putcg2ReTRMFh4o9Jzt0xdaWHSrh3S7fTjwJlzRbBj58CUIrlRwIssyixk7V
zaA3GoWt84JVP9Wum1CxIWSOYlyqmJ22y9QW1Twl7t1RyMN9Tnlqd4M3ktH3Z6ITNDor48y1xBlc/JqTc+ztOiotDjBmbTssyre+
f0amdrb8Evd0pT7vLvYRwIMOCfCwObDet7Hd5hR+2HyuZ0ZiRVe4Df+VeBMBBNiFt5qhbyUtjrUnUbkDsxkselFCK6EZjIhezC5N
Dh89PSr6s4J4dP32QfH58T4MD+pxpVh7mhTFzjFv/aG8muF3Dot/czFvpFYGj2evnwncLT3/P7pD9SPtGaqDXez6H5Usuy4mgsoi
JPV6pQR7PREhkbZBC0gwYWwViE8fPtwe+m2BfcfMLy+IZyfzSiLewBWh2+xDO7o4aQIqY4Uc7o8X1NZ8gAlSjaxWOfq7bep5G58W
2Du3fcsXhv9UVwMgrTNwTq01HEuhdBGbUeSrFHWLq8xOuIuYaKJ9FIIagigbYS0NJKKaym5nHU7obapGE65pB0ZrjPcqw2FD67sM
SfqERnJwcMp00vYQ4PUMJHYCRBueU2kYLqBzAb1gCZJmNCf+F4grhghb65TEK4mOE7+XaR/ioOaVy76vcvhpTcHKHDmf6kyp5SZh
oNAQ95i/h1IMgIPfmQzq4rzeaWyZdSJjj5WLR7/UTJUVB/yRFiKM4iSub1YGbWyZd+tbyaUYkxYdKHH7ub5hltCeaxjC2/19fXXi
vzWXasXCpFF9//XnJptVTX1gnHEgnqj3g3WfK1xnOHsJ1fzhjcPLU9MLi0568j8Pp17ieyBz6npGf/hPDSYN79L5j1orW50oFNIp
RyCK4puCutOEH0bWZZ+MB3MZu8VJ9pJ/PaifnXdRJqyBPxSVOUZL6eBb5GkJYx4tQyELPUNQASIqTDiyTBSpDqcgkJcqbmUX8xoX
MIOGOI2hQvCuUjLyMVb7ZZFyfNzyJmUlAZFFy/+EzQUi0kZLJNpCqc8yhUjlRXze1Gi5WotQ09l86CTvXwqHmmc3IuSyRCiPl6HM
VViD4pbAEs3lNAZsg75SY3JHcmI4ojCysX+uD4WdLO/rda7AQaBnZN2xAJWjbGp+0lSYEqKuJhpecwvgiWLO87SSp8p84GHW9MHG
ZT3UW9/7nHEe1TQs9Dnbu4Zd+7pbfbcpJi2uwyqTE0YqMdUHvGBsFXp2rOgpNj2pe6iTjyuQn7RjXnL8Qb881baWKcadl4llaW1+
33eaui8BGbSYW9wVw+q8TTHpxh9k2ShfG4dhiNeGoyE5c212X6s2I05vchpq+h65+rhy+m+3a4F560tiz9RuMVecsWDj2+X72IXq
NZGUst8KlFDIwx8kiAPGO4X8u3vW8GwiMztxb7s1ZdR6RlcKguicxZvveh2oSaNsJHU5l5zhGWxWRW8rSS39LYUWgFfgsTDqJ44g
8NT7uebvC0Lj/gsnvFH/tieMjh21tIlfELH6iRhX+1EBn+mjNxY7Sx+b8GgaObFARzIGMEpM/YGuSid3cysBjEJOSz7FxvLV7pHu
lkSUABkKyBy1IVqxZEDDLuGQPkLUFT+Kp+BV/EM6dj1OF5zBaHcJCXf6XjjLjwavH10t8H97vmTficvpwRlxnppcKY7iL2Q7ZF82
uZ8M/3x3UFe1RynS0tcLWOmycFyB7UBmPGH4hEoZq4IG0u090a1gT2U9XyShrW/CPrWgVuKlbGqlK5dyahI1WKRQwqB1ZHeEDRQZ
eDTHJDN0ivX6wJLw+TZ9YuLOCDfrOAQ2xwBOY1vvCNH6BFAjtCii2xcrbU+LoxOFxYv3jA60Na8WxSz7+WrnGejkIatc2jDvtN4V
4/VyYJrjom6Hv+BtG24T75wcdyTXrz51aRyQfelhD/itclGbiU9Y8fG/XYGmUx581/JMj90rkFtmTayq4jN/ewYrL9yduZWhEEdP
1nr1n68ALIFxqQJzza/zbtsu8dYjmjHOUxM1HY4sU4CRlqhua7pNE7ZKYm/kusGhFWMvh2SzCTRNnckZAcOeFYD39USo2usNA21G
SofFSOQQbiGmzJ0cQ6fWilU4Cyjyek4BfKl013yep0gWCCfsURXSJseiyGTL7/UCJOs47e2GhQawtmgm+bpIO06q5W5Lh4yxelVI
NZvw6tTALTQHqNInCSc7iHk6qiukDJBx6ICHO5cmtXw4/Zaztbl5hLaauIsFTaUA3DMDi3nAy50v+5clg6zgojQDSoEgVgp0Ak0T
PwZS4kQyr0sF2akhj/OCAwaFDZD3sJE85m6sGvd01AFhOkAHtYJjgIJG6Z0aOEqxU6VmrI7Wx36ScUSVshq5ksmmXuZ5tg3/7ihh
gO/Qg8EA9SBJRtmMxQlzg7LQyC23MSO8StXxCdTWebWkuOGRdIbVCRpo5hzgrTOGUTvlc4I9z4Y3XmycvHghWXAUZhy/EyVqFHgY
DcyGooRKkWVluVWqWtZrgmHnIGJ2hRVEmkFcLPOZtz1y+tMrwVLg1kkanYGgkPO0fmOCWdgux+JDsVtYTlsobSsNJMLonBbxLUF6
bQKHDNtPQolYFQ2rNBzxcKw6LXY09VCR4DkGfMLQVXnfoVS8aTWEACqBDYnleqWf5N7SJPFKkzXg+JuMIye7MtVabnA+nLDAN9/T
wvRhtzqLTRD5HtIVOFyFkqHJmVR2VeJ0Fdyk6WDaMZGMviyEG3HZ2GJKF6SwS5VWHatsetfp6wZ6tI+2wvgf4ZzM2Rh5hw7a9fHJ
KBnFq1NDUkArjO0k99RX9ey0G63/IZWW3xsv5B0UFCuDdiD2c4R/D0paOOjX8f7jS7OSWOf1xh+/+uxpl8UsiAMZxvYFQ4RDcFGJ
pKgOvGxGLfOaszuW/ZVMJy22jWM3qHGx9ENOVolMqoXSe6fMxgwt7nEa3Z1t6LW9tT1baiHRESpSagK4j7K8XSXL06Oifm9IDK7V
xYSmhFxQ1GAYCad8zuFI7vABrjsyyRJKVe42NebmrACJtCQZm/pmK0ROYLN5X4+cCZXwUhPWu0+4D5krP4EROOFMmnBCd1gpwNBt
DFHLzh5d2g/T/l8vKOARuC9Mn1p+TfoXi/XAMgzzfnXmwsD//pcgIX/Ey+4OL5mtqh0iuFdUeJX59rKoXgQ2o6Vb0T6NuVilPI2o
DWeDFvv48OoMd0AuynOzN15+9owrlpKrck40cu/JolS/f/HZ5xtA6edr4f1ozi0Trk+HMlHCICyVchnN2liRr7Osc66UUZ25xrZS
E1qULJoISKI7LePqZDVXn8sT+OnOTSg1At/D85YZp7FJJPsajRExY+DIzDCiMpwCmuCQPejK2NQogXea9gMGvsPdP3yZ2zE+2fjN
3aWzZ4oO7Yu/vqu2mBsnhliNVPhwgLXuehIaScvvOza5Fbdb33ErAYYCz2/UHgae8fqRJFzpQGwlefQu6iko2E7x/s7lBSVJOuI7
W8mwwC2sO6/G3xbghDGYlGMx1qrIuWK6WmV+hf/h/CQYLOrjCxWIP89/dG8h5238Qnq9CtzQuV+ZgCmfrUEzFz9I3UqJ2uVsjKnW
yt7H3GW2v0X/zvHVNEMcq9ClyO587CoX4e4d/q9YwpeyVj/fg8l48Yj+X+2/6U0Jpeazz+7Vgy2gQbX195/U+s7pC99pC2v716u+
avlsWFm/EgJTfryHV8889ROqZNrUfkt9KsVMee37Lvolt+bvHrzqmPv3FVnGKVcqBudjV7lYrtwxrV/6K9L1U3mXTS8dzWR4H7OK
kEUxVTGfi1gL5hi9syH0vVbsJO8nT/F2YrXJMxiQqvgojRAxJVcTTPbGCzahB01NviyNwEwGr8TtGNtmcKS6wHM4wJdyx5MiXyUs
0nPVSNBR2pIfm/301dKUegCMWKh/PxRAcpP8wOinL5G4MvB4YXpfK8krclQUqwiPp8QpTa06WBWbsZ7RqsaM9fjWk1oCtKD9Vw5C
o8xDevT3s7AIZ0kL+PCxlbfh2ZsZDYfY7J9zWpAxitu5B5gWtkV4/lZBbRLptKsGZaj4/+Hs7/QyyOri03aHOtl/eiPYfcrvBv/6
obv+dnB0XonLOU2206c0zVdabUq0PvrRu9HN2mVV0Pd2yEyqY382Sx5fRml/S+kCumM1TUANpqCnBzDdpPd5K6oS4yCk2ngTPex1
BgmJcHJLBaUI6IknoRbERVP4U7MqKMvHcaHUGoXocMQhiFJYl8tIqiQzgApUe8EjrnDuAHAWzj6IactqsXmhArpKWrw1WSXTqdZK
jRbSCkzVpNv+S1euzoGiUokyrRe7WuP0J9ZAVllwSklVQ7/V5Z84PKbNrKcX9FzEU3DK2wFSpCV1x34ByvJyMPj5CTRY43BKRY3j
sw2ttJ+/Rzbn97r0C97cYOd2halHUNvG/yZORcE+qqDbWit2TsJtSR3qKDiqc4s+PrSe6rZ8EVERN77sTjdvRF+nUoFU6pPco5mC
Sspw/9LTMdZtv1T+05sywdG7/qLBxqSLTL5UV2bMZLMLn72NUiU9+PJmebe22xSZcZB5PFNK0ty6Mo4XvBddfo4spnxVj/Jl4tOi
amte+NWL0oU/WrCopClf3uVoK/awKSQ3zpPr7ha5g/4E5cu50eK/aaTPkcXG2fpHZ+Mriz+CrVXpXoKYttHE9QxKxWlTxyo55Ekw
4lg5cKhOItMJfFeXuYVTeq+yITJ0U1bUTD+NduhiZC6Yl83ftlskV8z6pkOuFEgsSByNSd8QkPszu2rVe4am70AgkeFBGzGLU6pF
1bOol3TGN3TEO1rxaMkIMBA9kNj/E0cuocpA+BHj2KV4VD1wFcmIio0dOObudYnVPs63lcu5TTK2D+TkapDWjNjD0780o5AmQfif
WB/m5aN2IxKTgf3UsFNmHTRt4zgL2bOXmem4T9hP50qQkO/K+cq3r30EDS/+0owOrkpYx+/6+xYXfl6dHX1H7zf92Xe4i7G1yjXn
y3EOEIVojln0KXWPyjVdBd2FDqo4JCfGqvFk6XaZtBUlqZzFfqO1vIo44Q5zVRNebKWrbe6Y+uJD8cuF5ZWusX9dHd1sPEcXIduf
1l3Z0QXyx+LzmHjorOc+u9EbCPGM+5X9C6/ca29vb9eZ8S/N2jLe3f1FphTwMsyG0PaaDl3E4txurKJLh/5UZoU1gTnmcgs7YkrO
tZASFwyRyVZQ63DNOJAKOdcOoFfPBELJAeK804YVkXrpzQJ13h7am0mCEBEFhVHyZCukC96SciEhUmvZkGXICwcGV0n46tTGwJga
mvZdJ81mP1yvL0VI+EuqnLUG6S1xASNBQBgOFcHaBREzB7Z3keLOyiqsMT1b1cLFK2ycolv+6lkw5RNUgKZoB/8ERM1nZ2iwfvep
yJ3I77kHoyGa5YQwUbeOKfapXiOhNLgAag54+Ny/KvWkoJwTSgTJdb9YUnIn9Kf1IX9wXa8XT/EJQAhCmUeiUIrCWUz1WwpKlQAi
w/uOY5Ay1qlhwQycenDqMeCuFNL6T6XSh0dfomYZMgwvkO5Pna1gs4aCOFOoZsGfnyBZovOZHz9ayaGH6pmnQI1aZf5JSdCjGtLi
KW1nh9KTykeNwmLKqaowvmjnp6z4qeFtufKr0f5iJ2AKgPV4Mv/9Wjy4tzbTiR3cF9fA3P9LSo/iC+BpVQ5b5DK7WYpWRjY9WNa3
NCDEDIxQYfD45Fv7FMOxNTBufIjd4rhkmNNdngunxyxrXBqo6igaXlTII2nK/Ft8kYuZGjoXisJCDAQgZMYYT9n1IbpmC2XyJ3pH
ilSHl53D3aYiZK7Zpr6HiLPlb3gZGXHcPxCB+DcIzP9tzUilrOMtlFtwlHERICIl1AMRlr+J32ZnqLtd78s2d4DBUc1fCZDsKfD7
CQX/nHrVHmYmgJkXD/QskFQ+ww2QcmgW6ymB1/ocf6MCOzwYIV4SN1waNgHOJhO468nAbXSTRqHnK5uTWTD1URS0DrBxNoDwrkrG
nRAgieT5JiBFbuz36HYK2UKoi/UAd0TI5HYphLy49AlknPKjfKdCQof+3nYOzlSGj3dtp5O3+JA3puJxKJdwRHXINAUaUoq4tbkB
2WJpYlHWJ9K4gf1aMnjJ6wmTyNljIjdlOTMDmetMgFGk0hDM1MYNiJpQQzOu64tNkST9OmuL+Ng+LNr1d+ACzzzjdy0FAN1OnATv
oa8pJfhAlWWRIKggFcqZg/0kgVKe6rSWyjFjhGgJPIcRhUtJMJWlW1XxNW+bKTmZHU8Jq3LS1RDbVsb5crPRSuUiQZhgm/M44Lcq
WxBDX9KYnsfYrF6JyizYyrsQcTl8JlToRIePZPPbT7pra8BIeo4w8NZ1IJNqiogpFCRimODGviLzoJb1FUXHNJuo6lKVYTiK65xG
uwjhWpEIEQ2NgBpDpEqnfwIrwsfE4WxlFTWiPgtjhRiF3UYigCUQHcQaF9igv69puW35iXa2qcixy1TGayJaASQLMGbtPBmdp0aR
6ISohtHRb4At+WHUPEOOfyFUjlC+gavN7R1Iq2FUJ8k/bO/C1WP8SMagsyguwK970S6Q5S+Cq5o2bFijdOXlety/hzSLLJ5ZwyFH
L9l2gFOS9Fo3b5Vk6aXFOA7S9NKdCdWQp0B3RtOw0ySH1Cx4bgfNdHLFVsJR2UKqpCp1NKQKu2yXC3XyQe0eBxKZa1pJFHKNGEUQ
Wjf5ykgiW5E1lswgsIscSMlAyZSaRqhIHt8TrNOY3WONtuGwUE2sYS84xK2m6ytk5kmNaKEygNV9CNOp3oJF8fRTcfJGptMCjbxQ
1ngxU7Ed3Xw7p84nz6gucsUlD2d6bpfz+xE+l8+PDd/1oGec2GGe75PFNRSnfp7Cey96tJIjwE1WIvJaOUVeH20p92AiW6gIEznC
PsD+S2ZM66cLIPOdVyw3PypXAFjBXlIzdFAQvHdUpyjScM+zNPa9RJTECcOIbigpxYQHghRF+f65mA0fqRzhrL+bUKsZLlu1kBMG
44rX3sjRNDtAeOJb2nONBsBIECeIVzVlCEpVjGuuP26c0iqEGAFRy0q57z+aT+I4zQi9R9wHCEBARV0USWgpmrfPI9dW5QHQDdu7
gzmOtYW0JecagsCFarcDLahCZAxrww7uUx8kYEIZX/KkobDZqC7NMAttBRsfUsBUKPJIfjpFViTLYBSFn2PvxFlWZpB5U5VOgSjR
lNAPylKF0Nr6HBDlUpslD7ZZXiwxrU9MgOeuOxA894oKHgW8g7xa4fvfHb4cdbpGOuZ3RFUibqBLSHwfW9G4y9CSHxerUQChGYdx
BnrX8ITuTndNHuZV366drkSm2VJ+iJdtVa0MUlNRMSZ2qygRdYkaOxEyVYrPtuJOwawhXWzDLiKoElrUzfpmBM8kMryOg9eWsR/A
YV9gJon/J7iyUyHpUFU0Brjyb5BSTKGFCIsK/P91ivHDao+YJ5MVp5f+PcTeEJj8u1X6OH+y+gcSRBM6MIqAFynQrjZEI1fWtAQi
9d9NsNAIf7wMIi+QmLMuW9VRvi1ADrKfAQtYx5wlMcCPTvgHNoTwJCZmSLwy/jlJkzHR6O1mHgMXHhdgKdl/4cQXbOD+C/X8yqeQ
tl2B87Xc/uKfkyqiblT6j1ZZj1+o31ohRV35ejUgAcn8jSkTx9S8EuMJy8CocBw3cmVaFjjMtKQKK+WQon05VxYTjmsVEby06vcf
OHqHJiZcwJSgWqNQgCxprQidRjngwHLcOUHExdi/dJc/1tNuRipNVO7g2fvcWLIS1CGVJk7WwQ3qylmeMAjxfQd2Kg+kCTOokRe1
z5OoUpusbaXsXZLau6UKsIItPLS3Zc1MAaFTVhYZVdBMUwQUyaiWRSIkc7Bj26lTEUg01BEK6UYHUAQuBAhUY5CuLTjCIsfHSw9S
ZBRsato5F8JuK6UkqLparOZcicLOOmkWgoWY1QGi5ipjUSjEKg2Z7dx4pny2hMF8eJG6sF6k3/bEB42OaWs0N6iA10IqEPJ96RRB
8K6bDxLZtkZmUHIa58MXjmfowuDCXiO+7UMfK6uioCYaj2RFksyzGZLQfDyihThQru0VUqexXjV8hy2cVsWHV0oM330SQg91OyRR
1vc4RibLx8r7uuxgHEmaXg2OI8nTS8o1EH7NqUnJ1GvtzP3WNSm5+q39c80KvkewQTt5uq0oCvt8X4jiFKPsVlHiOinINAJG2eTr
F02metaoHK7CLnI0JVuU09JeBL1y4tuER2H3lDXiUIKhKhZ6aq6sLSEzj2t4Uzmv/qanpvtEiLEYUx/0ZZrl8aYTGXCFmpo5Na/+
XO1KtgR9Jcm1fca+C/jwsgWfMQ5aW+GZh7osbS3PSoyRjSUqiImWUJ2Io1imQ92ojB0DGN4GdIKzRb4ONLgILE+j4LYyx1/HhdBK
n7ZnBCOPMEAch3AAgcY0cFRiOV3yaqWVzInKxsR4RSCf+pYikNr0vyLwmzIOr7SAYQCIQpRRVAYlMzIpBI4AG38tJem6FkGAP5kl
vOX1MJ97NjnnsChL/m9PqMZdhbQQpmqOEvWlkWurcGaodqS/SwlaFkgaT6TfGGYC9aZuHan++dslp0WmGGr0jXzdlH/UpncWE1J7
9S0f2Tz2B7VOWXngN53jYYm4YvNFm720Doij296zTbOadTT5Z7N9qwxhZ4CAir4jbbmlAa2xh9YVyjuZRAbazAJRcLxZSN628i4B
mAdrhtDDI/P7TgayLgUE950dEl0icO47FKJdKpAucoMFBOAICk+oRiKSikUdraBUKSZvOLcDBORHedkSWFfQNu4VX4+Kd0pDvSkN
RpOumttuJVpzhiaOYpecGYOnb1ZBJK4dcxrTYPxLkUZjn5mQQVAR05FjMl8UkVXdSjx2ECKaWDZtyCwleMxLqmEqDN5MeduWMJkh
JLcrcnCE4GZNFhAmejK1bT8JHbsrWVGtPRy3XdnwonUdR1zZcGkGEADi9YfF7i+Oh8X8kwTxCwB4Pu7wQwDw7ZLDoeRpZ6dtiQCA
AwMAQOD/bJimpl3Qlh8Vkp/GaHZsguom76+H7G7gV52JtdPAjDw0Ue62otaVIaJM3r6s/b3KE0g3sxYQJfHaSUfEKIKJ3TCJetEn
7qu/DUz32CRnJi7ikKyqU51NUEN23bvGiMPtxPYGYtQy5BoAk914PJ9yMPG+wmBOdzmOjpCRLqFwRkVEXG4DvyRByIoa5Sr1kuGa
QXRknNHMgSwe1XSP2x6SyZ04kO+ShfV9uK9UQqPd+rgPCyI0g7wkz4VXUjy/ZgDPkEYN84lLF8cvX3ivK3bxzJ3C6qqJOSmjAMhK
sijlByWGNslwlU0DLAM3GEAB1eBQtjCjTgEWkCAusJUSIAD6ucLUDGN3e2O2zurmEYerr/XBpD6w6g6v8EAizlcrsThWJFIrPZcA
Ruc6Q2XDB+xvYBj4PPskh22bzi/jxYaNk5lhz8QJmLHBjQWRsO1aTGC3hLdeFFaoP0QNG5pMTlcqdKcNrFoJZRqPbEDnzx/8F9i/
gpG2df5PpnGosjUAC+SQBhzIho0kaGlcgUMypWQe7tjTbZEA2KsYFsI3sBpsYIEayDnifMg/4kJ1JqetCzawVH2Y1RRAbMsFT21N
A5yF1C0V601Nqga8RNrDOmZqyYzvu6b422WyMDYPIYBmmwxpvtS9SpLhluoMMR/q8dY/HQ6UTIg+b4Wx6RchIvXvZFoUVTYdOVku
WLDCEjVBAIL4UUGpFwZZWBHAhDRZcgVRIPBJHBD7RTRwfS8uSN0WDxjtlnhZQVJK9XLgrEYyKkslp5EtBYUEOdLSS0mJ+Vc6DID1
VsOpIE2JTcNYOL8YBYTJ0pi0fI5GPsbw+gtJ3SPc6ihV9yRUQBFIjU0+EWpCGtxHW8Z7UXg8yWxzfRZy5sx5i+eWc012y9099rKs
HZR1WBuV+FNkDLtgehaMRgYzsENYiwWYQpHgiZCqmyhLKfgvXGp+C73tzAPlNIKIgHsh4jLui5KykmSJZsU2sH1BK+Kpt7BK4tGW
AlFIWPQRDYDmsfAqjBDzVGKt/mK3R/I6rlzgapWWsKRnQ7fEI8iFSAg+6hTUtHq7kTVB372Q0h7GoYbHcQl1Uc4WJprtwxr1BEOX
yQ6Y4qAabtxNRfMrT9Ok5Xw5L958mNx0y213JA59+4GmE7jrnhmu2ui0M4L9KUQW0S+mz0MzXRcpSrQYv4sNgUhI1KpdhzZdOm2R
xKKb1RMpepj4ML3sHJxcPpNvyHAoWMIdDoyQZFSMdC++wEKLjNrqK0ek+UYy0I9zSpaIJcZYrFYlKqbaVxqMC424cF1LeLDbHg5y
lToyiWo1ZymBb0aAhIiVFbhelHGKSv5DFue4aGLz3odo4hptdNEjYogxbiREXGicRDpI74A2awhxSMXHnTgezjkvAZrAeHEaZhd0
uOCiSy477oRrvkZhGPCsVW6D9SqUxDNeJnikVDM63spsiw/W3167QkvH1WaT7PAj8D6yEFMutfUxzcvz9f58f/9fY+MTk1PTM7Nz
8wuLS8srq2sYEOi8gUEgsddpfa2x/YUM6tDTLMS2Rce5gMKxUiokDrLarD3We62NWn7H1lhI1LRI1FChRpBiBqSrvitGpyzs3nnG
2gAaLQJ/ufrULteoGFnflvZ+c0Cgb/YqCk4rY+YEeZ/Jlqpa5GisajmOxu/TmEbJ4y9bAyQAQANTAhQCACihgakGQICiDnw11J72
kXghsh6vbTYdNRkHNYRUVFnBqF3Xa1yGq7NOlclq/Kvhd5TYrhM6u10xcmaz5n1VpFWRPXHafzxCeWiaMmuZeW1P3f9PV6VNIdfe
Oy6gaOdM9jfVPYspZLJ4oJYr+XDojiOxl04c+2iggrC2nB7laca5DBEvxMlDwq2Km5sZvk/SaHLTzZVPCTlNi9Y9ntJE508jOyQn
Jg2xWLvH4yQFJq5Qc3v4+YEWLTucJh7MhtPUSEytcl46ovjb1HWLmc5u4xbfPxD7+S/zcwA=
"""
INSTALL_FILES = {
    "/manifest.webmanifest": (MANIFEST, "application/manifest+json"),
    "/sw.js": (SERVICE_WORKER, "text/javascript; charset=utf-8"),
    "/icon-192.png": (base64.b64decode(ICON_192), "image/png"),
    "/icon-512.png": (base64.b64decode(ICON_512), "image/png"),
    "/icon-maskable.png": (base64.b64decode(ICON_MASKABLE), "image/png"),
    "/baloo-2.woff2": (base64.b64decode(FONT_BALOO_2), "font/woff2"),
    "/nunito.woff2": (base64.b64decode(FONT_NUNITO), "font/woff2"),
}


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        show_message("MinKitchen couldn't start.\n\n%s" % e)

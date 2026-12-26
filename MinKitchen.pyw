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
import zlib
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
<meta name="theme-color" content="#ffd968">
<link rel="manifest" href="manifest.webmanifest">
<link rel="icon" href="data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%22%20viewBox%3D%220%200%2032%2032%22%3E%3Crect%20x%3D%221.4%22%20y%3D%221.4%22%20width%3D%2229.2%22%20height%3D%2229.2%22%20rx%3D%228%22%20fill%3D%22%236c6cf2%22%20stroke%3D%22%23241f19%22%20stroke-width%3D%222.4%22%2F%3E%3Cg%20fill%3D%22none%22%20stroke%3D%22%23fff%22%20stroke-width%3D%222.2%22%20stroke-linecap%3D%22round%22%20stroke-linejoin%3D%22round%22%3E%3Cpath%20d%3D%22M10%207.5c-.9%201.3%20.9%202.3%200%203.6%22%2F%3E%3Cpath%20d%3D%22M16%207c-.9%201.3%20.9%202.3%200%203.6%22%2F%3E%3Cpath%20d%3D%22M22%207.5c-.9%201.3%20.9%202.3%200%203.6%22%2F%3E%3Cpath%20d%3D%22M6.5%2017h19a9.5%209.5%200%200%201-19%200z%22%2F%3E%3C%2Fg%3E%3C%2Fsvg%3E">
<title>MinKitchen</title>
<style>
  @font-face{font-family:'Vollkorn';font-weight:400 900;font-display:swap;src:url(vollkorn.woff2) format('woff2')}
  @font-face{font-family:'Hanken Grotesk';font-weight:100 900;font-display:swap;src:url(hanken-grotesk.woff2) format('woff2')}
  /* Each tab floods the page with one flat color (--page), sets its headings and links in a deep
     --on-page, and has one --accent for its main button. Everything else is white, black or pale.
     A black outline with a hard shadow means "you can press this", so nothing else gets one. */
  :root{
    --yellow:#ffd968; --aqua:#a5dde2; --peri:#8496f8; --coral:#ff7d71;
    --good:#dcedc6; --warn:#ffe9a6; --bad:#ffdcd7;                  /* pale, so they sit quietly on any tab */
    --butter:#ffe08a; --blush:#ffcbe1; --mist:#c4eaec;              /* recipe covers */
    --ink:#1c1a1f; --muted:#5d5863; --line:#e6e2e8; --field:#8b8590; --card:#fff; --soft:#f3f1f5;
    --out-ink:#a81c2b;
    --page:var(--yellow); --on-page:#12327f; --accent:#b7c7ff; --accent-hover:#a3b6fb;
    --serif:'Vollkorn',Georgia,'Times New Roman',serif;
    --edge:1.5px solid var(--ink);
    --navh:0px;
  }
  html[data-tab=inventory]{--page:var(--aqua);--on-page:#9c0a69;--accent:#ffbfe0;--accent-hover:#ffabd6}
  html[data-tab=recipes]{--page:var(--peri);--on-page:#15154a;--accent:#ffd968;--accent-hover:#ffcd3a}
  html[data-tab=restock]{--page:var(--coral);--on-page:#4d0920;--accent:#ffd968;--accent-hover:#ffcd3a}
  *{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
  html{min-height:100%;background:var(--page);overflow-x:clip;scrollbar-color:var(--ink) transparent}
  body{margin:0;color:var(--ink);font-family:'Hanken Grotesk','Segoe UI',Roboto,Helvetica,Arial,sans-serif;
    font-size:16px;line-height:1.45;font-weight:500;padding-bottom:150px;overflow-x:clip;max-width:100%}
  h1,h2,h3{margin:0}
  h2,h3,.title,.group-h,.btn,.fab,.nm,.cfmsg,.caltitle,.tclock{font-family:var(--serif);font-variant-numeric:lining-nums}
  button{font:inherit;cursor:pointer;border:none;background:none;color:inherit;padding:0}
  input,select,textarea{font:inherit;color:var(--ink)}
  input,textarea,select{accent-color:var(--ink)}
  svg{display:block}
  ::selection{background:var(--accent);color:var(--ink)}
  ::placeholder{color:var(--muted);opacity:1}
  :focus-visible{outline:3px solid var(--ink);outline-offset:2px}

  /* ---- top bar and tabs ---- */
  header{position:sticky;top:0;z-index:20;height:60px;padding:0 10px 0 18px;display:flex;align-items:center;background:var(--page);color:var(--on-page)}
  header .title{font-size:23px;font-weight:900;flex:1;letter-spacing:-.2px}
  header button{width:44px;height:44px;border-radius:10px;display:grid;place-items:center}
  header button:hover{background:rgba(28,26,31,.1)}
  header button svg{width:24px;height:24px}
  nav{position:fixed;left:0;right:0;bottom:0;z-index:30;background:var(--card);border-top:var(--edge);
    display:flex;gap:4px;padding:6px 8px calc(6px + env(safe-area-inset-bottom))}
  nav button{flex:1;display:flex;flex-direction:column;align-items:center;gap:1px;padding:5px 2px 6px;border-radius:10px;font-size:13px;font-weight:600}
  nav button .food{width:30px;height:30px}
  nav button:hover{background:var(--soft)}
  nav button.active{background:var(--page);font-weight:700}
  .food{flex:none;width:44px;height:44px;overflow:visible}

  main{max-width:1080px;margin:0 auto;padding:6px 16px 30px}
  .viewhead{display:flex;align-items:baseline;flex-wrap:wrap;gap:0 14px;margin:4px 0 14px;color:var(--on-page)}
  .viewhead h2{font-size:clamp(38px,6vw,54px);font-weight:900;line-height:1.05;letter-spacing:-.8px}
  .viewhead .count{font-weight:600}
  .group-h{font-size:22px;font-weight:800;line-height:1.2;color:var(--on-page);margin:28px 0 10px}

  /* ---- search and filters ---- */
  .tools{display:flex;gap:8px;margin-bottom:18px}
  .search{flex:1;min-width:0;display:flex;align-items:center;gap:8px;background:var(--card);border:var(--edge);border-radius:10px;padding:0 6px 0 12px;height:44px}
  .search:focus-within{outline:3px solid var(--ink);outline-offset:2px}
  .search svg{width:19px;height:19px;flex:none}
  .search input{border:none;background:none;outline:none;flex:1;min-width:0;height:100%}
  .search .clearx{flex:none;width:32px;height:32px;display:grid;place-items:center;border-radius:8px}
  .search .clearx svg{width:15px;height:15px}
  .search .clearx:hover{background:var(--soft)}
  .dirbtn,.csel.filter{height:44px;background-color:var(--card);border:var(--edge);border-radius:10px;font-weight:600;font-size:15px}
  .dirbtn{flex:none;width:44px;font-size:18px}
  .csel.filter{padding:0 32px 0 12px}
  .dirbtn:hover,.csel.filter:hover{background-color:var(--soft)}
  .chevsel{appearance:none;-webkit-appearance:none;
    background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 12 12'%3E%3Cpath d='M1 3.5h10L6 9.5z' fill='%231c1a1f'/%3E%3C/svg%3E");
    background-repeat:no-repeat;background-position:right 11px center;background-size:10px;padding-right:30px;cursor:pointer}

  /* ---- shared card parts ---- */
  .panel,.shelf>.card{background:var(--card);border-radius:14px}
  .shelf{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,430px),1fr));gap:14px}
  .nm{font-size:20px;font-weight:700;line-height:1.2;overflow-wrap:anywhere}
  .sub{color:var(--muted);font-size:15px;margin-top:3px}
  .sub>span+span::before{content:", "}
  .notes{color:var(--muted);font-size:15px;margin-top:8px;white-space:pre-line}
  .chips{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
  .chips:empty{display:none}
  .chip{font-size:14px;font-weight:600;line-height:1.3;padding:3px 9px;border-radius:6px;background:var(--soft);white-space:nowrap}
  .chip.ok{background:var(--good)} .chip.low{background:var(--warn)} .chip.out{background:var(--bad);color:#8a1220}
  .linkbtn,.addline,.addsec,.addpack{color:var(--on-page);font-weight:600;font-size:15px}
  .linkbtn:hover,.addline:hover,.addsec:hover,.addpack:hover{text-decoration:underline;text-underline-offset:3px}
  .cardactions{display:flex;gap:4px 18px}
  .cardactions .linkbtn{padding:9px 0;margin:-4px 0 -8px;color:var(--muted)}
  .cardactions .linkbtn:hover{color:var(--ink)}
  .card[role=button]{cursor:pointer}
  .empty{text-align:center;padding:44px 24px;background:var(--card);border-radius:14px;color:var(--muted)}
  .empty .food{width:88px;height:88px;margin:0 auto 10px}
  .empty .nm{color:var(--ink);font-size:24px;margin-bottom:4px}

  /* ---- prepped: the bar is the container, emptying as servings get eaten ---- */
  .meal{padding:16px;display:flex;flex-direction:column}
  .meal .row1{display:flex;gap:14px;align-items:flex-start}
  .meal .food{width:60px;height:60px}
  .meal .portion{margin-top:auto;padding-top:14px}
  .portion{display:flex}
  .portion button{width:48px;height:42px;border:var(--edge);background:var(--card);font-size:22px;font-weight:600;line-height:1}
  .portion button:first-child{border-radius:10px 0 0 10px} .portion button:last-child{border-radius:0 10px 10px 0}
  .portion button:hover{background:var(--soft)} .portion button:active{background:var(--line)}
  .portion .bar{flex:1;height:42px;border:solid var(--ink);border-width:1.5px 0;display:grid;place-items:center;font-weight:700;
    background:linear-gradient(var(--fill),var(--fill)) 0 0/var(--left) 100% no-repeat var(--card)}
  .ok{--fill:var(--accent)} .low{--fill:var(--yellow)} .out{--fill:var(--bad)}
  .meal .cardactions{margin-top:10px}

  /* ---- inventory and restock: rows on one white panel ---- */
  .panel{padding:2px 16px}
  .panel .card{display:grid;grid-template-columns:44px minmax(0,1fr) auto;gap:0 14px;align-items:center;padding:13px 0}
  .panel .card+.card{border-top:1px solid var(--line)}
  .panel .nm{font-size:18px}
  .panel .notes{margin-top:4px}
  .stock{text-align:right;font-weight:700;font-size:17px;font-variant-numeric:tabular-nums;min-width:76px}
  .stock i{display:block;height:7px;border-radius:4px;margin-top:6px;background:linear-gradient(var(--fill),var(--fill)) 0 0/var(--left) 100% no-repeat #dedae1}
  .stock.ok{--fill:#4aa3ac} .stock.low{--fill:#e9ac1c} .stock.out{--fill:#c9394a}
  .panel .cardactions{grid-column:2/-1;margin-top:5px}
  .cols>.group-h:first-child,.cols>div>.group-h:first-child{margin-top:0}

  /* ---- recipes ---- */
  .recipe{display:flex;overflow:hidden;min-height:112px}
  .shelf>.recipe{transition:transform .12s}
  .shelf>.recipe:hover{transform:translateY(-2px)}
  .recipe .cover{flex:none;width:96px;display:grid;place-items:center;background:var(--c)}
  .recipe .cover .food{width:66px;height:66px}
  .recipe .about{flex:1;min-width:0;padding:14px 16px;display:flex;flex-direction:column;justify-content:center}
  .missing{margin-top:7px;font-size:15px}
  .missing b{font-weight:700;color:var(--out-ink)}
  .missing.all{color:var(--on-page);font-weight:600}
  .needsamt{color:var(--on-page)}

  /* ---- buttons ---- */
  .btnrow{display:flex;gap:12px;margin-top:14px}
  .btn{flex:1;min-height:46px;padding:9px 16px;border-radius:10px;font-weight:700;font-size:17px;line-height:1.2;text-align:center;border:var(--edge);background:var(--card);box-shadow:0 3px 0 var(--ink)}
  .btn:hover{background:var(--soft)}
  .btn:active,.fab:active{transform:translateY(3px);box-shadow:none}
  .btn.primary{background:var(--accent)} .btn.primary:hover{background:var(--accent-hover)}
  .btn.danger{color:var(--out-ink);flex:none} .btn.danger:hover{background:var(--bad)}
  .btn.copy{flex:none}
  .fab{position:fixed;right:16px;bottom:calc(88px + env(safe-area-inset-bottom));height:50px;padding:0 20px 0 15px;border-radius:25px;background:var(--accent);
    align-items:center;gap:7px;font-size:18px;font-weight:700;border:var(--edge);box-shadow:0 3px 0 var(--ink);z-index:25}
  .fab:hover{background:var(--accent-hover)}
  .fab svg{width:20px;height:20px;stroke-width:3}

  /* ---- sheets and forms ---- */
  .scrim{position:fixed;inset:0;background:rgba(28,26,31,.55);z-index:40;display:none;align-items:flex-end;justify-content:center}
  .scrim.show{display:flex}
  .sheet{background:var(--card);width:100%;max-width:600px;max-height:92vh;overflow:hidden;border-radius:16px 16px 0 0;display:flex;flex-direction:column}
  .sheet:focus{outline:none}
  .sheet-scroll{overflow-y:auto;min-height:0;padding:22px 20px calc(24px + env(safe-area-inset-bottom))}
  .sheet h3{font-size:28px;font-weight:900;line-height:1.1;letter-spacing:-.3px;margin-bottom:16px;overflow-wrap:anywhere}
  .sheet .group-h{color:var(--ink);margin:26px 0 6px}
  .rd-top{display:flex;align-items:center;gap:16px;background:var(--c);margin:-22px -20px 16px;padding:20px}
  .rd-top .food{width:84px;height:84px}
  .rd-top h3{margin:0}
  .rd-top .sub{color:var(--ink)}
  .field{margin-bottom:14px}
  .field label,.fieldhead{display:block;font-size:15px;font-weight:600;margin-bottom:5px}
  .fieldhead{margin-top:18px}
  .lblhint{font-weight:500;color:var(--muted)}
  .field input,.field textarea,.field .csel,.field .cdate,
  .altprep,.sectitle,.altname,.altnum,.altunit,.ckpick{border:1.5px solid var(--field);border-radius:8px;background-color:var(--card);outline:none;font-weight:500}
  .field input,.field textarea,.field .csel,.field .cdate{width:100%;padding:10px 12px;min-height:46px}
  .field .csel{padding-right:30px}
  .field input:focus,.field textarea:focus,.altprep:focus,.sectitle:focus,.altname:focus,.altnum:focus,
  .csel:focus,.cdate:focus{outline:none;border-color:var(--on-page);box-shadow:0 0 0 2px var(--on-page)}
  .field textarea{resize:vertical;min-height:84px;display:block}
  .grid2{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:12px}
  .hint,.subhint,.nuthint{font-size:14px;color:var(--muted);margin-top:6px}
  .stepper{display:flex;border:var(--edge);border-radius:10px;overflow:hidden;flex:none;background:var(--card)}
  .stepper button{width:40px;height:38px;font-size:20px;font-weight:600;line-height:1}
  .stepper button:hover{background:var(--soft)} .stepper button:active{background:var(--line)}
  .stepper .val{min-width:44px;height:38px;line-height:38px;text-align:center;font-weight:700}

  /* recipe editor */
  .sec{background:var(--soft);border-radius:12px;padding:12px;margin-bottom:10px}
  .sechead{display:flex;gap:8px;align-items:center;margin-bottom:10px}
  .sectitle{flex:1;min-width:0;padding:9px 11px;font-weight:600}
  .req{padding:10px 0 12px;border-top:1px solid #d8d4db}
  .reqbar{display:flex;flex-wrap:wrap;align-items:center;gap:4px 14px;margin-bottom:7px}
  .reqbar .reqctrls{margin-left:auto}
  .optchk{display:inline-flex;align-items:center;gap:6px;font-size:14px}
  .optchk input{width:16px;height:16px;margin:0}
  .reqctrls{flex:none;display:inline-flex;gap:2px}
  .reqctrls button,.altx,.pk-rm{width:30px;height:34px;border-radius:8px;color:var(--muted);font-size:14px;font-weight:700;display:grid;place-items:center;flex:none}
  .reqctrls button:hover,.altx:hover,.pk-rm:hover{background:#e0dce4;color:var(--ink)}
  .altrow{display:flex;gap:5px;align-items:center;margin-bottom:5px}
  .orlbl{flex:none;font-weight:700;text-align:center}
  .orlbl:empty{display:none}
  .altname{flex:1;min-width:0;padding:9px 10px}
  .altnum{flex:none;width:54px;text-align:center;padding:9px 4px}
  .altunit{flex:none;width:76px;padding:9px 20px 9px 9px;font-size:15px;background-position:right 7px center}
  .partmeta{display:flex;gap:5px;margin-bottom:7px}
  .altprep{flex:1;min-width:0;width:auto;padding:7px 10px;font-size:14px}
  .orsubline,.andline{margin-top:2px}
  .orsubline .linkbtn,.andline .linkbtn{font-size:14px;padding:4px 0}
  .orline{margin:4px 0 8px;font-weight:700;font-size:14px}
  .addline,.addsec,.addpack{display:block;padding:7px 0}
  .altnum,.packrow input,.convrow input,.ck-in{-moz-appearance:textfield}
  .altnum::-webkit-inner-spin-button,.packrow input::-webkit-inner-spin-button,.convrow input::-webkit-inner-spin-button,.ck-in::-webkit-inner-spin-button{-webkit-appearance:none;margin:0}

  /* inventory amount lines: [amount][unit] x [count][remove] */
  .packrow{display:grid;grid-template-columns:minmax(0,1fr) 112px 12px 64px 30px;gap:6px;align-items:center;margin-bottom:6px}
  .pk-count,.unitghost,.amtx,.conveq{text-align:center}
  .unitghost{color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .convrow{display:grid;grid-template-columns:1fr 88px 12px 1fr 88px;gap:6px;align-items:center}
  .convrow input{text-align:center}
  .srcrow{display:grid;grid-template-columns:minmax(0,1fr) 30px;gap:6px;align-items:center;margin-bottom:6px}
  @media(max-width:380px){
    .field .cdate,.field .csel{padding-left:9px;font-size:14.5px}
    .field .cdate{gap:3px;padding-right:8px}
    .convrow{grid-template-columns:1fr 72px 10px 1fr 72px;gap:4px}
    .convrow input,.packrow input{padding-left:4px;padding-right:4px}
    .convrow .csel{padding-right:20px;background-position:right 6px center}
    .packrow{grid-template-columns:minmax(0,1fr) 92px 12px 48px 30px}
  }

  /* recipe page */
  .servscale{display:flex;align-items:center;gap:10px;margin-top:14px;font-weight:600}
  .rd-ing{display:flex;gap:11px;padding:9px 0;border-bottom:1px solid var(--line)}
  .rd-ing .mark{width:22px;height:22px;margin-top:1px;border-radius:6px;display:grid;place-items:center;flex:none;font-weight:700}
  .rd-ing .mark svg{width:14px;height:14px;stroke-width:3.4}
  .mark.have{background:var(--good)} .mark.no{background:var(--bad)} .mark.opt{background:var(--line)}
  .rd-steps{white-space:pre-wrap;line-height:1.6;overflow-wrap:anywhere}
  .rd-steps code{background:var(--accent);padding:2px 7px;border-radius:6px;font:700 1em 'Hanken Grotesk',sans-serif;word-break:break-all}
  #phoneUrl{white-space:nowrap}
  .rd-steps .timer{background:var(--accent);border-radius:5px;padding:1px 5px;font-weight:600;cursor:pointer}
  .rd-steps .timer:hover{background:var(--accent-hover)}
  .reqtext .alt{color:var(--muted)}
  .reqtext .alt-have{color:var(--ink)}
  .reqtext .amt2{font-weight:700}
  .reqtext .orsep{margin:0 6px;color:var(--muted)}
  .optnote,.noamt,.ingnote,.prepnote{color:var(--muted);font-size:15px}
  .optnote{margin-left:4px}
  .reqtext .short,.ingexp{color:var(--out-ink);font-weight:600}
  .srclink{color:var(--on-page);font-weight:600;word-break:break-all}
  .nutrow{display:grid;grid-template-columns:repeat(4,1fr);padding:9px 0;border-bottom:1px solid var(--line)}
  .nutcell b{display:block;font-weight:700;font-size:19px;line-height:1.2}
  .nutcell span{font-size:14px;color:var(--muted)}
  .shopitem{padding:10px 0;border-bottom:1px solid var(--line);font-weight:600}

  /* I made this */
  .cookgroup{padding:11px 0;border-bottom:1px solid var(--line)}
  .cookgroup.off{opacity:.5}
  .ckopt{display:flex;align-items:center;gap:8px}
  .ckopt input,.ckline input{width:20px;height:20px;margin:0;flex:none}
  .ck-nm{font-weight:700}
  .cookrow{display:flex;align-items:center;gap:10px;padding-top:5px}
  .ck-sub2{font-size:15px;color:var(--muted)}
  .cookrow .ck-in{width:68px;height:38px;text-align:center;border:none;background:none;outline:none;font-weight:700}
  .cookrow .ck-u{min-width:38px}
  .ckline{display:flex;align-items:center;gap:10px}
  .ckpick{padding:7px 30px 7px 10px;max-width:230px}

  /* ---- menu, message, confirm, timer, loading ---- */
  .menuwrap{position:fixed;top:56px;right:12px;width:256px;background:var(--card);border:var(--edge);border-radius:12px;box-shadow:0 3px 0 var(--ink);z-index:50;padding:6px;display:none}
  .menuwrap.show{display:block}
  .menuwrap button{display:block;width:100%;text-align:left;padding:11px 12px;border-radius:8px}
  .menuwrap button:hover{background:var(--soft)}
  .menuwrap .sep{height:1px;background:var(--line);margin:6px}
  #toast{position:fixed;left:50%;bottom:calc(152px + env(safe-area-inset-bottom));transform:translate(-50%,12px);background:var(--ink);color:#fff;
    padding:11px 18px;border-radius:10px;font-weight:600;opacity:0;transition:.2s;z-index:60;pointer-events:none;width:max-content;max-width:calc(100vw - 32px);text-align:center}
  #toast.show{opacity:1;transform:translate(-50%,0)}
  #saveBar{position:fixed;left:12px;right:12px;top:12px;z-index:9999;background:var(--bad);border:var(--edge);border-radius:12px;padding:11px 14px;font-weight:600}
  #confirm{align-items:center;padding:16px}
  .cfsheet{max-width:380px;border-radius:16px;padding:20px;overflow-y:auto}
  .cfmsg{font-weight:800;font-size:21px;line-height:1.25;margin-bottom:6px;overflow-wrap:anywhere}
  .cfsave3{flex-wrap:wrap}
  .cfsave3 .btn{flex:1;min-width:104px}
  .sharecol{display:flex;flex-direction:column;gap:12px;margin-top:14px}
  .sharecol .btn{flex:none}
  #timerBar{position:fixed;left:12px;right:12px;bottom:calc(84px + env(safe-area-inset-bottom));z-index:55;display:none;align-items:center;gap:8px;padding:9px 9px 9px 16px;background:var(--ink);color:#fff;border-radius:12px;max-width:600px;margin:0 auto}
  #timerBar.show{display:flex}
  #timerBar.done{background:var(--accent);color:var(--ink)}
  #timerBar .tlabel{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:600}
  #timerBar .tclock{font-weight:800;font-size:23px;line-height:1;padding:4px 6px 0;flex:none;font-variant-numeric:lining-nums tabular-nums}
  #timerBar .tbtn{flex:none;height:38px;background:#fff;color:var(--ink);border-radius:8px;padding:0 13px;font-weight:600}
  body.timer-on .fab{bottom:calc(152px + env(safe-area-inset-bottom))}
  body.timer-on{padding-bottom:210px}
  body.timer-on .sheet-scroll{padding-bottom:160px}   /* so the last buttons can scroll clear of the timer */
  #cover{position:fixed;inset:0;background:var(--page);color:var(--on-page);z-index:80;display:grid;place-items:center;text-align:center;padding:30px}
  #cover .box{max-width:440px}
  #cover .food{width:120px;height:120px;margin:0 auto 8px}
  #cover h2{font-size:32px;font-weight:900;line-height:1.1;margin-bottom:8px}
  #cover p{color:var(--ink)}
  #cover .btn{color:var(--ink)}

  /* ---- dropdown and calendar popups ---- */
  .csel{text-align:left;display:inline-flex;align-items:center;white-space:nowrap;overflow:hidden;min-width:0}
  .csel-lab,.cdate-lab{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .cselpop,.calpop{position:fixed;z-index:100;max-width:calc(100vw - 16px);background:var(--card);border:var(--edge);border-radius:12px;box-shadow:0 3px 0 var(--ink)}
  .cselpop{max-height:290px;overflow:hidden auto;padding:5px}
  .cselopt{padding:10px 12px;border-radius:7px;cursor:pointer;white-space:nowrap}
  .cselopt.sel{font-weight:700}
  .cselopt.hl,.calcell:hover,.calbig:hover,.caltitle:hover,.calnav:hover{background:var(--soft)}
  .cdate{display:flex;align-items:center;justify-content:space-between;gap:8px;text-align:left}
  .cdate .ph{color:var(--muted)}
  .cdate-ic{flex:none}
  .calpop{padding:10px}
  .calhead{display:flex;align-items:center;justify-content:space-between;margin-bottom:6px}
  .caltitle{font-weight:800;font-size:18px;padding:5px 12px;border-radius:8px}
  .caltitle-static:hover{background:none}
  .calnav{width:36px;height:36px;border-radius:8px;font-size:22px;line-height:1}
  .calgrid{display:grid;grid-template-columns:repeat(7,1fr);gap:2px;grid-auto-rows:35px}
  .caldow{grid-auto-rows:24px}
  .caldow-c{text-align:center;font-size:13px;color:var(--muted)}
  .calgrid3{display:grid;grid-template-columns:repeat(3,1fr);gap:6px}
  .calcell,.calbig{display:grid;place-items:center;border-radius:8px;cursor:pointer}
  .calbig{height:48px;font-weight:600}
  .calcell.today,.calbig.today{font-weight:800;text-decoration:underline;text-underline-offset:3px}
  .calcell.hl,.calbig.hl{outline:2px solid var(--on-page);outline-offset:-2px}
  .calcell.sel,.calbig.sel{background:var(--accent);font-weight:700}
  .calfoot{display:flex;justify-content:space-between;margin-top:6px;padding:8px 6px 0;border-top:1px solid var(--line)}

  /* ---- phone: the filters share one line under the search ---- */
  @media(max-width:799px){
    .tools{flex-wrap:wrap;gap:8px 6px}
    .search{flex:1 0 100%}
    .csel.filter{flex:1 1 auto;font-size:14px;padding:0 20px 0 9px;background-position:right 7px center;background-size:9px}
    .dirbtn{width:38px}
  }
  /* ---- PC: tabs move up into the top bar, rows go on one line ---- */
  @media(min-width:800px){
    header{height:72px;padding:0 max(16px,calc(50vw - 532px)) 0 max(16px,calc(50vw - 524px))}
    header .title{font-size:27px}
    nav{top:0;bottom:auto;left:50%;right:auto;transform:translateX(-50%);height:72px;align-items:center;background:none;border:none;padding:0;gap:2px}
    nav button{flex:none;flex-direction:row;gap:7px;padding:5px 14px 5px 9px;font-size:16px;color:var(--on-page)}
    nav button:hover{background:rgba(28,26,31,.08)}
    nav button.active{background:var(--card);color:var(--ink)}
    .menuwrap{top:64px;right:max(16px,calc(50vw - 532px))}
    main{padding-top:14px}
    body{padding-bottom:90px}
    .viewhead{margin-bottom:18px}
    .fab{right:max(24px,calc(50vw - 524px));bottom:28px}
    #toast{bottom:36px} #timerBar{bottom:20px} body.timer-on .fab,body.timer-on #toast{bottom:96px}
    body.timer-on{padding-bottom:160px}
    .item{grid-template-columns:44px minmax(0,1fr) auto auto}
    .panel{padding:2px 20px}
    .panel .item{grid-template-columns:44px minmax(0,1fr) 110px 196px;gap:0 20px}
    .panel .item .cardactions{grid-column:auto;margin:0;justify-content:flex-end}
    .panel .item .cardactions .linkbtn{margin:0}
    .item .stock{text-align:left}
    .cols{display:grid;grid-template-columns:1fr 1fr;gap:0 24px;align-items:start}
  }
  @media(min-width:800px) and (max-width:999px){nav{left:auto;right:64px;transform:none}}
  @media(min-width:640px){.scrim{align-items:center}.sheet{border-radius:16px}}
  @media(prefers-reduced-motion:reduce){*{transition:none !important}}

.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0}
/* printable recipe (Share > Print / Save as PDF) */
#printArea{display:none}
@media print{
  html,body{background:#fff !important;padding:0 !important;margin:0}
  body>*:not(#printArea){display:none !important}
  #printArea{display:block}
}
.psheet{color:#000;max-width:720px;margin:0 auto;padding:12px 4px;line-height:1.5}
.psheet h1{font-family:var(--serif);font-size:32px;font-weight:900;line-height:1.1;margin:0 0 4px}
.psheet h2{font-size:20px;font-weight:800;margin:20px 0 6px;border-bottom:1px solid #999;padding-bottom:2px}
.pmeta{color:#444;font-size:14px}
.pnut{font-size:13px;color:#333;margin-top:6px}
.ping{margin:0;padding-left:20px}
.ping li{margin:3px 0}
.por{color:#555;margin:0 4px}
.popt,.pnote{color:#555;font-size:13px}
.psrc{word-break:break-all;font-size:13px}
.pfoot{margin-top:24px;font-size:11px;color:#777;text-align:right}
</style>
</head>
<body>
<div id="cover"><div class="box"><svg class="food" aria-hidden="true"><use href="food.svg#pot"/></svg><h2>Loading your kitchen…</h2></div></div>

<header>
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
/* ============================ FOOD PICTURES ============================
   Drawings from OpenMoji (openmoji.org, CC BY-SA 4.0), all in food.svg (see FOOD_ART in the
   Python part). The first line whose words are in the name wins, so dishes come before
   ingredients ("banana bread" is bread). Anything else gets its category's picture. */
const art=id=>`<svg class="food" aria-hidden="true"><use href="food.svg#${id}"/></svg>`;
const FOOD_WORDS=`
can: tomato paste, tomato sauce, crushed tomato, diced tomato, canned
bottle: vinegar, oil, soy sauce, fish sauce, oyster sauce, mirin, syrup, sriracha, hot sauce, worcestershire
jarred: pasta sauce, marinara, ketchup, gochujang, harissa, chili crisp, pickle, kimchi
jaryellow: mustard, mayo, mayonnaise, ghee, curry powder
jar: garlic powder, onion powder, bread flour, rice flour
sweetpotato: sweet potato
pot: soup, stew, chili con carne, broth, stock, ramen broth, dal, daal, porridge, oatmeal
curry: curry, tikka, korma, vindaloo
pancakes: pancake, crepe
waffle: waffle
pizza: pizza
burger: burger, hamburger
taco: taco
burrito: burrito, wrap, enchilada, quesadilla
sandwich: sandwich, toast, toastie
dumpling: dumpling, gyoza, samosa, pierogi, potsticker
sushi: sushi, nigiri
falafel: falafel, meatball
muffin: muffin, cupcake
cookie: cookie, biscuit
pie: pie, quiche, tart
cake: cake, brownie, cheesecake
custard: pudding, custard, flan
pasta: pasta, spaghetti, linguine, penne, macaroni, mac and cheese, lasagna, alfredo, carbonara, orzo
noodles: noodle, ramen, udon, soba, pho, lo mein, pad thai
salad: salad, slaw, coleslaw
rice: rice, risotto, biryani, pilaf, couscous, quinoa
baguette: baguette
flatbread: naan, roti, chapati, tortilla, pita, flatbread
bread: bread, bun, bagel, brioche, loaf
fries: fries
popcorn: popcorn
icecream: ice cream, sorbet, gelato, frozen yogurt
bowl: yogurt, cereal, oats, granola, bowl
jar: baking powder, baking soda, corn starch, cornstarch, sugar, flour
jarorange: peanut butter, almond butter, cashew butter, nut butter, jam, jelly, salsa
garlic: garlic
jarbrown: turmeric, cumin, coriander, masala, cinnamon, nutmeg, clove, cardamom, chili powder, paprika, cayenne, cocoa, black pepper, peppercorn, seasoning, spice, yeast, vanilla
salt: salt
coffee: coffee, espresso
tea: tea, matcha
drink: juice, soda, lemonade, smoothie, kombucha
coconut: coconut
butter: butter, margarine
cheese: cheese, parmesan, cheddar, mozzarella, feta, paneer
milk: milk, cream, buttermilk, kefir
egg: egg
shrimp: shrimp, prawn
fish: fish, salmon, tuna, cod, tilapia
bacon: bacon
poultry: chicken, turkey, duck
meat: beef, pork, steak, lamb, ham, sausage
beans: bean, lentil, chickpea, edamame, kidney
chili: chili, chilli, chile, jalapeno, serrano
pepper: bell pepper, pepper, capsicum
onion: onion, shallot
ginger: ginger
tomato: tomato, tomatoes
potato: potato, potatoes
carrot: carrot
cucumber: cucumber, zucchini
broccoli: broccoli, cauliflower
greens: spinach, lettuce, kale, cabbage, bok choy, greens, chard, arugula
corn: corn
eggplant: eggplant, aubergine
mushroom: mushroom
peas: pea
radish: radish, beet, turnip
avocado: avocado, guacamole
olive: olive
herb: herb, basil, cilantro, parsley, mint, dill, oregano, thyme, rosemary, bay leaf, bay leaves, scallion, green onion, chive, methi, curry leaves
lime: lime
lemon: lemon
orange: orange, clementine, tangerine, mandarin
banana: banana
apple: apple
pear: pear
peach: peach, nectarine, apricot
strawberry: strawberry, strawberries
blueberries: blueberry, blueberries, berry, berries
cherries: cherry, cherries
grapes: grape, raisin
mango: mango
pineapple: pineapple
watermelon: watermelon
melon: melon, cantaloupe
kiwi: kiwi
chocolate: chocolate
honey: honey
peanuts: peanut
nut: cashew, almond, walnut, pecan, pistachio, hazelnut, nut, seed
ice: ice`.trim().split("\n").map(l=>{ const [id,words]=l.split(": ");
  return [id,new RegExp("(^|[^a-z])("+words.split(", ").sort((a,b)=>b.length-a.length).join("|")+")(s|es)?([^a-z]|$)")]; });
const CAT_ART={
  "Protein":"poultry","Vegetable":"carrot","Fruit":"apple","Dairy":"milk","Grain/Starch":"bread","Oils & Fats":"bottle","Baking":"jar",
  "Sauce/Condiment":"jarred","Canned & Jarred":"can","Frozen":"ice","Herbs & Spices":"herb","Nuts & Seeds":"nut","Beverage":"drink",
  "Main":"pan","Side":"greens","Rice/Grain":"rice","Pasta":"pasta","Noodles":"noodles","Curry":"curry","Soup":"pot","Salad":"salad",
  "Breakfast":"friedegg","Snack":"popcorn","Dessert":"cake","Sauce":"jarred"
};
function foodArt(name,cat){ const n=norm(name), hit=FOOD_WORDS.find(([,re])=>re.test(n)); return art(hit?hit[0]:CAT_ART[cat]||"plate"); }
/* Recipe cover color. */
const COVER={"Main":"blush","Side":"mist","Rice/Grain":"butter","Pasta":"blush","Noodles":"mist","Curry":"butter","Soup":"mist","Salad":"butter",
  "Breakfast":"mist","Snack":"mist","Dessert":"blush","Sauce":"blush"};
const cover=cat=>`--c:var(--${COVER[cat]||"mist"})`;
const STATUS={OUT:"Out",LOW:"Low",EXPIRED:"Expired"};
/* "Dec 30", with the year only when it isn't this one. */
function shortDate(iso){ return fmtDate(iso).replace(", "+new Date().getFullYear(),""); }
/* The best-by date: a colored label when it's close or past, plain text otherwise. */
function bestBy(item){ const fr=freshness(item.bestBy); if(!fr) return {text:"",chip:""};
  const dd=daysUntil(item.bestBy), d=esc(shortDate(item.bestBy));
  if(fr.c==="ok") return {text:`<span>best by ${d}</span>`,chip:""};
  return {text:"",chip:`<span class="chip ${fr.c}">${dd<0?"Expired "+d:dd===0?"Use today":dd===1?"Use by tomorrow":`Use by ${d}`}</span>`}; }
/* How full to draw an item's bar: what's left out of what it started with. */
function leftOver(now,start){ return Math.round(Math.min(1,num(now)/(num(start)||num(now)||1))*100)+"%"; }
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
/* tab, label, picture, page color (the same as in the styles, for the phone's status bar) */
const NAV=[["prepped","Prepped","pot","#ffd968"],["inventory","Inventory","jarred","#a5dde2"],["recipes","Recipes","book","#8496f8"],["restock","Restock","cart","#ff7d71"]];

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
    ${why?`<p>Details: ${esc(why)}</p>`:""}
    <div class="btnrow"><button class="btn primary" onclick="location.reload()">Try again</button></div>
  </div>` : `<div class="box">
    ${art("pot")}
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
function ctl(id,opts,cur){ return `<select class="filter chevsel" id="${id}">${opts.map(o=>`<option value="${esc(o[0])}" ${(o[0]+"")===(cur+"")?"selected":""}${o[2]?` data-short="${o[2]}"`:""}>${esc(o[1])}</option>`).join("")}</select>`; }
function bindFilter(id,key,tab){ const el=$("#"+id); if(el) el.onchange=e=>{ FILT[tab][key]=e.target.value; render(); }; }
function bindSort(id,tab){ const el=$("#"+id); if(el) el.onchange=e=>{ FILT[tab].sort=e.target.value; FILT[tab].dir=1; render(); }; }
function flipDir(tab){ FILT[tab].dir*=-1; render(); }
function dirBtn(tab){ const d=FILT[tab].dir<0; return `<button class="dirbtn" title="${d?'Descending':'Ascending'} (tap to flip)" aria-label="${d?'Descending':'Ascending'} order" onclick="flipDir('${tab}')">${d?'\u2193':'\u2191'}</button>`; }

function initChrome(){
  $("#nav").innerHTML=NAV.map(([t,l,pic])=>`<button data-tab="${t}">${art(pic)}<span>${l}</span></button>`).join("");
  $("#nav").querySelectorAll("button").forEach(b=>b.onclick=()=>{ TAB=b.dataset.tab; render(); window.scrollTo(0,0); });
  $("#menuBtn").innerHTML=ICONS.menu;
}
let shownDay="";   // the day the freshness dates on screen were worked out for
function render(){
  shownDay=today();
  document.documentElement.dataset.tab=TAB;
  $("meta[name=theme-color]").content=NAV.find(n=>n[0]===TAB)[3];
  $("#nav").querySelectorAll("button").forEach(b=>{ const on=b.dataset.tab===TAB; b.classList.toggle("active",on); on?b.setAttribute("aria-current","page"):b.removeAttribute("aria-current"); });
  $("#fab").style.display = TAB==="restock" ? "none":"flex";
  $("#fab").innerHTML=ICONS.plus+({prepped:"Add meal",inventory:"Add item",recipes:"Add recipe"}[TAB]||"");
  $("#fab").setAttribute("aria-label",{prepped:"Add prepped meal",inventory:"Add inventory item",recipes:"Add recipe"}[TAB]||"Add");
  ({prepped:renderPrepped, inventory:renderInventory, recipes:renderRecipes, restock:renderRestock}[TAB])($("#view"));
  enhanceSelects($("#view"));
}
const NO_MATCH=()=>empty("plate","Nothing matches","Try a different search or filter.");
function empty(iconName,title,sub){ return `<div class="empty">${art(iconName)}<div class="nm">${title}</div><div>${sub}</div></div>`; }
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
  let h=`<div class="viewhead"><h2>Prepped food</h2><span class="count">${items.filter(p=>num(p.servings)>0).length} in stock</span></div>`;
  h+=`<div class="tools"><div class="search">${ICONS.search}<input id="prepSearch" placeholder="Search meals&hellip;" aria-label="Search meals" value="${esc(search.prepped)}">${search.prepped?`<button class="clearx" title="Clear search" aria-label="Clear search" onclick="clearSearch('prepped')">${ICONS.x}</button>`:""}</div>`
    +ctl("prepCat",[["All","All categories","Category"],...REC_CATS.map(c=>[c,c])],F.cat)
    +ctl("prepLoc",[["All","All locations","Location"],...LOCATIONS.map(l=>[l,l])],F.loc)
    +ctl("prepSort",[["fresh","Sort: Freshness"],["amount","Sort: Amount"],["name","Sort: Name"],["category","Sort: Category"],["location","Sort: Location"]],F.sort)+dirBtn("prep")+`</div>`;

  if(!items.length) h+=narrowed("prepped",F)?NO_MATCH():empty("pot","No prepped meals yet","Tap Add meal when you cook a batch.");
  h+=items.length?`<div class="shelf">`:"";
  items.forEach(p=>{
    const st=levelStatus(p), bb=bestBy(p), n=num(p.servings), start=num(p.startServings);
    h+=`<div class="card meal">
      <div class="row1">${foodArt(p.name,p.category)}<div><div class="nm">${esc(p.name)}</div>
        <div class="sub">${p.location?`<span>${esc(p.location)}</span>`:""}${p.category?`<span>${esc(p.category)}</span>`:""}${p.dateMade?`<span>made ${esc(shortDate(p.dateMade))}</span>`:""}${bb.text}</div>
        <div class="chips">${bb.chip}</div>
        ${p.notes?`<div class="notes">${esc(p.notes)}</div>`:""}</div></div>
      <div class="portion ${st.c}" style="--left:${leftOver(n,start)}"><button onclick="bumpPrep('${p.id}',-1)" aria-label="One fewer serving">&minus;</button><div class="bar">${n>0&&start>n?`${fmtQty(n)} of ${fmtQty(start)} left`:n>0?servStr(n):"All gone"}</div><button onclick="bumpPrep('${p.id}',1)" aria-label="One more serving">+</button></div>
      <div class="cardactions"><button class="linkbtn" onclick="editPrep('${p.id}')">Edit</button><button class="linkbtn" onclick="del('prepped','${p.id}')">Delete</button></div>
    </div>`;
  });
  if(items.length) h+=`</div>`;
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
    +ctl("invCat",[["All","All categories","Category"],...INV_CATS.map(c=>[c,c])],F.cat)
    +ctl("invLoc",[["All","All locations","Location"],...LOCATIONS.map(l=>[l,l])],F.loc)
    +ctl("invSort",[["name","Sort: Name"],["cat","Sort: Category"],["loc","Sort: Location"],["exp","Sort: Expiry"],["qty","Sort: Amount"]],F.sort)+dirBtn("inv")+`</div>`;

  if(!items.length) h+=narrowed("inventory",F)?NO_MATCH():empty("jarred","No inventory yet","Tap Add item to start your list.");
  h+=items.length?`<div class="panel">`:"";
  items.forEach(i=>{
    const st=levelStatus(i), bb=bestBy(i);
    h+=`<div class="card item">${foodArt(i.name,i.category)}
      <div><div class="nm">${esc(i.name)}</div>
        <div class="sub">${i.category?`<span>${esc(i.category)}</span>`:""}${i.location?`<span>${esc(i.location)}</span>`:""}${packSub(i)}${i.dateIn?`<span>bought ${esc(shortDate(i.dateIn))}</span>`:""}${bb.text}</div>
        <div class="chips">${st.t==="OK"?"":`<span class="chip ${st.c}">${STATUS[st.t]}</span>`}${bb.chip}</div>
        ${i.notes?`<div class="notes">${esc(i.notes)}</div>`:""}</div>
      <div class="stock ${st.c}" style="--left:${leftOver(i.qty,i.startQty)}">${esc(qtyStr(i))}<i></i></div>
      <div class="cardactions"><button class="linkbtn" onclick="usedUp('${i.id}')">Used it all</button><button class="linkbtn" onclick="editInv('${i.id}')">Edit</button><button class="linkbtn" onclick="del('inventory','${i.id}')">Delete</button></div>
    </div>`;
  });
  if(items.length) h+=`</div>`;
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
    +ctl("recCat",[["All","All categories","Category"],...REC_CATS.map(c=>[c,c])],F.cat)
    +ctl("recMake",[["All","All recipes"],["ready","Can make now"],["almost","Almost"]],F.make)
    +ctl("recSort",[["make","Sort: Best match"],["az","Sort: Name"],["cat","Sort: Category"]],F.sort)+dirBtn("rec")+`</div>`;
  if(!list.length) h+=narrowed("recipes",F)?NO_MATCH():empty("book","No recipes yet","Tap Add recipe to save your first one.");
  let lastHdr=null, open=false;
  list.forEach(({r,s})=>{
    let hdr=null;
    if(F.sort==="make") hdr=RANK_LABEL[makeRank(s)];
    else if(F.sort==="cat") hdr=r.category||"Uncategorized";
    if(hdr!==null && hdr!==lastHdr){ h+=`${open?"</div>":""}<div class="group-h">${esc(hdr)}</div><div class="shelf">`; lastHdr=hdr; open=true; }
    else if(!open){ h+=`<div class="shelf">`; open=true; }
    const line=s.need===0
      ? `<div class="missing">No ingredients added yet</div>`
      : s.missing.length
        ? `<div class="missing">Missing <b>${s.missing.map(esc).join(", ")}</b></div>`
        : `<div class="missing all">You have everything</div>`;
    h+=`<div class="card recipe" role="button" tabindex="0" onclick="openRecipe('${r.id}')">
      <div class="cover" style="${cover(r.category)}">${foodArt(r.name,r.category)}</div>
      <div class="about"><div class="nm">${esc(r.name)}</div>
      <div class="sub">${r.category?`<span>${esc(r.category)}</span>`:""}${r.servings?`<span>${servStr(r.servings)}</span>`:""}<span>${(n=>n+(n===1?" ingredient":" ingredients"))(recipeIngredientCount(r))}</span>${missingAmounts(r)?`<span class="needsamt">needs amounts</span>`:""}</div>
      ${line}</div>
    </div>`;
  });
  if(open) h+=`</div>`;
  setView(v,h);
  bindSearch("recSearch","recipes");
  bindFilter("recCat","cat","rec"); bindFilter("recMake","make","rec"); bindSort("recSort","rec");
}
function nutPanelHTML(r){
  const nut=recipeNutrition(r); if(!nut) return "";
  return `<div class="group-h">Nutrition per serving (estimated)</div>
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
  let h=`<div class="rd-top" style="${cover(r.category)}">${foodArt(r.name,r.category)}<div><h3>${esc(r.name)}</h3>
    <div class="sub">${r.category?`<span>${esc(r.category)}</span>`:""}${base>0?`<span>${servStr(base)}</span>`:""}</div></div></div>
    <div class="chips">${s.makeable?`<span class="chip ok">You can make this</span>`:s.need?`<span class="chip low">Have ${s.have} of ${s.need}, missing ${s.missing.length}</span>`:`<span class="chip">No ingredients listed</span>`}</div>`;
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
        h+=`<div class="cookrow"><div style="flex:1"><div class="ck-sub2">${row.alts.length>1||alt.parts.length>1?esc(p.name)+", ":""}have ${fmtQty(p.have)} ${esc(p.unit||"")}</div></div>
          <div class="stepper"><button onclick="cookAdj(${i},${pi},-1)" aria-label="Use less">&minus;</button><input class="ck-in" id="ck_${i}_${pi}" type="number" step="any" value="${fmtUse(p.use)}" aria-label="Amount of ${esc(p.name)} used" oninput="cookSet(${i},${pi},this.value)"><button onclick="cookAdj(${i},${pi},1)" aria-label="Use more">+</button></div>
          <span class="ck-u">${esc(p.unit||"")}</span></div>`;
      });
      else h+=`<div class="ck-sub2">nothing tracked to deduct</div>`;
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
  let h=`<div class="viewhead"><h2>Restock list</h2><span class="count">${low.length} to restock</span></div>`;
  h+=`<div class="tools"><div class="search">${ICONS.search}<input id="rstSearch" placeholder="Search restock&hellip;" aria-label="Search restock" value="${esc(search.restock)}">${search.restock?`<button class="clearx" title="Clear search" aria-label="Clear search" onclick="clearSearch('restock')">${ICONS.x}</button>`:""}</div>`
    +ctl("rstLoc",[["All","All locations","Location"],...LOCATIONS.map(l=>[l,l])],F.loc)
    +ctl("rstStatus",[["All","Any status"],["OUT","Out"],["EXPIRED","Expired"],["LOW","Low"],["SOON","Use soon"]],F.status)
    +ctl("rstSort",[["status","Sort: Status"],["name","Sort: Name"],["location","Sort: Location"],["amount","Sort: Amount left"]],F.sort)
    +dirBtn("restock")+`</div>`;
  const restock=low.length||showUnt;
  if(soon.length&&restock) h+=`<div class="cols">`;
  if(soon.length){
    h+=`<div><div class="group-h">Use soon</div><div class="panel">`;
    soon.forEach(x=>{ const it=x.item, isPrep=x.kind==="prep";
      const when = x.dd<0 ? `Expired ${esc(shortDate(it.bestBy))}` : x.dd===0 ? "Today" : x.dd===1 ? "Tomorrow" : `${x.dd} days`;
      h+=`<div class="card" onclick="${isPrep?'editPrep':'editInv'}('${it.id}')" role="button" tabindex="0" title="Tap to edit">${foodArt(it.name,it.category)}<div><div class="nm">${esc(it.name)}</div>
        <div class="sub"><span>${isPrep?"Prepped":"Inventory"}</span><span>${isPrep?servStr(it.servings):`have ${esc(qtyStr(it))}`}</span>${it.location?`<span>${esc(it.location)}</span>`:""}</div></div><span class="chip ${x.dd<0?'out':'low'}">${when}</span></div>`; });
    h+=`</div></div>`;
  }
  if(!low.length && !showUnt && !soon.length) h+= F.status==="SOON" && !norm(search.restock) && F.loc==="All" ? empty("cart","Nothing expiring soon","Nothing in Inventory or Prepped expires in the next "+SOON_DAYS+" days.") : narrowed("restock",F) ? NO_MATCH() : empty("cart","All stocked up","Nothing is low or out, and nothing is expiring soon.");
  if(restock) h+=`<div>`;
  if(low.length) h+=(soon.length?`<div class="group-h">Restock</div>`:"")+`<div class="panel">`+low.map(i=>{ const st=restockStatus(i);
    return `<div class="card">${foodArt(i.name,i.category)}<div><div class="nm">${esc(i.name)}</div>
      <div class="sub"><span>have ${esc(qtyStr(i))}</span>${isExpired(i)?`<span class="ingexp">expired ${esc(shortDate(i.bestBy))}</span>`:""}${i.category?`<span>${esc(i.category)}</span>`:""}${i.location?`<span>${esc(i.location)}</span>`:""}</div></div><span class="chip ${st.c}">${STATUS[st.t]}</span></div>`; }).join("")+`</div>`;
  if(showUnt) h+=`<div class="group-h">Needed by recipes</div><div class="panel">`+unt.map(n=>`<div class="card">${foodArt(n)}<div class="nm">${esc(n)}</div><span class="chip out">Missing</span></div>`).join("")+`</div>`;
  if(restock) h+=`</div>`;
  if(soon.length&&restock) h+=`</div>`;
  h+=`<div class="btnrow"><button class="btn copy" onclick="copyRestock()">Copy list</button></div>`;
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
    const setLabel=function(){ const o=sel.options[sel.selectedIndex]; lab.textContent=o?o.dataset.short||o.text:""; };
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
<meta name="theme-color" content="#ffd968">
<title>MinKitchen</title>
<style>
  @font-face{font-family:'Vollkorn';font-weight:400 900;font-display:swap;src:url(vollkorn.woff2) format('woff2')}
  @font-face{font-family:'Hanken Grotesk';font-weight:100 900;font-display:swap;src:url(hanken-grotesk.woff2) format('woff2')}
  body{margin:0;min-height:100vh;display:grid;place-items:center;padding:20px;box-sizing:border-box;color:#1c1a1f;background:#ffd968;
    font:500 17px/1.45 'Hanken Grotesk','Segoe UI',Roboto,Helvetica,Arial,sans-serif}
  form{max-width:340px;width:100%;text-align:center}
  svg{width:110px;height:110px}
  h1{font:900 42px/1.1 'Vollkorn',Georgia,serif;letter-spacing:-.6px;color:#12327f;margin:0 0 8px}
  p{margin:0 0 18px}
  input{width:100%;box-sizing:border-box;font:700 30px/1 'Hanken Grotesk',sans-serif;letter-spacing:8px;text-align:center;padding:13px;background:#fff;border:1.5px solid #1c1a1f;border-radius:10px;color:#1c1a1f}
  input:focus{outline:3px solid #1c1a1f;outline-offset:2px}
  button{margin-top:14px;width:100%;padding:12px;font:700 19px/1.2 'Vollkorn',Georgia,serif;background:#b7c7ff;color:#1c1a1f;border:1.5px solid #1c1a1f;border-radius:10px;box-shadow:0 3px 0 #1c1a1f;cursor:pointer}
  button:active{transform:translateY(3px);box-shadow:none}
  #msg{min-height:24px;margin:14px 0 0;color:#8f0f1d;font-weight:600}
</style>
</head>
<body>
<form id="f">
  <svg aria-hidden="true"><use href="food.svg#pot"/></svg>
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
    "display": "standalone", "background_color": "#ffd968", "theme_color": "#ffd968",
    "icons": [
        {"src": "icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": "icon-maskable.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ],
})

# Shows a friendly page instead of Chrome's error page when the PC isn't running MinKitchen.
SERVICE_WORKER = r'''
const OFFLINE = `<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0"><meta name="theme-color" content="#ffd968"><title>MinKitchen</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;box-sizing:border-box;text-align:center;background:#ffd968;color:#1c1a1f;font:500 17px/1.45 "Segoe UI",Roboto,Helvetica,Arial,sans-serif}
h1{font:900 34px/1.1 Georgia,"Noto Serif",serif;color:#12327f;margin:0 0 8px}p{margin:0 0 20px}
button{font:700 18px/1.2 Georgia,"Noto Serif",serif;padding:12px 28px;background:#b7c7ff;color:#1c1a1f;border:1.5px solid #1c1a1f;border-radius:10px;box-shadow:0 3px 0 #1c1a1f}</style>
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
# Vollkorn by The Vollkorn Project Authors, Hanken Grotesk by The Hanken Grotesk Project Authors.
FONT_VOLLKORN = """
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
"""

FONT_HANKEN = """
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
S66seeaVA3pMhUJIREJORbskk8Vn+IMzFw4jGwdvyqq8iBYrRSIoIiohJ7qmH+o0aVakoqalU5e6tmvOomUrFjML2zDeDLPNMdcf
ufboybMXH65unj5903k33XLf530cO6HDRIgU07DI2A8zrPKsxIIKFytVZllFrdP6VkMldbvK087kpjSVSZh6P2rjNmkX7Ua72e62
e+1++6Qt7X/ugWnEXdKtus1ut7saz07zU2l8ceD3cb/Z7/T7/dP+8ODkoHRwPlnRHM3TAt2gm3SL7tF9emT1TREKdDjghGuaTrNp
e9qZfvN8HT122ulnnHk2T+tsQQkNCwQMBgkFHTagBQN4HD6DgYmFb1Q0LGw4cOIGtqiipKGloEadBk1alHHNxcPLwsmdJy9Ouct9
3pKZqFxJeYuKSUhKSdMfbX0UlVVU1TQ0tbRp16FTly2tbQ2NTM3MLa2sWbdh047stBd+PX38cXJxdfPw5stTz/ycf/PmfV25ekf8
xMQGBAYFh4RHRo8ZKzpp80lKTs3Klke1rKyuLSgsKS2r6N+e3obGpuaW1m69xs4ODA4Nj4xO7M//+j//t9PY1NzS1t67ZAIYLgQk
FDQMLAQQCBgEFAwStmATl5jYuFhIyBi4hW+mgpwuFTUNLYWQiITf2Tm5efjFl1JKyshKhERkaaFXQ0tbR1ejas+m5pb2mFn4u5uX
t49/vMd7an7Xe/3UbK9NmvXTf8bjgKGT1n9q0t/sodXq3+pvrTh1Zeh0vbbekG69uLW2TS78T+1jE5Wyok/kzoBBEPC23F0QAgT6
Vstvcmn707P6jayefZRYcgksRdoUWAAQcOw2bmp3ev3haLlab3b7w/F8fyIohhMUzQmiJCuablUd1/ODMIqTNMuLsqoBbH56o+uH
ETBlYlHzKHWal3Vr+/GIxKL246qGFxDs424A0HcDgAACpFJgG1vTMoB57zsY9cBEAOC1XviW3esuFXpwOmlyEN5nIQIrgEnYuxFY
bd/ayc97bWhI2BCaq3WTfvIQPQaybBrh/Hiww4a7NerWzi2fwq2pQ2gXvRRe8m2gOsq09utsnhvV0bU917vLfVsdQTArzuaOYua8
0XI8LyNz3rdXFwRdJvhEHsk9uSU3/nDBoWwkDGQlJIh7h9YH+X3LJ/Sz5WzDEQK/PvTNCN5oFGhNvpwLWzZjWPc6WktCTUK+gaFB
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
q0H3TYBEE5qHXLL421aV/2LncgsliYhmx2X+cM08S1MAnUfAvvM4RGshjmMmf3UuWBJKsxN8LGVN9sFjCx3YvXvYTm7Afm9dIkYy
3Z74OUTe3EE3ne0aSJOpUQ63MCUHn+B+ZxP8Ax11ajyUvY7/FZi+KFAYKu2lbgeT4Cy5LjfptVf0FR6pdspfLHA7SlMSPXLqCjIj
YNhg8NLYftt0G5X0BLb4ACXycYmkqOGwTYUzjVEj5z9h3lrTVpm4csst1lUtIQmUykVdx2dJDFR0JDAxtqNroPLM021wQ5LkEpvk
HX+d26BkDhGYXlHsEM9jxXLgA1iPur6KmxedAYMTht6L075sryipRJ1dFxTJcOSYNxQ8ik5NYGqeFdNwEasaniJsi3Y8C5wAEEcC
kDFYI9QBWZagq1hXX57XcpW9TjKyK1VUL3OtSxHFgHuX3F/INxLr/dp+OD7Oj6vlutsGZXgG2K3rkzt7jV20x2k4uvDJ64BhC8bR
Se2HhrsBy9kAjr3x48mq7bFzRIvRsdl0uFc/ZdDANZDRksYCrfkbuGqF9igYDbBZgw99m7xK0/m2/uSFmZ00NQnKuo03WPLBEQuy
lQNYcmTcFS7Chq4PVsi23qQCkVpam2GtlPesLJbbYIZglAMQNsbPApmVNbj8AxqdplBSgHPISggsZDzqo9IzxJJaGpr6Lhu4XUqf
lcx9cmj8L/641n9eQCb/mOXjgFTSdO11QNPqxkYQAfnGrfz87eKlzRT6kk5ww4j/mJtqcvoyhLqhNkTr12kl1U15Y+f5zxOH8do5
ayvrpXymlxMQK5dzkEOC7Nk8oT9M522PW9CvVnrrwXVzef463qVPuodg1LPycO5qK7CX8ySZ0iY81R29VbZ1nySz/UFKbtc3hing
g9zIPhIBOTmgyDrfIXcZTAd7pUWnScdSTuis2sKBDm5ks1hPXpm5S9Dsnk5KCWaiNb8dLvIt3RyTxhjawz5sgaz4rKLY1xe4yWgs
a/fpWV/SQjdf9zei0un+uj98PAPUOfvm4kJUwjR4mnRZS9nNFY4D7Qsvy3eLRN7O89RUu+Z2k/roRjeR95OjBrdJQ77npFOn5wli
+ck6QZ/wzafa9VEqIIsIQtnfn/0PU0rjmJw3G7IohUkAVVOY1AXb8LuzkBYpFg28d7kW/Ed9kMgf9cukvgP+mz8KteolrqiXU5LK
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
O5QbBq1SAPZPDka6K3aWhF+JghXuuGf7IKRBj1GenHHJR+GFZ/NcnYuTtuyWEAERqdjgTNRLvikyvoq8Vz8zRiJlR6W30DkCDIXO
lO6aqqqAcruFw5OikfO77YdQFzNDr+FkBp3PZhfFjyUZNmcnlrCxzoD8UWmT6IaXFaCyPQ5hG4lg53JYTRgL8rR5AYDB0yLD/jxQ
YpQ9EV8GOuUTwsR8J5yLcHnffBT1GZ4gOVp24VCP89J7NG6iwczM113XFAnN7QwBKm7PTCYW0cbRNSMotEfV0UBZl32up+JWp0HW
Ck4eNB0qLNWtVXMulc4CqGW7UejSBgf4vNcspvRmMsfAhK/NJZoSrLOFawqn/4o2qTFMhKjIIu37u+1ROaAzeoeoRLjvM3YWI3t7
9B1gnCsvZOjs5b8AVfGrvb/NFvsJ0X4z01tsreBBqdPiFa3QR1Ax51cYF2nTuZXsc8gl6JLrsVNEAZbzCj3QZK89/xa0xOoVVoaS
3SiM1NOhQoGTZfqB/vJOF7sNHODslE6mX+v5c1c5YMvZ793boc/9L6vgcs4H6uPqL2XNlgR7sB/LRbIf5cOf552laWnHaIUTG38J
/8dZsC9kzHRL9xPj/ufhgy+2Nvf7cyCo8u8eX3zzNH7nzjbEidqMLnxpnn396tvLrXtAICDkcFfR6L7v2jPNfX/ad99xGr45fw3k
ZOPMsxntl1mwAZuKBs+zX4Ubp1EUSFs2wv4bZaRoHHny64lffH44BI0RRmJJh02KRJEC3GqIQJKU1YG9Ids9T09efDkaAdw8/v8H
lgrOpTO1mpoy23lL+17rVZUoBSF53L0UG2z4n09OJgAWwAJ71m4UxYOHl9opdziTe/ia6oTGhIx6rksuRQZDcaSMq3doqoVbsET9
c3uXA0XL318lutSAkLOjOJmOB3sJqxJbXsgoxWZKY2Eczb5KQKkgN/WnOeHFq/AncyPo0RsKGSa0zzZafRwdqVVprNVkwW5O/WeK
E0QxkC5ZiAYCmPgtXPkZT0fQ2SvJRcN1ejV7dRcu6g1piVsLh+ECdGQhVKAvDQs7LfC2hAVaaZlLQyP8YlInLQdJoNJECfxgItyB
o8vPsCoisM3OVZlnqMzH6b66vxFmE4ZTTJuvhW2NLtfxZhDUDhDkyVUF/tiFK5kqt2+Ct/IaYhkfOU7SCc0HA9H09+dJ97975v2+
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
"""

# The food pictures: one compressed SVG file with a <symbol> for each. Drawings by OpenMoji
# (openmoji.org), CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/),
# compacted, with one stray line removed from "pot".
FOOD_ART = """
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
"""

INSTALL_FILES = {
    "/manifest.webmanifest": (MANIFEST, "application/manifest+json"),
    "/sw.js": (SERVICE_WORKER, "text/javascript; charset=utf-8"),
    "/icon-192.png": (base64.b64decode(ICON_192), "image/png"),
    "/icon-512.png": (base64.b64decode(ICON_512), "image/png"),
    "/icon-maskable.png": (base64.b64decode(ICON_MASKABLE), "image/png"),
    "/vollkorn.woff2": (base64.b64decode(FONT_VOLLKORN), "font/woff2"),
    "/hanken-grotesk.woff2": (base64.b64decode(FONT_HANKEN), "font/woff2"),
    "/food.svg": (zlib.decompress(base64.b64decode(FOOD_ART)), "image/svg+xml"),
}


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        show_message("MinKitchen couldn't start.\n\n%s" % e)

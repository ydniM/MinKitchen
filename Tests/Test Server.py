"""Stands in for GitHub Pages and GitHub's API, for the tests, with made-up food.

Chrome is told that ydnim.github.io and api.github.com are this server, so the tests run the
real page at its real address, and the real kitchen is never touched. "Run Tests.py" uses it.
"""
import base64
import datetime
import hashlib
import json
import os
import ssl
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

SITE = os.environ.get("MINKITCHEN_SITE") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GOOD_KEY, OTHER_KEY, READ_KEY = "github_pat_good", "github_pat_other", "github_pat_read"
REPO, FILE = "/repos/ydniM/MinKitchen-Data", "/repos/ydniM/MinKitchen-Data/contents/kitchen_data.json"
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json",
         ".png": "image/png", ".svg": "image/svg+xml", ".woff2": "font/woff2"}


def day(offset):
    return (datetime.date.today() + datetime.timedelta(days=offset)).isoformat()


def inv(id, name, qty, unit, category="Other", location="Pantry", **more):
    return dict({"id": id, "name": name, "category": category, "qty": qty, "unit": unit, "location": location,
                 "dateIn": day(-10), "bestBy": "", "notes": "", "startQty": qty}, **more)


def part(name, amount="", prep="", note=""):
    return {"name": name, "amount": amount, "prep": prep, "note": note}


def need(*alts, optional=False):
    """One recipe line. Each alt is a list of parts that go together."""
    return {"optional": optional, "noNut": False, "alts": [{"parts": a} for a in alts]}


def kitchen():
    return {
        "lastBackup": day(-3),
        "prepped": [
            {"id": "p1", "name": "Chicken curry", "category": "Curry", "servings": 1, "startServings": 6,
             "location": "Freezer", "dateMade": day(-3), "bestBy": day(4), "notes": "Mild batch"},
            {"id": "p2", "name": "Lentil soup with spinach and roasted garlic", "category": "Soup", "servings": 4,
             "startServings": 4, "location": "Fridge", "dateMade": day(-5), "bestBy": day(-1), "notes": ""},
        ],
        "inventory": [
            inv("i1", "Basmati rice", 5, "lb", "Grain/Starch"),
            inv("i2", "Cumin", 1, "lb", "Herbs & Spices"),
            inv("i3", "Eggs", 12, "count", "Protein", "Fridge", bestBy=day(5)),
            inv("i4", "Milk", 0, "cup", "Dairy", "Fridge", bestBy=day(-2), startQty=8),
            inv("i5", "Milk", 8, "cup", "Dairy", "Fridge", bestBy=day(6)),
            inv("i6", "Soy sauce", 10, "fl oz", "Sauce/Condiment", "Fridge"),
            inv("i7", "Chickpeas", 3, "can", "Canned & Jarred", conv={"an": 1, "au": "can", "bn": 15, "bu": "oz"}),
            inv("i8", "Olive oil", 2, "bottle", "Oils & Fats"),
            inv("i9", "Onion", 1, "", "Vegetable", startQty=6),
        ],
        "recipes": [
            {"id": "r1", "name": "Cumin rice", "category": "Rice/Grain", "servings": 2, "notes": "Good with yogurt.",
             "instructions": "Rinse the rice.\nSimmer for 1 1/2 hours.\nRest for 5 to 10 minutes.\nStir for 30-45 seconds.",
             "source": "https://example.com/cumin-rice",
             "sections": [{"title": "", "items": [need([part("Basmati rice", "1 cup", "rinsed")]),
                                                  need([part("Cumin", "1 tsp")]),
                                                  need([part("Boiling water", "2 cup")])]}]},
            {"id": "r2", "name": "Glazed noodles", "category": "Noodles", "servings": 4, "notes": "", "instructions": "",
             "sections": [{"title": "Sauce", "items": [need([part("Soy sauce", "2 tbsp"), part("Mirin", "1 tbsp")])]},
                          {"title": "Bowl", "items": [need([part("Noodles", "8 oz")]),
                                                      need([part("Chili oil", "1 tsp")], optional=True)]}]},
            {"id": "r3", "name": "Chickpea stew", "category": "Soup", "servings": 4, "notes": "", "instructions": "",
             "sections": [{"title": "", "items": [need([part("Chickpeas", "30 oz")]), need([part("Onion", "1 count")])]}]},
            {"id": "r4", "name": "Pancakes", "category": "Breakfast", "servings": 1, "notes": "", "instructions": "",
             "sections": [{"title": "", "items": [need([part("Milk", "1/3 cup")]), need([part("Eggs", "2")])]}]},
        ],
    }


def sha_of(raw):
    return hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()


class GitHub:
    """The private repo, and ways for a test to break it."""

    def __init__(self):
        self.lock = threading.RLock()
        self.reset(json.dumps(kitchen()))

    def reset(self, text):
        with self.lock:
            self.raw = text.encode() if text is not None else None
            self.history = [self.raw] if self.raw else []
            self.offline = False        # drops every connection, for the page's files too
            self.down = False           # answers for the page's files with an error
            self.fail = []              # answers for the next saves: a status, "lost" (saves, but the answer never arrives) or "hang"
            self.stale = 0              # how many of the next reads still get the version before the last save
            self.slow = 0               # seconds before a save is done
            self.version = "1"          # of the page
            self.reads = []             # what each read was answered with

    def save(self, raw):
        with self.lock:
            self.raw = raw
            self.history.append(raw)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def answer(self, status, body=b"", ctype="application/json", **headers):
        if isinstance(body, dict):
            body = json.dumps(body).encode()
        self.send_response(status)
        if status != 304:
            self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        if self.api:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Expose-Headers", "ETag, Retry-After")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def handle_any(self):
        hub = self.server.hub
        self.api = (self.headers.get("Host") or "").startswith("api.")
        sent = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if hub.offline:
            self.close_connection = True
            self.connection.close()
            return
        path = unquote(urlsplit(self.path).path)
        if self.api:
            self.do_api(hub, path, sent)
        else:
            self.do_page(hub, path)

    do_GET = do_PUT = do_HEAD = do_OPTIONS = handle_any

    def do_page(self, hub, path):
        if not path.startswith("/MinKitchen/"):
            return self.answer(404, b"", "text/plain")
        if hub.down:
            return self.answer(503, b"GitHub is down", "text/plain")
        name = path[len("/MinKitchen/"):] or "index.html"
        full = os.path.join(SITE, name)
        if ".." in name or not os.path.isfile(full):
            return self.answer(404, b"", "text/plain")
        with open(full, "rb") as f:
            self.answer(200, f.read(), TYPES.get(os.path.splitext(full)[1], "application/octet-stream"), ETag='"%s"' % hub.version, Cache_Control="max-age=600")

    def do_api(self, hub, path, sent):
        if self.command == "OPTIONS":
            return self.answer(204, Access_Control_Allow_Methods="GET, PUT", Access_Control_Allow_Headers="Authorization, Content-Type, If-None-Match, X-GitHub-Api-Version")
        key = (self.headers.get("Authorization") or "").removeprefix("Bearer ")
        if key not in (GOOD_KEY, OTHER_KEY, READ_KEY):
            return self.answer(401, {"message": "Bad credentials"})
        if key == OTHER_KEY:
            return self.answer(404, {"message": "Not Found"})
        if self.command == "PUT" and path == FILE:
            return self.put(hub, key, json.loads(sent))
        with hub.lock:
            raw = hub.raw
            if hub.stale and len(hub.history) > 1:
                hub.stale -= 1
                raw = hub.history[-2]
        if path == REPO:
            return self.answer(200, {"private": True})
        if raw is None:
            return self.answer(404, {"message": "Not Found"})
        if path == REPO + "/git/blobs/" + sha_of(raw):
            return self.answer(200, raw, "application/vnd.github.raw+json")
        if path != FILE:
            return self.answer(404, {"message": "Not Found"})
        tag = 'W/"%s"' % sha_of(raw)
        if self.headers.get("If-None-Match") == tag:
            hub.reads.append(304)
            return self.answer(304, ETag=tag)
        hub.reads.append(200)
        big = len(raw) > 1024 * 1024
        self.answer(200, {"sha": sha_of(raw), "size": len(raw), "encoding": "none" if big else "base64",
                          "content": "" if big else base64.encodebytes(raw).decode()}, ETag=tag)

    def put(self, hub, key, d):
        if key == READ_KEY:
            return self.answer(403, {"message": "Resource not accessible by personal access token"})
        time.sleep(hub.slow)
        with hub.lock:
            fail = hub.fail.pop(0) if hub.fail else None
            if fail == "hang":
                self.close_connection = True
            elif isinstance(fail, int):
                return self.answer(fail, {"message": "You have exceeded a secondary rate limit" if fail == 403 else "No"})
            else:
                now = sha_of(hub.raw) if hub.raw is not None else None
                if d.get("sha") != now:
                    return self.answer(422 if "sha" not in d else 409, {"message": "kitchen_data.json does not match"})
                hub.save(base64.b64decode(d["content"]))
        if fail == "hang":
            time.sleep(3)
            return
        if fail == "lost":
            self.close_connection = True
            self.connection.close()
            return
        self.answer(200, {"content": {"sha": sha_of(hub.raw)}})


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass        # a window that closed in the middle


def start(folder):
    """Starts it with a throwaway certificate. Returns the server."""
    cert, key = os.path.join(folder, "cert.pem"), os.path.join(folder, "key.pem")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=test", "-keyout", key, "-out", cert,
                    "-addext", "subjectAltName=DNS:ydnim.github.io,DNS:api.github.com"], check=True, capture_output=True)
    server = Server(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    server.hub = GitHub()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server

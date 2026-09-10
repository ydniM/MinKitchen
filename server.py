#!/usr/bin/env python3
"""
Mindy's Kitchen - tiny local sync server.
Run this on your PC. It serves the app and saves everything to kitchen_data.json
(a real file on your hard drive, right next to this script). Your phone opens the
same app over your home WiFi, so phone and PC always show the same data.

HOW TO RUN (Windows)
  1. Keep this file and index.html together in one folder.
  2. Double-click "Mindy's Kitchen"   (or run:  python server.py)
  3. It opens the app on this PC automatically. On your phone (same WiFi),
     open the http://<your-ip> address it prints.
  (Requires Python 3 from python.org - tick "Add Python to PATH" when installing.)
"""
import http.server, socketserver, json, os, socket, tempfile, threading, webbrowser
import re, urllib.request, urllib.parse

PORT = 8765
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "kitchen_data.json")
HTML = os.path.join(HERE, "index.html")

SEED = {"prepped": [], "inventory": [], "recipes": []}

# ---------------------------------------------------------------------------
# Online ingredient lookup (density + nutrition) from USDA FoodData Central.
# Works out of the box with the shared DEMO_KEY (rate-limited). For unlimited
# use, get a free key in seconds at https://fdc.nal.usda.gov/api-key-signup.html
# and paste it below. Results are cached to kitchen_lookup_cache.json so each
# ingredient is only fetched once, then works offline forever after.
# ---------------------------------------------------------------------------
USDA_KEY = "DEMO_KEY"
LOOKUP_CACHE = os.path.join(HERE, "kitchen_lookup_cache.json")
_lookup_lock = threading.Lock()

VOL_ML = {"cup":236.588,"cups":236.588,"tablespoon":14.7868,"tablespoons":14.7868,"tbsp":14.7868,
          "teaspoon":4.92892,"teaspoons":4.92892,"tsp":4.92892,"fl oz":29.5735,"fluid ounce":29.5735,
          "milliliter":1,"millilitre":1,"ml":1,"liter":1000,"litre":1000,
          "pint":473.176,"quart":946.353,"gallon":3785.41}
# USDA nutrient numbers -> our keys (values are per 100 g)
NUTR_NUM = {"208":"kcal","203":"p","204":"f","205":"c","291":"fiber","269":"sugar","606":"satfat","307":"sodium"}

def _load_lookup_cache():
    try:
        with open(LOOKUP_CACHE, encoding="utf-8") as f: return json.load(f)
    except Exception: return {}

def _save_lookup_cache(c):
    try:
        fd, tmp = tempfile.mkstemp(dir=HERE, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f: json.dump(c, f, ensure_ascii=False)
        os.replace(tmp, LOOKUP_CACHE)
    except Exception: pass

def _http_json(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": "MindysKitchen"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))

def _measure_ml(text):
    t = (text or "").lower()
    m = re.match(r"\s*([0-9]*\.?[0-9]+)?\s*(.*)", t)
    amt = float(m.group(1)) if (m and m.group(1)) else 1.0
    rest = (m.group(2) if m else t)
    for u, ml in sorted(VOL_ML.items(), key=lambda kv: -len(kv[0])):
        if u in rest: return amt * ml
    return None

def _density_from_measures(food):
    cands = []
    for fm in (food.get("foodMeasures") or []):
        txt = fm.get("disseminationText", "")
        ml = _measure_ml(txt); gw = fm.get("gramWeight")
        if ml and gw and ml > 0: cands.append((0 if "cup" in txt.lower() else 1, gw / ml))
    if not cands: return None
    cands.sort(key=lambda x: x[0])          # prefer a cup-based measure
    return round(cands[0][1], 4)            # grams per millilitre

def _density_from_portions(det):
    cands = []
    for p in (det.get("foodPortions") or []):
        mu = str(((p.get("measureUnit") or {}).get("name")) or "").lower()
        amt = p.get("amount") or 1; gw = p.get("gramWeight")
        ml = VOL_ML.get(mu)
        if ml and gw and amt: cands.append((0 if "cup" in mu else 1, gw / (ml * amt)))
    if not cands: return None
    cands.sort(key=lambda x: x[0]); return round(cands[0][1], 4)

COUNT_WORDS = ("each","whole","medium","large","small","clove","piece","fruit","unit",
               "link","slice","egg","stalk","head","ear","sprig","leaf","fillet","wedge","bulb")
def _percount_from_portions(det):
    """grams of ONE countable item (egg, clove, stalk...) from USDA portions, best effort."""
    best = None
    for p in (det.get("foodPortions") or []):
        amt = p.get("amount") or 1; gw = p.get("gramWeight")
        if not gw or not amt: continue
        mu = str(((p.get("measureUnit") or {}).get("name")) or "").lower()
        if mu in VOL_ML: continue                                  # skip volume portions
        if mu in ("g","gram","grams","kg","oz","ounce","lb","pound"): continue   # skip weight
        text = (mu + " " + str(p.get("portionDescription") or "") + " " + str(p.get("modifier") or "")).lower()
        countlike = mu in ("undetermined", "", "piece", "each") or any(w in text for w in COUNT_WORDS)
        if not countlike: continue
        val = gw / amt
        if best is None or val < best:      # prefer the smallest single-item weight (usually "1 medium/each")
            best = val
    return round(best, 2) if best is not None else None

SYNONYMS = {"kasuri methi":"fenugreek leaves","methi":"fenugreek","hing":"asafoetida",
            "kashmiri chili":"chili powder","kashmiri chilli":"chili powder"}
STRIP_WORDS = {"kashmiri","ground","fresh","dried","raw","whole","organic","fine","coarse",
               "toasted","roasted","chopped","minced","sliced","diced","grated","powdered","light","dark"}
def _simplify(name):
    n = name.lower().strip()
    for k, v in SYNONYMS.items():
        if k in n: return v
    parts = [w for w in re.split(r"\s+", n) if w and w not in STRIP_WORDS]
    out = " ".join(parts)
    return out if out and out != n else None

def _search_food(query):
    q = urllib.parse.urlencode({"api_key": USDA_KEY, "query": query, "pageSize": 1,
                                "dataType": "Foundation,SR Legacy,Survey (FNDDS)"})
    data = _http_json("https://api.nal.usda.gov/fdc/v1/foods/search?" + q)
    return (data.get("foods") or [])

def usda_lookup(name):
    key = (name or "").strip().lower()
    if not key: return {"error": "empty"}
    with _lookup_lock:
        cache = _load_lookup_cache()
        if key in cache: return cache[key]
    try:
        foods = _search_food(name)
        if not foods:
            alt = _simplify(name)
            if alt: foods = _search_food(alt)
        if not foods:
            res = {"error": "notfound"}
        else:
            f = foods[0]; per = {}
            for n in (f.get("foodNutrients") or []):
                num = str(n.get("nutrientNumber") or "")
                if num in NUTR_NUM and n.get("value") is not None: per[NUTR_NUM[num]] = n["value"]
            density = _density_from_measures(f); percount = None
            if f.get("fdcId"):    # volume + per-item measures live in the detail record
                try:
                    det = _http_json("https://api.nal.usda.gov/fdc/v1/food/%s?api_key=%s" % (f.get("fdcId"), USDA_KEY))
                    if density is None: density = _density_from_portions(det)
                    percount = _percount_from_portions(det)
                except Exception: pass
            res = {"matched": f.get("description", ""), "per100g": per, "density": density, "percount": percount, "source": "usda"}
    except Exception as e:
        return {"error": "fetch"}           # not cached -> will retry later
    with _lookup_lock:
        cache = _load_lookup_cache(); cache[key] = res; _save_lookup_cache(cache)
    return res

def load_data():
    with open(DATA, encoding="utf-8") as f:
        return json.load(f)

def save_data(obj):
    fd, tmp = tempfile.mkstemp(dir=HERE, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
        os.replace(tmp, DATA)   # atomic: never leaves a half-written file
    finally:
        if os.path.exists(tmp):
            try: os.remove(tmp)
            except OSError: pass

def ensure_data():
    if not os.path.exists(DATA):
        save_data(SEED)
        print("Created kitchen_data.json with your starter data.")

class Handler(http.server.BaseHTTPRequestHandler):
    def _send(self, code, body, ctype):
        if isinstance(body, str): body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            try:
                with open(HTML, "rb") as f: html = f.read()
            except FileNotFoundError:
                self._send(500, "index.html was not found next to server.py.", "text/plain")
                return
            self._send(200, html, "text/html; charset=utf-8")
        elif self.path.rstrip("/") == "/data":
            self._send(200, json.dumps(load_data(), ensure_ascii=False), "application/json")
        elif self.path.startswith("/lookup?"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            name = (qs.get("q") or [""])[0]
            self._send(200, json.dumps(usda_lookup(name)), "application/json")
        elif self.path.rstrip("/") == "/lookups":
            self._send(200, json.dumps(_load_lookup_cache()), "application/json")
        elif self.path in ("/style.css", "/app.js"):
            fn = self.path.lstrip("/")
            try:
                with open(os.path.join(HERE, fn), "rb") as fh: body = fh.read()
            except FileNotFoundError:
                self._send(404, "Not found", "text/plain"); return
            ct = "text/css; charset=utf-8" if fn.endswith(".css") else "application/javascript; charset=utf-8"
            self._send(200, body, ct)
        else:
            self._send(404, "Not found", "text/plain")

    def do_POST(self):
        if self.path.rstrip("/") == "/data":
            try:
                n = int(self.headers.get("Content-Length", 0))
                obj = json.loads(self.rfile.read(n))
                assert all(k in obj for k in ("prepped", "inventory", "recipes"))
                save_data(obj)
                self._send(200, '{"ok":true}', "application/json")
            except Exception:
                self._send(400, '{"ok":false}', "application/json")
        else:
            self._send(404, "Not found", "text/plain")

    def log_message(self, *a):
        pass  # quiet

def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80)); ip = s.getsockname()[0]
    except OSError:
        ip = "127.0.0.1"
    finally:
        s.close()
    return ip

class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

if __name__ == "__main__":
    ensure_data()
    ip = lan_ip()
    print("\n" + "=" * 52)
    print("  Mindy's Kitchen is running.  (Leave this window open.)")
    print("=" * 52)
    print("  On this PC:      http://localhost:%d" % PORT)
    print("  On your phone:   http://%s:%d" % (ip, PORT))
    print("  (phone must be on the same WiFi)")
    print("  Your data file:  %s" % DATA)
    print("  Press Ctrl+C to stop.")
    print("=" * 52 + "\n")
    # open the app in this PC's default browser shortly after the server is up
    threading.Timer(1.0, lambda: webbrowser.open("http://localhost:%d" % PORT)).start()
    try:
        Server(("0.0.0.0", PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        print("\nStopped. Your data is saved.")

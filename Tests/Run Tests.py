"""End-to-end tests for MinKitchen. Needs Python with playwright, plus Chrome.

  python "Tests/Run Tests.py"            run everything
  python "Tests/Run Tests.py" timer      run only tests whose name contains "timer"

Every test gets its own throwaway kitchen with made-up food (see Test Kitchen.py), so
the real kitchen_data.json is never touched. Set MINKITCHEN_APP to the path of another
copy of MinKitchen.pyw to test that one instead.
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.request

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ONLY = sys.argv[1] if len(sys.argv) > 1 else ""
CHROME = os.environ.get("CHROME") or shutil.which("google-chrome") or shutil.which("chrome")
PC = {"width": 1100, "height": 850}
PHONE = {"width": 412, "height": 915}
TESTS = []


def test(f):
    TESTS.append(f)
    return f


class Kitchen:
    """One throwaway server, and windows open on it."""

    def __init__(self, browser):
        self.browser = browser
        self.folder = tempfile.mkdtemp()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.url = "http://127.0.0.1:%d/" % self.port
        self.errors = []
        self.contexts = []
        self.start()

    def start(self, data=None):
        self.server = subprocess.Popen([sys.executable, os.path.join(HERE, "Test Kitchen.py"), self.folder, str(self.port)], cwd=self.folder)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", self.port), 0.2).close()
                if data:            # the test server starts with its own made-up food
                    with open(os.path.join(self.folder, "kitchen_data.json"), "w", encoding="utf-8") as f:
                        json.dump(data, f)
                return
            except OSError:
                time.sleep(0.05)
        raise RuntimeError("the test server didn't start")

    def open(self, size=PC, **options):
        if size == PHONE:
            options = {"is_mobile": True, "has_touch": True, **options}     # so it has a phone's scrollbars
        context = self.browser.new_context(viewport=size, **options)
        self.contexts.append(context)
        page = context.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.goto(self.url)
        page.wait_for_selector("#nav button")
        return page

    def saved(self):
        with open(os.path.join(self.folder, "kitchen_data.json"), encoding="utf-8") as f:
            return json.load(f)

    def item(self, kind, id):
        return next((x for x in self.saved()[kind] if x["id"] == id), None)

    def request(self, path, method="GET", body=None, **headers):
        r = urllib.request.Request(self.url + path, body, {k.replace("_", "-"): v for k, v in headers.items()}, method=method)
        try:
            with urllib.request.urlopen(r, timeout=5) as a:
                return a.status, a.headers, a.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def close(self):
        for c in self.contexts:
            c.close()
        self.server.terminate()
        self.server.wait()
        shutil.rmtree(self.folder, ignore_errors=True)


def settle(page):
    """Waits until everything is saved."""
    page.wait_for_timeout(300)
    page.wait_for_function("!dirty && !saving")


def same(got, want):
    assert got == want, "got %r, expected %r" % (got, want)


# ---------------------------------------------------------------- saving and syncing ----

@test
def another_device_change_shows_right_away(k):
    a, b = k.open(), k.open(PHONE)
    a.evaluate("usedUp('i1')")
    b.wait_for_function("DB.inventory.find(i=>i.id==='i1').qty===0")


@test
def edit_made_while_other_changes_load_is_kept(k):
    page, other = k.open(), k.open()
    page.evaluate("""() => { const real=window.fetch; window.fetch=async(u,o)=>{ const r=await real(u,o);
        if(u==='data'&&!(o&&o.method)) await new Promise(f=>setTimeout(f,600)); return r; }; }""")
    other.evaluate("usedUp('i1')")
    page.wait_for_timeout(1300)
    page.evaluate("bumpPrep('p2',1)")          # while the other window's change is still loading
    page.wait_for_timeout(1500)
    settle(page)
    same(k.item("prepped", "p2")["servings"], 5)
    same(k.item("inventory", "i1")["qty"], 0)


@test
def edits_on_both_devices_merge(k):
    a, b = k.open(), k.open()
    a.evaluate("usedUp('i1')")
    b.evaluate("bumpPrep('p2',1)")
    settle(a), settle(b)
    same((k.item("inventory", "i1")["qty"], k.item("prepped", "p2")["servings"]), (0, 5))


@test
def save_that_never_answers_is_tried_again(k):
    page = k.open()
    page.evaluate("""() => { const t=AbortSignal.timeout.bind(AbortSignal); AbortSignal.timeout=()=>t(400);
        const real=window.fetch; let first=true;
        window.fetch=(u,o)=>{ if(o&&o.method==='POST'&&first){ first=false;
            return new Promise((_,no)=>o.signal&&o.signal.addEventListener('abort',no)); } return real(u,o); }; }""")
    page.evaluate("bumpPrep('p2',1)")
    page.wait_for_timeout(1000)
    assert "Not saved" in page.inner_text("body"), "nothing says the save failed"
    page.wait_for_function("!dirty && !saving", timeout=8000)
    same(k.item("prepped", "p2")["servings"], 5)


@test
def saving_a_form_whose_item_was_deleted_elsewhere(k):
    page = k.open()
    for form, save, kind in (("editPrep('p1')", "savePrep('p1')", "prepped"), ("editInv('i1')", "saveInv('i1')", "inventory"),
                             ("editRecipe('r1')", "saveRecipe()", "recipes")):
        id = form.split("'")[1]
        page.evaluate(form)
        page.evaluate("([kind,id]) => { DB[kind]=DB[kind].filter(x=>x.id!==id); }", [kind, id])
        page.evaluate(save)
        assert page.evaluate("!anythingOpen()"), form + " stayed open"
    settle(page)
    same([len(k.saved()[x]) for x in ("prepped", "inventory", "recipes")], [2, 9, 4])


@test
def damaged_import_is_refused(k):
    page = k.open()
    page.set_input_files("#fileInput", {"name": "x.json", "mimeType": "application/json",
                                        "buffer": b'{"prepped":[null],"inventory":[],"recipes":[]}'})
    page.wait_for_timeout(300)
    assert not page.locator("#confirm.show").count(), "offered to import it"


@test
def number_ids_still_work(k):
    page = k.open()
    page.evaluate("DB.prepped[1].id=77; ensureIds(); render()")
    page.click("button[onclick=\"bumpPrep('77',1)\"]")
    same(page.evaluate("DB.prepped[1].servings"), 5)


# ---------------------------------------------------------------- the server ----

@test
def phone_needs_the_code(k):
    same(k.request("data", X_Test_Phone="1")[0], 401)
    status, headers, _ = k.request("pair", "POST", b'{"code":"123456"}', X_Test_Phone="1")
    same(status, 200)
    cookie = headers["Set-Cookie"].split(";")[0]
    same(k.request("data", X_Test_Phone="1", Cookie=cookie)[0], 200)


@test
def phone_always_installs_from_the_address_without_a_port(k):
    import http.client
    import threading
    app = load_app(APP)

    def ask(from_pc, phone_port):
        app.Handler._from_this_pc = lambda self: from_pc
        server.phone_port = phone_port
        c = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
        c.request("GET", "/", headers={"Host": "192.168.1.11:8791"})
        r = c.getresponse()
        return r.status, r.getheader("Location"), r.read().decode()

    with app.Server(("127.0.0.1", 0), app.Handler) as server:
        server.key = "x" * 64
        threading.Thread(target=server.serve_forever, daemon=True).start()
        same(ask(False, 80)[:2], (302, "http://192.168.1.11/"))
        same(ask(True, 80)[0], 200)             # the PC's own window stays put
        status, _, page = ask(False, 8791)      # port 80 was taken, so there's nowhere to send it
        same(status, 200)
        assert 'rel="manifest"' in page, "installing from the code page makes a plain shortcut"
        server.shutdown()


@test
def folder_can_be_deleted_or_updated_after_closing(k):
    if os.path.exists("/proc"):
        assert os.readlink("/proc/%d/cwd" % k.server.pid) != k.folder, "the program sits in its own folder"


@test
def stops_soon_after_everything_is_closed(k):
    app = load_app(APP)
    app.CLOSE_AFTER, app.SEEN_WAIT = 0, 4
    stopped = []
    presence = app.Presence(lambda: stopped.append(True))
    presence.joined("pc")
    time.sleep(7)
    same(stopped, [])               # an open PC window counts for as long as it's open
    presence.seen("phone")
    presence.closed("pc")
    presence.dropped("pc")
    for _ in range(4):
        time.sleep(2)
        presence.seen("phone")
    same(stopped, [])               # the phone is in use
    time.sleep(10)
    same(stopped, [True])           # the phone went quiet without a goodbye


@test
def unsaved_changes_survive_closing_the_phone(k):
    page = k.open(PHONE)
    k.server.terminate()
    k.server.wait()
    page.evaluate("DB.inventory.find(i=>i.id==='i1').qty=77; save()")
    page.wait_for_selector("#saveBar")
    assert "isn\u2019t running" in page.inner_text("#saveBar")
    context = page.context
    page.close()                    # swiped away while the PC is off
    # Meanwhile the PC changed something else.
    data = k.saved()
    next(i for i in data["inventory"] if i["id"] == "i2")["qty"] = 9
    k.start(data)
    page = context.new_page()
    page.goto(k.url)
    page.wait_for_function("document.body.innerText.includes('Saved the changes you made last time')")
    same((k.item("inventory", "i1")["qty"], k.item("inventory", "i2")["qty"]), (77, 9))
    same(page.evaluate("localStorage.getItem('minkitchen-unsaved')"), None)
    k.errors.clear()


@test
def odd_pairing_code_gets_an_answer(k):
    same(k.request("pair", "POST", '{"code":"١٢٣"}'.encode(), X_Test_Phone="1")[0], 403)


@test
def damaged_data_file_is_reported_and_recognized(k):
    with open(os.path.join(k.folder, "kitchen_data.json"), "w") as f:
        f.write("{oops")
    status, headers, _ = k.request("data", "HEAD")
    status, headers, _ = k.request("data")
    same(status, 500)
    with open(os.path.join(k.folder, "kitchen_data.json"), "wb") as f:
        f.write(b"\xff")
    assert k.request("data")[1]["X-Data-Version"] is not None, "a second start would blame another program"


@test
def other_sites_are_refused(k):
    same(k.request("data", "POST", b"{}", Origin="http://evil.example")[0], 403)
    same(k.request("data", Host="evil.example")[0], 403)
    same(k.request("")[1]["X-Frame-Options"], "DENY")


@test
def opens_without_internet(k):
    context = k.browser.new_context(viewport=PC)
    k.contexts.append(context)
    outside = []
    context.route(lambda u: "127.0.0.1" not in u, lambda r: outside.append(r.request.url))   # never answers
    page = context.new_page()
    page.goto(k.url, wait_until="commit")
    page.wait_for_selector("#nav button", timeout=3000)
    page.wait_for_timeout(300)
    same(outside, [])
    same(page.evaluate("document.fonts.check('700 16px Vollkorn') && [...document.fonts].filter(f=>f.status==='loaded').length"), 2)


# ---------------------------------------------------------------- amounts, cooking and stock ----

@test
def tiny_amounts_are_deducted(k):
    page = k.open()
    page.evaluate("openCook('r1',2)")
    same(page.input_value("#ck_1_0"), "0.0046")
    page.evaluate("cookApply()")
    settle(page)
    same(k.item("inventory", "i2")["qty"], 0.9954)


@test
def item_conversion_is_used(k):
    page = k.open()
    same(page.evaluate("convertFor(30,'oz','can',DB.inventory.find(i=>i.id==='i7'))"), 2)
    page.evaluate("openCook('r3',4)")
    same(page.input_value("#ck_0_0"), "2")
    same(page.input_value("#ck_1_0"), "1")      # "1 count" from an item with no unit


@test
def newer_item_with_the_same_name_counts(k):
    page = k.open()
    same(page.evaluate("invByName('milk').id"), "i5")
    same(page.evaluate("recipeStatus(DB.recipes[3]).makeable"), True)


@test
def boiling_water_is_never_missing(k):
    same(k.open().evaluate("recipeStatus(DB.recipes[0]).missing"), [])


@test
def half_stocked_combination_lists_what_is_missing(k):
    page = k.open()
    same(page.evaluate("recipeStatus(DB.recipes[1]).missing"), ["Mirin", "Noodles"])
    page.click("[data-tab=restock]")
    assert "Mirin" in page.inner_text("#view"), "Mirin isn't on the Restock list"


@test
def out_item_can_be_edited_and_restocked(k):
    page = k.open()
    page.evaluate("editInv('i4')")
    page.fill("#i_notes", "2% kind")
    page.evaluate("saveInv('i4')")
    assert page.evaluate("!anythingOpen()"), "asked for an amount"
    page.evaluate("editInv('i4')")
    page.fill("#i_amt0", "1")
    page.evaluate("saveInv('i4')")
    settle(page)
    item = k.item("inventory", "i4")
    same((item["notes"], item["qty"], item["startQty"]), ("2% kind", 1, 1))
    same(page.evaluate("levelStatus(DB.inventory.find(i=>i.id==='i4')).t"), "OK")


@test
def unlisted_unit_survives_editing(k):
    page = k.open()
    page.evaluate("editInv('i8')")
    page.evaluate("saveInv('i8')")
    settle(page)
    same(k.item("inventory", "i8")["unit"], "bottle")


@test
def fractions_and_ranges(k):
    page = k.open()
    for amount, factor, want in (("1 1/2 cup", 2, "3 cup"), ("2-3 cups", 2, "4-6 cups"), ("½ tsp", 2, "1 tsp"), ("1,5 lb", 2, "3 lb"),
                                 ("to taste", 2, "to taste"), ("2 to 3 cloves", 2, "4 to 6 cloves")):
        same(page.evaluate("([a,f]) => scaleAmount(a,f)", [amount, factor]), want)
    same(page.evaluate("[parseAmt('1 1/2 cup'),parseAmt('1/0 cup'),normUnit('boxes'),normUnit('bunches'),normUnit('cups')]"),
         [{"n": 1.5, "unit": "cup"}, {"n": None, "unit": "cup"}, "box", "bunch", "cup"])
    page.evaluate("editRecipe('r4')")
    same(page.input_value("#pn_0_0_0_0"), "0.333")


@test
def ranges_and_words_can_be_edited(k):
    page = k.open()
    page.evaluate("""() => { const p=DB.recipes[0].sections[0].items.map(i=>i.alts[0].parts[0]);
        p[0].amount='2-3 cloves'; p[1].amount='to taste'; editRecipe('r1'); }""")
    same([page.input_value("#pn_0_%d_0_0" % n) for n in (0, 1)], ["2-3", "to taste"])
    same(page.input_value("#pu_0_0_0_0"), "cloves")
    page.fill("#pn_0_0_0_0", "3-4")
    page.fill("#pn_0_1_0_0", "a pinch")
    page.click("#sheet .btn.primary")
    settle(page)
    same([i["alts"][0]["parts"][0]["amount"] for i in k.item("recipes", "r1")["sections"][0]["items"]][:2], ["3-4 cloves", "a pinch"])


@test
def nutrition_uses_the_can_not_the_vegetable(k):
    same(k.open().evaluate("[gramsOf('Crushed tomato','1 can'),gramsOf('Tomato','2'),Math.round(gramsOf('Chickpeas','1 can')),gramsOf('Garlic','3 cloves')]"),
         [400, 240, 425, 15])


@test
def category_guesses(k):
    page = k.open()
    for name, want in (("Ribeye steak", "Protein"), ("Ham", "Protein"), ("Green tea", "Beverage"), ("Dark chocolate", "Baking"),
                       ("Ground coffee", "Beverage"), ("Vanilla yogurt", "Dairy"), ("Butternut squash", "Vegetable"),
                       ("Ground cumin", "Herbs & Spices"), ("Ice cream", "Frozen"), ("Butter", "Oils & Fats"),
                       ("Eggs", "Protein"), ("Eggplant", "Vegetable"), ("Cocoa powder", "Baking"), ("Shampoo", "")):
        got = page.evaluate("n => guessCategory(n)", name)
        assert got == want, "%s: got %r, expected %r" % (name, got, want)


# ---------------------------------------------------------------- the screens ----

@test
def timers_read_the_whole_time(k):
    page = k.open()
    for text, want in (("Simmer 1 1/2 hours", 5400), ("for 1½ hours", 5400), ("½ hour", 1800), ("5 to 10 minutes", 300),
                       ("30-45 seconds", 30), ("1 hour 30 minutes", 5400), ("1 minute and 30 seconds", 90),
                       ("a 45-minute rest", 2700), ("bake 20 min", 1200)):
        got = page.evaluate("t => [...parseTimers(t).matchAll(/startTimer\\((\\d+)/g)].map(m=>+m[1])", text)
        assert got == [want], "%s: got %r" % (text, got)
    page.evaluate("openRecipe('r1')")
    page.click(".timer >> nth=0")
    same(page.inner_text("#timerBar .tclock"), "1:30:00")


@test
def last_button_clears_the_timer(k):
    page = k.open(PHONE)
    page.evaluate("openRecipe('r1'); startTimer(600,'10 minutes'); $('.sheet-scroll').scrollTop=99999")
    page.wait_for_timeout(150)
    assert page.evaluate("$('.sheet .btn.danger').getBoundingClientRect().bottom <= $('#timerBar').getBoundingClientRect().top")


@test
def search_box_stays_while_typing(k):
    page = k.open(PHONE)
    for tab, box, word in (("prepped", "#prepSearch", "soup"), ("inventory", "#invSearch", "milk"),
                           ("recipes", "#recSearch", "stew"), ("restock", "#rstSearch", "onion")):
        page.click("[data-tab=%s]" % tab)
        page.evaluate("s => { window.__box=$(s); }", box)
        page.click(box)
        page.keyboard.type(word)
        assert page.evaluate("s => $(s)===window.__box && document.activeElement===window.__box", box), tab + ": the box was replaced"
        same(page.locator(".tools select:visible").count(), 0)          # plain dropdowns used to show up here
        assert word in page.inner_text("#view .card >> nth=0").lower()
        same(page.locator(".clearx").count(), 1)
        page.keyboard.type("zzz")
        assert "Nothing matches" in page.inner_text("#view"), tab
        page.click(".clearx")
        same(page.input_value(box), "")
        assert page.locator("#view .card").count(), tab


@test
def dates_refresh_on_a_new_day(k):
    page = k.open()
    page.evaluate("shownDay='2000-01-01'; $('#view .count').textContent='old'; window.dispatchEvent(new Event('focus'))")
    page.wait_for_timeout(200)
    assert page.inner_text("#view .count") != "old"


@test
def back_closes_what_is_open(k):
    page = k.open(PHONE)
    page.click(".cardactions >> text=Edit >> nth=0")
    page.fill("#p_name", "Changed")
    page.evaluate("history.back()")
    page.wait_for_selector("#cfsave")                       # asks before losing the change
    page.click("#cfkeep")
    same(page.input_value("#p_name"), "Changed")
    page.click("text=Save >> visible=true")
    page.wait_for_timeout(300)
    same(page.evaluate("[anythingOpen(), !!history.state]"), [False, False])
    page.evaluate("openRecipe('r1')")
    page.evaluate("editRecipe('r1')")
    page.evaluate("history.back()")
    page.wait_for_timeout(300)
    same(page.evaluate("[anythingOpen(), !!history.state, location.href===%s]" % json.dumps(k.url)), [False, False, True])
    page.click("#menuBtn")
    page.evaluate("history.back()")
    page.wait_for_timeout(200)
    same(page.locator("#menu.show").count(), 0)
    page.evaluate("openRecipe('r1'); closeSheet(); openRecipe('r2')")          # closed and opened at once
    page.wait_for_timeout(300)
    same(page.evaluate("[anythingOpen(), !!history.state]"), [True, True])


@test
def keyboard_stays_in_the_open_form(k):
    page = k.open()
    page.click("[data-tab=recipes]")
    page.focus(".card[role=button] >> nth=0")
    page.keyboard.press("Enter")
    for _ in range(25):
        page.keyboard.press("Tab")
        assert page.evaluate("document.activeElement===document.body || !!document.activeElement.closest('#sheet')")
    page.keyboard.press("Escape")
    page.wait_for_timeout(150)
    assert page.evaluate("document.activeElement.matches('.card')"), "focus didn't go back to the card"


@test
def every_screen_fits(k):
    for size in ({"width": 320, "height": 568}, {"width": 360, "height": 640}, PHONE, {"width": 800, "height": 900}, {"width": 915, "height": 412}, {"width": 1000, "height": 800}, PC):
        page = k.open(size)
        for step in ("TAB='prepped';render()", "TAB='inventory';render()", "TAB='recipes';render()", "TAB='restock';render()",
                     "editPrep('p1')", "editInv('i7')", "openRecipe('r1')", "openCook('r1',2)", "editRecipe('r2')", "showAbout()"):
            page.evaluate(step)
            page.wait_for_timeout(30)
            over = page.evaluate("[document.documentElement,...document.querySelectorAll('.sheet-scroll')].map(e=>e.scrollWidth-e.clientWidth)")
            assert page.evaluate("(nav => nav.top>100 || nav.left >= (r => { r.selectNodeContents($('header .title')); return r.getBoundingClientRect().right; })(document.createRange()))($('#nav').getBoundingClientRect())"), "the tabs cover the name at %d wide" % size["width"]
            assert max(over) <= 0, "%s slides sideways at %d wide" % (step, size["width"])


@test
def every_food_picture_exists(k):
    page = k.open()
    svg = k.request("food.svg")[2].decode()
    used = page.evaluate("""() => [...FOOD_WORDS.map(w=>w[0]), ...Object.values(CAT_ART), 'pot', 'jarred', 'book', 'cart', 'plate']""")
    same([u for u in used if 'id="%s"' % u not in svg], [])


@test
def food_pictures_match_the_name(k):
    page = k.open()
    for name, cat, want in (("Banana bread", "Dessert", "bread"), ("Bananas", "Fruit", "banana"), ("Cumin rice", "Main", "rice"),
                            ("Rice vinegar", "Sauce/Condiment", "bottle"), ("Garlic cloves", "Vegetable", "garlic"), ("Eggplant", "", "eggplant"),
                            ("Flour tortillas", "", "flatbread"), ("Peanut butter", "", "jarorange"), ("Tomatoes", "", "tomato"),
                            ("Cloves", "Herbs & Spices", "jarbrown"), ("Chickpeas", "", "chickpeas"), ("Black beans", "", "beans"),
                            ("Green onions", "", "greenonion"), ("Red onion", "", "redonion"), ("Yellow onion", "", "onion"),
                            ("Jalape\u00f1o pepper", "", "greenchili"), ("Jalape\u00f1os", "", "greenchili"), ("Red bell pepper", "", "pepper"),
                            ("Black pepper", "", "jarbrown"), ("Wasabi aioli", "", "jargreen"), ("Garlic aioli", "", "jaryellow"),
                            ("Ground chicken breast", "", "mince"), ("Chicken breast", "", "poultry"), ("Heavy cream", "", "carton"),
                            ("Ice cream", "", "icecream"), ("Japanese curry mix", "", "box"), ("Curry powder", "", "jarbrown"),
                            ("Chicken curry", "", "curry"), ("Coffee beans", "", "coffee"), ("Butter lettuce", "", "greens"),
                            ("Turkey chili", "", "pot"), ("Thai chilies", "", "chili"), ("Water chestnuts", "", "can"),
                            ("Asparagus", "Vegetable", "basket"), ("Mystery", "Soup", "pot"), ("Mystery", "", "plate")):
        assert "#%s\"" % want in page.evaluate("([n,c]) => foodArt(n,c)", [name, cat]), "%s isn't %s" % (name, want)


@test
def long_lists_and_names_fit_at_every_width(k):
    page = k.open()
    page.evaluate("""() => { const long='Slow cooker chicken tortilla soup with black beans, corn and roasted poblano peppers';
        for(let n=0;n<12;n++){ DB.inventory.push({id:'w'+n,name:n%2?long:'Leek',qty:n%3?1234.5:0,startQty:2000,unit:'package',category:'Sauce/Condiment',location:'Freezer',dateIn:'2025-01-02',bestBy:'2025-12-1'+n%10});
          DB.prepped.push({id:'v'+n,name:long,servings:2.5,startServings:12,category:'Rice/Grain',location:'Freezer',dateMade:'2025-01-02',bestBy:'2025-12-1'+n%10}); } }""")
    for tab in ("prepped", "inventory", "recipes", "restock"):
        page.evaluate("t => { TAB=t; render(); }", tab)
        for width in [*range(320, 1400, 40), 799, 801, 999, 1001, 1220, 1920, 2560]:
            page.set_viewport_size({"width": width, "height": 850})
            same(page.evaluate("""() => { const W=innerWidth, bad=[];
                if(document.documentElement.scrollWidth>W) bad.push('the page is wider than the window');
                for(const e of document.querySelectorAll('button,input,h2,.nm,.sub,.chip,.stock,.bar')){ const r=e.getBoundingClientRect(); if(!r.width) continue;
                  if(r.left<-1||r.right>W+1||!e.matches('input')&&e.scrollWidth>e.clientWidth+1&&getComputedStyle(e).display!=='inline') bad.push('cut off: '+e.className+' '+e.textContent.slice(0,40)); }
                for(const e of document.querySelectorAll('.soon .nm')) if(e.clientWidth<130) bad.push('squeezed: '+e.clientWidth);
                return bad.slice(0,3); }"""), [])


@test
def dropdown_stays_inside_a_short_window(k):
    page = k.open({"width": 915, "height": 412})
    page.evaluate("editInv('i1')")
    page.click("#sheet .csel >> nth=0")
    box = page.locator(".cselpop").bounding_box()
    assert box["y"] >= 0 and box["y"] + box["height"] <= 412, "the list runs off the window: %s" % box


@test
def scrollbars_can_be_clicked_and_dragged(k):
    page = k.open({"width": 1100, "height": 500})

    def use_bar(right, y, height, top):
        page.mouse.move(right - 7, y + 25)
        page.mouse.down()
        page.mouse.move(right - 7, y + 65, steps=5)
        page.mouse.up()
        dragged = page.evaluate(top)
        assert dragged > 20, "dragging the bar scrolled %s px" % dragged
        page.mouse.click(right - 7, y + height - 20)
        page.wait_for_timeout(400)
        assert page.evaluate(top) != dragged, "clicking below the bar did nothing"

    page.evaluate("TAB='inventory'; render()")
    same(page.evaluate("innerWidth-document.documentElement.clientWidth"), 14)
    use_bar(1100, 0, 500, "scrollY")
    page.evaluate("editRecipe('r2')")                       # a form scrolls too
    box = page.locator("#sheet .sheet-scroll").bounding_box()
    use_bar(box["x"] + box["width"], box["y"], box["height"], "$('#sheet .sheet-scroll').scrollTop")
    assert page.locator("#scrim.show").count(), "using the bar closed the form"
    page.evaluate("closeSheet(); editInv('i1')")
    page.click("#sheet .csel >> nth=0")
    page.evaluate("$('.cselpop').style.maxHeight='150px'")
    box = page.locator(".cselpop").bounding_box()
    use_bar(box["x"] + box["width"] - 2, box["y"] + 2, box["height"] - 4, "$('.cselpop')?$('.cselpop').scrollTop:-1")
    assert page.locator(".cselpop").count(), "using the bar closed the dropdown"


@test
def page_only_scrolls_when_it_has_to(k):
    page = k.open({"width": 1198, "height": 927})           # the inside of the 1200 x 960 window
    page.evaluate("""TAB='prepped'; DB.prepped=[1,2,3,4,5].map(n=>({...DB.prepped[0],id:'m'+n,name:'Meal '+n,notes:'',bestBy:'2020-01-01'})); render()""")
    hidden = "document.documentElement.scrollHeight-innerHeight"
    same(page.evaluate(hidden), 0)
    for width, count in ((1198, 5), (940, 5), (939, 5), (850, 5), (1198, 4), (850, 4)):     # the last card still scrolls clear of the Add button
        page.set_viewport_size({"width": width, "height": 500})
        page.evaluate("n=>{ DB.prepped=DB.prepped.slice(0,n); render(); scrollTo(0,99999); }", count)
        card, add = page.locator(".meal").last.bounding_box(), page.locator("#fab").bounding_box()
        clear = card["y"] + card["height"] <= add["y"] or card["x"] + card["width"] <= add["x"]
        assert clear, "the Add button covers the last meal at %s wide: %s %s" % (width, card, add)


@test
def window_opens_at_1200_by_960(k):
    page = k.open()
    page.evaluate("sessionStorage.clear()")
    page.add_init_script("""window.resizeTo=(w,h)=>{window.sized=[w,h]}; window.moveTo=(x,y)=>{window.moved=[x,y]};
        const real=matchMedia; window.matchMedia=q=>q.includes('standalone')?{matches:true}:real(q);
        Object.defineProperty(screen,'availHeight',{value:1400}); Object.defineProperty(screen,'availWidth',{value:2560});
        Object.defineProperty(window,'outerWidth',{get:()=>innerWidth+16});""")
    page.reload()
    same(page.evaluate("[sized,moved]"), [[1214, 967], [673, 217]])   # centered, and 7px of each side is Windows' invisible edge


# A pretend app window that a test can size, maximize, and turn from a tab into an app.
PRETEND_WINDOW = """
    window.box={x:0,y:0,w:2560,h:1400}; window.app=%s; window.stuck=%s;
    window.resizeTo=(w,h)=>{ if(!stuck) Object.assign(box,{w,h}); }; window.moveTo=(x,y)=>{ if(!stuck) Object.assign(box,{x,y}); };
    for(const [k,v] of Object.entries({outerWidth:'w',outerHeight:'h',screenX:'x',screenY:'y'})) Object.defineProperty(window,k,{get:()=>box[v]});
    Object.defineProperty(window,'innerWidth',{get:()=>box.w-16});
    Object.defineProperty(screen,'availHeight',{value:1400}); Object.defineProperty(screen,'availWidth',{value:2560});
    const real=matchMedia, mode=new EventTarget(); Object.defineProperty(mode,'matches',{get:()=>app});
    window.matchMedia=q=>q.includes('standalone')?mode:real(q);
    window.install=()=>{ app=true; mode.dispatchEvent(new Event('change')); };"""
WINDOW_SIZE = "[box.w,box.h]"
WINDOW_BOX = "[box.x,box.y,box.w,box.h]"
SAVED_WINDOW = "JSON.parse(localStorage.getItem('minkitchen-app-window'))"


@test
def installed_window_does_not_stay_huge(k):
    # Installing turns the open tab into the app window, at the browser window's size, without a reload.
    page = k.open()
    page.add_init_script(PRETEND_WINDOW % ("false", "false"))
    page.reload()
    page.wait_for_timeout(700)
    same(page.evaluate(WINDOW_SIZE), [2560, 1400])   # a normal tab is left alone
    page.evaluate("install()")
    page.wait_for_timeout(2000)
    same(page.evaluate(WINDOW_BOX), [673, 217, 1214, 967])
    same(page.evaluate(SAVED_WINDOW + ".w"), 1214)


@test
def maximized_window_is_sized_once_it_can_be(k):
    page = k.open()
    page.add_init_script(PRETEND_WINDOW % ("true", "true"))
    page.evaluate("sessionStorage.clear()")
    page.reload()
    page.wait_for_timeout(800)
    same(page.evaluate(SAVED_WINDOW), None)   # Chrome maximized it, so that isn't kept
    page.evaluate("stuck=false; Object.assign(box,{x:50,y:50,w:2000,h:1100})")
    page.wait_for_timeout(1300)
    same(page.evaluate(WINDOW_BOX), [673, 217, 1214, 967])
    page.evaluate("Object.assign(box,{w:1500,h:900})")
    page.wait_for_timeout(700)
    page.evaluate("Object.assign(box,{x:0,y:0,w:2560,h:1400})")
    page.wait_for_timeout(700)
    same(page.evaluate("(s=>[s.w,s.h,s.max])(" + SAVED_WINDOW + ")"), [1500, 900, True])   # maximized on purpose
    # The window reports itself smaller while it closes.
    page.evaluate("Object.assign(box,{x:0,y:0,w:900,h:600}); dispatchEvent(new Event('resize')); dispatchEvent(new Event('pagehide'))")
    same(page.evaluate(SAVED_WINDOW + ".w"), 1500)


@test
def window_opens_where_it_was_left(k):
    page = k.open()
    page.add_init_script(PRETEND_WINDOW % ("true", "false") + " Object.assign(box,{x:500,y:300,w:1000,h:700});")
    page.evaluate("localStorage.setItem('minkitchen-app-window',JSON.stringify({x:10,y:20,w:1400,h:800})); sessionStorage.clear()")
    page.reload()
    same(page.evaluate(WINDOW_BOX), [10, 20, 1400, 800])
    page.evaluate("localStorage.setItem('minkitchen-app-window',JSON.stringify({x:5000,y:20,w:1400,h:800})); sessionStorage.clear(); ")
    page.reload()   # it was left on a monitor that's gone
    same(page.evaluate(WINDOW_BOX), [580, 300, 1400, 800])


def load_app(path):
    import importlib.machinery
    import types
    app = types.ModuleType("app")
    app.__file__ = path
    importlib.machinery.SourceFileLoader("app", path).exec_module(app)
    return app


APP = os.environ.get("MINKITCHEN_APP") or os.path.join(os.path.dirname(HERE), "MinKitchen.pyw")


@test
def adds_itself_to_the_start_menu(k):
    # Pretends to be Windows, with a stand-in for the PowerShell command that makes the shortcut.
    real, made, works = subprocess.run, [], [True]

    def run(command, env, **options):
        if not works[0]:
            raise subprocess.CalledProcessError(1, command)
        made.append((env["MIN_APP"], os.path.basename(env["MIN_ICON"])))
        os.makedirs(os.path.dirname(env["MIN_LINK"]), exist_ok=True)
        open(env["MIN_LINK"], "w").close()

    def open_app_in(folder, icon=None):
        os.makedirs(folder, exist_ok=True)
        shutil.copy(APP, folder)
        shutil.copy(os.path.join(os.path.dirname(HERE), "MinKitchen Icon.ico"), folder)
        if icon:
            with open(os.path.join(folder, "MinKitchen Icon.ico"), "wb") as f:
                f.write(icon)
        load_app(os.path.join(folder, "MinKitchen.pyw")).add_to_start_menu()

    before, platform = dict(os.environ), sys.platform
    here, moved, local = (os.path.join(k.folder, n) for n in ("Mindy's Apps", "Moved", "Local"))
    icons = os.path.join(local, "Min App Icons")
    try:
        os.environ.update(APPDATA=os.path.join(k.folder, "Roaming"), LOCALAPPDATA=local)
        sys.platform, subprocess.run = "win32", run
        works[0] = False
        open_app_in(here)
        same(os.listdir(icons), [])         # it didn't work, so the next start tries again
        works[0] = True
        with open(os.path.join(icons, "MinKitchen 12345678.ico"), "w"), open(os.path.join(icons, "MinTorrent 1.ico"), "w"):
            pass
        open_app_in(here)
        open_app_in(here)
        same(len(made), 1)                  # only the first time
        same(made[0][0], os.path.join(here, "MinKitchen.pyw"))
        same(sorted(os.listdir(icons)), sorted([made[0][1], "MinTorrent 1.ico"]))
        open_app_in(here, b"new picture")
        same(len(made), 2)
        open_app_in(moved, b"new picture")
        same(made[2][0], os.path.join(moved, "MinKitchen.pyw"))
        same(len({icon for _, icon in made}), 3)
        shutil.rmtree(os.environ["APPDATA"])
        open_app_in(moved, b"new picture")
        same(len(made), 4)                  # the shortcut was deleted, so it comes back
    finally:
        sys.platform, subprocess.run = platform, real
        os.environ.clear()
        os.environ.update(before)


@test
def opens_the_installed_window_when_there_is_one(k):
    app = load_app(APP)
    chrome, url = os.path.join(k.folder, "Chrome"), "http://localhost:8791"
    same(app.installed_app(url, chrome), None)
    os.makedirs(os.path.join(chrome, "Default"))
    same(app.installed_app(url, chrome), None)
    # The name real Chrome gave this address when MinKitchen was installed in it.
    os.makedirs(os.path.join(chrome, "Profile 1", "Web Applications", "Manifest Resources", "mdgcocdbdfgkhlgjkfdkgfcbeaicbdll"))
    same(app.installed_app(url, chrome), ["--profile-directory=Profile 1", "--app-id=mdgcocdbdfgkhlgjkfdkgfcbeaicbdll"])


@test
def buttons_that_would_do_nothing(k):
    page = k.open(PHONE)
    page.evaluate("DB.inventory.push({id:'e0',name:'Empty jar',qty:0,startQty:2,unit:'jar',category:'',location:'Freezer'}); TAB='inventory'; render()")
    row = page.locator(".item", has_text="Empty jar")
    assert row.locator("text=Edit").count() == 1 and row.locator("text=Used it all").count() == 0, "an empty item can be used up again"
    page.evaluate("DB.recipes[0].servings=1; openRecipe('r1')")
    assert page.locator("#sheet .stepper button >> nth=0").is_disabled(), "servings can go below 1"


@test
def restock_headings_have_room(k):
    page = k.open(PHONE)
    page.evaluate("DB.inventory.push({id:'s0',name:'Leek',qty:1,startQty:1,unit:'each',category:'',location:'Fridge',bestBy:today()}); TAB='restock'; render()")
    gap = page.evaluate("()=>{ const [a,b]=document.querySelectorAll('.cols>div'); return b.querySelector('.group-h').getBoundingClientRect().top-a.getBoundingClientRect().bottom; }")
    assert gap > 15, "the Restock heading touches the list above it: %s px" % gap


@test
def tab_icons_match(k):
    page = k.open()
    same(page.locator("#nav button svg").count(), 4)
    # Plain line icons: a color inside one would make its tab stand out from the others.
    assert not page.evaluate("/#[0-9a-f]{3,6}\\b|fill=|stroke=/i.test(document.querySelector('#nav').innerHTML)"), "a tab icon has its own color"


@test
def copy_list_is_always_in_reach(k):
    for size in ({"width": 1180, "height": 820}, {"width": 412, "height": 915}):
        page = k.open()
        page.set_viewport_size(size)
        page.evaluate("""() => { window.copied=''; copyText=t=>{ copied=t; };
            for(let n=0;n<40;n++) DB.inventory.push({id:'long'+n,name:'Long '+n,qty:0,unit:'',category:'',location:'Pantry'});
            TAB='restock'; render(); }""")
        button = page.get_by_role("button", name="Copy list")
        same(button.count(), 1)
        box = button.bounding_box()
        assert box["y"] >= 0 and box["y"] + box["height"] <= size["height"], "Copy list is off the screen: %s" % box
        button.click()
        assert "- Long 39 (Out)" in page.evaluate("copied").replace("OUT", "Out"), "the list wasn't copied"


@test
def serving_bar_and_labels(k):
    page = k.open()
    same([b.inner_text() for b in page.locator(".bar").all()], ["1 of 6 left", "4 servings"])
    page.evaluate("bumpPrep('p2',-1)")
    page.evaluate("bumpPrep('p1',2)")
    same([b.inner_text() for b in page.locator(".bar").all()], ["3 of 6 left", "3 of 4 left"])
    assert "Expired" in page.inner_text(".meal >> nth=1")
    page.click("[data-tab=inventory]")
    same(page.locator(".item >> text=/^Out$/").count(), 1)


@test
def filters_are_readable_on_the_phone(k):
    page = k.open(PHONE)
    for tab in ("prepped", "inventory", "recipes", "restock"):
        page.click("[data-tab=%s]" % tab)
        same(page.evaluate("[...document.querySelectorAll('.tools .csel-lab')].filter(e=>e.scrollWidth>e.clientWidth).map(e=>e.textContent)"), [])
        same(page.evaluate("new Set([...document.querySelectorAll('.tools .csel, .dirbtn')].map(e=>e.getBoundingClientRect().top)).size"), 1)


@test
def no_dashes_in_the_text(k):
    page = k.open()
    page.evaluate("DB.inventory.forEach(i=>i.notes='a note')")
    seen = []
    for step in ("TAB='prepped';render()", "TAB='inventory';render()", "TAB='recipes';render()", "TAB='restock';render()",
                 "editInv('i1')", "openRecipe('r1')", "openCook('r1',2)", "editRecipe('r1')", "showAbout()"):
        page.evaluate(step)
        seen.append(page.inner_text("body"))
    seen.append(page.evaluate("recipeText(DB.recipes[0])"))
    assert "\u2014" not in "".join(seen)
    assert "1 servings" not in "".join(seen)


@test
def recipe_round_trip(k):
    page = k.open(PHONE)
    page.click("[data-tab=recipes]")
    page.click("#fab")
    page.fill("#r_name", "Toast & jam <b>")
    page.fill(".altname", "Eggs")
    page.fill(".altnum", "2")
    page.click("text=Save >> visible=true")
    settle(page)
    r = k.saved()["recipes"][-1]
    same((r["name"], r["sections"][0]["items"][0]["alts"][0]["parts"][0]["amount"]), ("Toast & jam <b>", "2"))
    page.click("text=Toast & jam <b>")
    page.click("text=I made this")
    page.click("text=Done")
    settle(page)
    same(k.item("inventory", "i3")["qty"], 10)
    same(k.saved()["prepped"][-1]["name"], "Toast & jam <b>")


def main():
    failed = 0
    with sync_playwright() as p:
        # Playwright hides scrollbars unless it's told not to.
        browser = p.chromium.launch(executable_path=CHROME, ignore_default_args=["--hide-scrollbars"])
        for t in TESTS:
            if ONLY not in t.__name__:
                continue
            k = Kitchen(browser)
            try:
                t(k)
                assert not k.errors, "errors on the page: %s" % k.errors
                print("ok    ", t.__name__)
            except Exception as e:
                failed += 1
                print("FAILED", t.__name__, "|", str(e).splitlines()[0] if str(e) else traceback.format_exc().splitlines()[-3].strip())
            finally:
                k.close()
        browser.close()
    print("\n%s" % ("All passed." if not failed else "%d failed." % failed))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()

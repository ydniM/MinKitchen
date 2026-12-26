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

    def start(self):
        self.server = subprocess.Popen([sys.executable, os.path.join(HERE, "Test Kitchen.py"), self.folder, str(self.port)])
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", self.port), 0.2).close()
                return
            except OSError:
                time.sleep(0.05)
        raise RuntimeError("the test server didn't start")

    def open(self, size=PC, **options):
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
                            ("Mystery", "Soup", "pot"), ("Mystery", "", "plate")):
        assert "#%s\"" % want in page.evaluate("([n,c]) => foodArt(n,c)", [name, cat]), "%s isn't %s" % (name, want)


@test
def tab_icons_match(k):
    page = k.open()
    same(page.locator("#nav button svg").count(), 4)
    # Plain line icons: a color inside one would make its tab stand out from the others.
    assert not page.evaluate("/#[0-9a-f]{3,6}\\b|fill=|stroke=/i.test(document.querySelector('#nav').innerHTML)"), "a tab icon has its own color"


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
        browser = p.chromium.launch(executable_path=CHROME)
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

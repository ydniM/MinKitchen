"""End-to-end tests for MinKitchen. Needs Python with playwright and opencv-python, plus Chrome and openssl.

  python "Tests/Run Tests.py"            run everything
  python "Tests/Run Tests.py" timer      run only tests whose name contains "timer"

The tests use a stand-in for GitHub with made-up food (see Test Server.py), so the real
kitchen is never touched. Set MINKITCHEN_SITE to another copy's folder to test that one.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

from playwright.sync_api import sync_playwright

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
CHROME = os.environ.get("CHROME") or shutil.which("google-chrome") or shutil.which("chrome")
URL = "https://ydnim.github.io/MinKitchen/"
PC = {"width": 1100, "height": 850}
PHONE = {"width": 412, "height": 915}
AT_ONCE = 4
TESTS = []

_spec = importlib.util.spec_from_file_location("server", os.path.join(HERE, "Test Server.py"))
github = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(github)


def test(f):
    TESTS.append(f)
    return f


class Kitchen:
    """One throwaway kitchen on the stand-in GitHub, and windows open on it."""
    url = URL

    def __init__(self, browser, hub):
        self.browser, self.hub = browser, hub
        hub.reset(json.dumps(github.kitchen()))
        self.errors = []
        self.contexts = []

    def device(self, size=PC, key=github.GOOD_KEY, **options):
        """A browser of its own. Its windows share one storage, like on a real device."""
        if size == PHONE:
            options = {"is_mobile": True, "has_touch": True, **options}     # so it has a phone's scrollbars
        context = self.browser.new_context(viewport=size, **options)
        self.contexts.append(context)
        context.set_default_timeout(5000)
        if key:
            context.add_init_script("if(location.protocol!=='about:' && !localStorage.getItem('minkitchen-key')) localStorage.setItem('minkitchen-key','%s')" % key)
        return context

    def window(self, device, wait="#nav button", url=URL):
        page = device.new_page()
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on("console", lambda m: self.errors.append(m.text) if "Content Security Policy" in m.text else None)
        page.goto(url)
        page.wait_for_selector(wait)
        return page

    def open(self, size=PC, **options):
        return self.window(self.device(size, **options))

    def saved(self):
        return json.loads(self.hub.raw)

    def item(self, kind, id):
        return next((x for x in self.saved()[kind] if x["id"] == id), None)

    def edit(self, change):
        """A save from some other device."""
        d = self.saved()
        change(d)
        self.hub.save(json.dumps(d).encode())

    def close(self):
        for c in self.contexts:
            c.close()


def until(page, js, seconds=15):
    """Playwright's own wait_for_function is blocked by the page's security rules."""
    end = time.time() + seconds
    while time.time() < end:
        try:
            if page.evaluate("!!(%s)" % js):
                return
        except Exception as e:
            if "navigation" not in str(e) and "not defined" not in str(e):
                raise
        time.sleep(0.05)
    raise AssertionError("never happened: " + js)


def read_code(picture):
    """What a phone's camera reads in a QR code."""
    import base64
    import cv2
    import numpy
    return cv2.QRCodeDetector().detectAndDecode(cv2.imdecode(numpy.frombuffer(base64.b64decode(picture.split(",")[1]), numpy.uint8), 1))[0]


def settle(page):
    """Waits until everything is saved."""
    until(page, "!dirty && !saving")


def by_id(d, kind, id):
    return next(x for x in d[kind] if x["id"] == id)


def same(got, want):
    assert got == want, "got %r, expected %r" % (got, want)


# ---------------------------------------------------------------- setting up ----

@test
def first_time_connect_and_import(k):
    # Like an old kitchen file: indented, with accents, an item without an id, and fields the page doesn't know.
    old = github.kitchen()
    del old["inventory"][8]["id"]
    old["inventory"][0].update(name="Jalapeño ½", shelf={"row": 2})
    old["recipes"].append({"id": "r9", "name": "Old style", "servings": 2, "ingredients": [{"name": "Eggs", "amount": "2"}]})
    old["someday"] = ["keep me"]
    text = json.dumps(old, ensure_ascii=False, indent=2)
    k.hub.reset(None)
    page = k.window(k.device(key=None), "#keyInput")
    link = page.locator("#cover li a").get_attribute("href")
    assert "contents=write" in link and "expires_in=none" in link, link
    for key, want in (("", "Paste your access key first"), ("github_pat_wrong", "didn’t accept that key"), (github.OTHER_KEY, "can’t open MinKitchen-Data")):
        page.fill("#keyInput", key)
        page.click("#keyForm .primary")
        page.wait_for_selector("#keyMsg >> text=" + want)
    page.fill("#keyInput", "  %s\n" % github.GOOD_KEY)
    page.click("#keyForm .primary")
    page.wait_for_selector("text=Bring in your kitchen")
    page.set_input_files("#fileInput", {"name": "x.json", "mimeType": "application/json", "buffer": b'{"feeds":[]}'})
    page.wait_for_selector("text=isn’t a MinKitchen kitchen")
    same(k.hub.raw, None)
    page.set_input_files("#fileInput", {"name": "kitchen_data.json", "mimeType": "application/json", "buffer": text.encode()})
    page.wait_for_selector("text=2 prepped meals, 9 inventory items, and 5 recipes came in")
    settle(page)
    same(k.hub.history[0], text.encode())           # the file itself, byte for byte
    now = k.saved()
    assert now["inventory"][8].pop("id"), "no id"
    del now["recipes"][4]["sections"], old["recipes"][4]["ingredients"]
    same(now, old)                                  # and nothing else changed
    phone = k.open(PHONE)
    same(phone.evaluate("DB.inventory[0].name"), "Jalapeño ½")


@test
def start_empty_and_read_only_key(k):
    k.hub.reset(None)
    page = k.window(k.device(key=github.READ_KEY), "text=Start empty")
    page.click("text=Start empty")
    page.wait_for_selector("text=This key can’t save")
    page = k.window(k.device(), "text=Start empty")
    page.click("text=Start empty")
    page.wait_for_selector("#nav button")
    page.evaluate("DB.inventory.push({id:'n1',name:'Rice',qty:1,startQty:1}); save()")
    settle(page)
    same([i["name"] for i in k.saved()["inventory"]], ["Rice"])


@test
def phone_is_set_up_by_scanning_the_code(k):
    pc = k.open()
    pc.click("#menuBtn")
    pc.click("text=Set up phone")
    pc.wait_for_selector(".qr svg")
    pc.evaluate("""() => new Promise(done=>{ const s=new XMLSerializer().serializeToString($('.qr svg')), i=new Image();
        i.onload=()=>{ const c=document.createElement('canvas'); c.width=c.height=600; c.getContext('2d').drawImage(i,0,0,600,600); window.shot=c.toDataURL(); done(); };
        i.src='data:image/svg+xml;base64,'+btoa(s); })""")
    link = read_code(pc.evaluate("shot"))
    same(link, URL + "#key=" + github.GOOD_KEY)
    device = k.device(PHONE, key=None)
    phone = k.window(device, url=link)
    same(phone.evaluate("[location.href, localStorage.getItem('minkitchen-key')]"), [URL, github.GOOD_KEY])
    # A link with a key that doesn't work can't replace one that does.
    again = k.window(device, url=URL + "#key=github_pat_wrong")
    same(again.evaluate("[location.href, localStorage.getItem('minkitchen-key')]"), [URL, github.GOOD_KEY])


@test
def a_dead_key_can_be_replaced_without_losing_changes(k):
    device = k.device()
    page = k.window(device)
    page.evaluate("KEY='github_pat_revoked'; localStorage.setItem('minkitchen-key',KEY); usedUp('i1')")
    page.click("#saveBar >> text=Enter a new key")
    page.fill("#keyInput", github.GOOD_KEY)
    page.click("#keyForm .primary")
    until(page, "DB && started && !dirty && !saving")
    same(k.item("inventory", "i1")["qty"], 0)
    same(page.locator("#saveBar:visible").count(), 0)


# ---------------------------------------------------------------- saving ----

@test
def another_device_change_shows_when_you_come_back(k):
    a, b = k.open(), k.open(PHONE)
    a.evaluate("usedUp('i1')")
    settle(a)
    b.evaluate("window.dispatchEvent(new Event('focus'))")
    until(b, "DB.inventory.find(i=>i.id==='i1').qty===0")
    k.hub.reads.clear()
    b.evaluate("refreshIfStale()")
    b.wait_for_timeout(300)
    same(k.hub.reads, [304])        # nothing new, so the kitchen isn't sent again


@test
def edits_on_both_devices_merge(k):
    a, b = k.open(), k.open()
    a.evaluate("usedUp('i1'); del('recipes','r2'); $('#cfyes').click()")
    b.evaluate("bumpPrep('p2',1); DB.inventory.find(i=>i.id==='i1').notes='Top shelf'; DB.inventory.push({id:'n1',name:'Rice',qty:1,startQty:1}); save()")
    settle(a), settle(b)
    i = k.item("inventory", "i1")
    same((i["qty"], i["notes"], k.item("prepped", "p2")["servings"], k.item("recipes", "r2"), k.item("inventory", "n1")["qty"]), (0, "Top shelf", 5, None, 1))
    same(b.locator("#notes .note").count(), 0)


@test
def the_same_thing_changed_on_both_says_so(k):
    page = k.open()

    def other(d):
        by_id(d, "inventory", "i3").update(qty=6, unit="count")
        by_id(d, "recipes", "r1")["instructions"] = "Written on the phone"
        by_id(d, "prepped", "p1")["notes"] = "Changed on the phone"
        d["prepped"] = [p for p in d["prepped"] if p["id"] != "p2"]
    k.edit(other)
    page.evaluate("""() => { DB.inventory.find(i=>i.id==='i3').qty=2; DB.recipes[0].instructions='Written on the PC';
        DB.prepped=DB.prepped.filter(p=>p.id!=='p1'); DB.prepped[0].servings=3; save(); }""")
    settle(page)
    same(k.item("inventory", "i3")["qty"], 2)
    same({r["name"]: r["instructions"] for r in k.saved()["recipes"] if "Cumin" in r["name"]},
         {"Cumin rice": "Written on the PC", "Cumin rice (other device)": "Written on the phone"})
    same((k.item("prepped", "p1")["notes"], k.item("prepped", "p2")["servings"]), ("Changed on the phone", 3))
    notes = page.inner_text("#notes")
    for text in ("“Eggs” was changed on two devices. This one’s change was kept: 2. The other one said: 6.", "Both versions are in Recipes",
                 "“Chicken curry” was deleted on one device", "“Lentil soup with spinach and roasted garlic” was deleted"):
        assert text in notes, "%r isn't in %r" % (text, notes)
    page.click("#notes button >> nth=0")
    same(page.locator("#notes .note").count(), 3)


@test
def no_internet_keeps_changes_and_saves_later(k):
    device = k.device()
    page = k.window(device)
    until(page, "navigator.serviceWorker.controller")
    page.wait_for_timeout(500)
    k.hub.offline = True
    page.evaluate("savedMsg='Saved'; usedUp('i1')")
    page.wait_for_selector("text=No internet. Your changes are kept on this device")
    page.close()
    page = k.window(device)                 # opens without internet, with the change still there
    until(page, "DB.inventory.find(i=>i.id==='i1').qty===0")
    until(page, "[...document.fonts].some(f=>f.family.includes('Sansita')&&f.status==='loaded')")
    k.edit(lambda d: by_id(d, "inventory", "i2").update(qty=7))       # meanwhile, on the other device
    k.hub.offline = False
    page.evaluate("window.dispatchEvent(new Event('online'))")
    settle(page)
    same((k.item("inventory", "i1")["qty"], k.item("inventory", "i2")["qty"]), (0, 7))
    same(page.locator("#saveBar:visible").count(), 0)
    same(page.evaluate("Object.keys(localStorage).filter(x=>x.startsWith(WAITING)).length"), 0)


@test
def closing_right_after_a_change_still_saves(k):
    device = k.device()
    page = k.window(device)
    until(page, "navigator.serviceWorker.controller")
    page.evaluate("usedUp('i1')")
    page.close(run_before_unload=True)
    k.window(k.device(PHONE)).wait_for_timeout(1500)
    same(k.item("inventory", "i1")["qty"], 0)
    page = k.window(device)
    settle(page)
    same(len(k.hub.history), 2)             # not saved a second time


@test
def two_windows_on_one_device(k):
    device = k.device()
    a, b = k.window(device), k.window(device)
    a.evaluate("usedUp('i1')")
    b.evaluate("bumpPrep('p2',1)")
    settle(a), settle(b)
    same((k.item("inventory", "i1")["qty"], k.item("prepped", "p2")["servings"]), (0, 5))


@test
def lost_answer_is_not_a_conflict(k):
    page = k.open()
    k.hub.fail = ["lost"]
    page.evaluate("bumpPrep('p2',1)")
    settle(page)
    same((k.item("prepped", "p2")["servings"], len(k.hub.history), page.locator("#notes .note").count()), (5, 2, 0))


@test
def busy_and_hanging_github_are_tried_again(k):
    page = k.open()
    for fail, want in ((500, "GitHub isn’t answering"), (403, "GitHub isn’t answering"), ("hang", "No internet")):
        k.hub.fail = [fail]
        page.evaluate("() => { if(!window.t){ window.t=AbortSignal.timeout.bind(AbortSignal); AbortSignal.timeout=()=>t(800); } bumpPrep('p2',1); }")
        page.wait_for_selector("#saveBar >> text=" + want)
        page.evaluate("flush()")
        settle(page)
        page.wait_for_selector("#saveBar", state="hidden")
    same(k.item("prepped", "p2")["servings"], 7)


@test
def an_older_copy_from_github_is_ignored(k):
    page = k.open()
    page.evaluate("usedUp('i1')")
    settle(page)
    k.hub.stale = 1
    page.evaluate("refreshIfStale()")
    page.wait_for_timeout(300)
    same(page.evaluate("DB.inventory[0].qty"), 0)
    # The other device saves, and GitHub answers with the oldest version once more.
    k.edit(lambda d: by_id(d, "inventory", "i2").update(qty=7))
    k.hub.history[-2] = k.hub.history[0]
    k.hub.stale = 1
    page.evaluate("bumpPrep('p2',1)")
    settle(page)
    same((k.item("inventory", "i1")["qty"], k.item("inventory", "i2")["qty"], k.item("prepped", "p2")["servings"]), (0, 7, 5))


@test
def edit_made_while_saving_is_kept(k):
    page = k.open()
    k.hub.slow = 0.7
    page.evaluate("usedUp('i1'); flush(); setTimeout(()=>bumpPrep('p2',1),200)")
    page.wait_for_timeout(400)
    settle(page)
    same((k.item("inventory", "i1")["qty"], k.item("prepped", "p2")["servings"]), (0, 5))


@test
def damaged_file_is_never_overwritten(k):
    page = k.open()
    k.hub.save(b'{"prepped":[],')
    page.evaluate("usedUp('i1')")
    page.wait_for_selector("#saveBar >> text=can’t be read")
    same(k.hub.raw, b'{"prepped":[],')
    page = k.window(k.device(), "text=couldn’t be read")
    assert page.locator("a[href*='commits/main/kitchen_data.json']").count()


@test
def a_kitchen_over_1_mb_loads(k):
    k.edit(lambda d: d["recipes"][0].update(notes="é" * 600000))
    page = k.open()
    same(page.evaluate("DB.recipes[0].notes.length"), 600000)
    page.evaluate("usedUp('i1')")
    settle(page)
    same((k.item("inventory", "i1")["qty"], len(k.item("recipes", "r1")["notes"])), (0, 600000))


@test
def full_browser_storage_still_saves(k):
    device = k.device()
    device.add_init_script("Storage.prototype.setItem=new Proxy(Storage.prototype.setItem,{apply(f,s,a){ if(/saved|waiting/.test(a[0])) throw new Error('full'); return f.apply(s,a); }})")
    page = k.window(device)
    page.evaluate("usedUp('i1')")
    settle(page)
    same(k.item("inventory", "i1")["qty"], 0)
    k.hub.offline = True
    page.evaluate("bumpPrep('p2',1)")
    page.wait_for_selector("text=keep this window open")


@test
def newer_version_loads_by_itself(k):
    page = k.open()
    until(page, "version")
    page.evaluate("window.old=true; TMR.total=60; versionAt=0; comeBack()")
    k.hub.version = "2"
    page.wait_for_timeout(300)
    page.evaluate("versionAt=0; comeBack()")
    page.wait_for_timeout(500)
    same(page.evaluate("window.old"), True)         # a timer is running
    page.evaluate("TMR.total=0; versionAt=0; comeBack()")
    page.wait_for_timeout(1000)
    same(page.evaluate("window.old===undefined && started"), True)


@test
def only_talks_to_github(k):
    device = k.device()
    asked = set()
    device.on("request", lambda r: asked.add(r.url.split("/")[2]) if r.url.startswith("http") else None)
    page = k.window(device)
    page.wait_for_timeout(500)
    same(asked, {"ydnim.github.io", "api.github.com"})
    same(page.evaluate("fetch('https://evil.example/').then(()=>'sent',()=>'blocked')"), "blocked")
    k.errors.clear()


@test
def the_page_can_be_installed(k):
    page = k.open()
    session = page.context.new_cdp_session(page)
    errors = {e["errorId"] for e in session.send("Page.getInstallabilityErrors")["installabilityErrors"]}
    same(errors - {"in-incognito", "not-from-secure-origin"}, set())      # the test's private window and certificate
    same(page.evaluate("getComputedStyle(document.querySelector('header')).backgroundColor"), "rgb(219, 232, 251)")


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
                       ("Eggs", "Protein"), ("Eggplant", "Vegetable"), ("Cocoa powder", "Baking"), ("Shampoo", ""),
                       ("Green beans", "Vegetable"), ("Canned green beans", "Canned & Jarred"), ("Almond milk", "Dairy"), ("Almonds", "Nuts & Seeds"),
                       ("Grapeseed oil", "Oils & Fats"), ("Tuna in oil", "Protein"), ("Donuts", "Other"), ("Egg noodles", "Grain/Starch"),
                       ("Cherry tomatoes", "Vegetable"), ("Grape tomatoes", "Vegetable"), ("Tomato soup", "Canned & Jarred"), ("Cream of tartar", "Baking")):
        got = page.evaluate("n => guessCategory(n)", name)
        assert got == want, "%s: got %r, expected %r" % (name, got, want)


@test
def whole_words_pick_the_weight_and_nutrition(k):
    page = k.open()
    same(page.evaluate("[autoDensity('Boiled eggs'), autoDensity('Donuts'), perCount('Veggie broth'), nutrFor('Veggie burger')]"), [None] * 4)
    same(page.evaluate("['Butternut squash','Coconut water','Green beans','Eggs','Tomatoes','Black peppercorns'].map(n=>nutrFor(n).kcal)"), [45, 19, 31, 155, 18, 251])


@test
def amounts_read_right(k):
    page = k.open()
    same(page.evaluate("[[3,'can'],[1,'can'],[0,'cup'],[0.5,'cup'],[2,'box'],[2,'lb'],[3,'count'],[2,'bottle'],[4,'']].map(([n,u])=>amountStr(n,u))"),
         ["3 cans", "1 can", "0 cups", "0.5 cup", "2 boxes", "2 lb", "3", "2 bottles", "4"])
    same(page.evaluate("['2 can','1 cans','1 1/2 cup','2-3 cup','2 tbsp','1 count','to taste','2 cup sifted',''].map(tidyAmount)"),
         ["2 cans", "1 can", "1 1/2 cups", "2-3 cups", "2 tbsp", "1", "to taste", "2 cup sifted", ""])
    same(page.evaluate("['1,000 g','1\u215c cup','\u215d tsp'].map(a=>parseAmt(a).n)"), [1000, 1.375, 0.625])
    page.click("[data-tab=inventory]")
    assert "3 cans" in page.inner_text("#view")


@test
def dates_only_show_a_year_when_it_helps(k):
    page = k.device()
    page.add_init_script("""const Real=Date, shift=new Date(2026,11,29,9).getTime()-Real.now();
        Date=class extends Real{ constructor(...a){ a.length?super(...a):super(Real.now()+shift); } static now(){ return Real.now()+shift; } };""")
    page = k.window(page)
    same(page.evaluate("['2027-01-04','2026-12-31','2026-01-02','2025-12-01','2028-01-04'].map(shortDate)"),
         ["Jan 4", "Dec 31", "Jan 2", "Dec 1, 2025", "Jan 4, 2028"])


@test
def timer_buttons_always_work(k):
    page = k.open()
    for wait in (0, 60, 120, 180, 240, 30, 90, 150):
        page.evaluate("stopTimer(); startTimer(600,'10 minutes')")
        page.wait_for_timeout(wait)
        box = page.locator("#tpause").bounding_box()
        page.mouse.move(box["x"] + 10, box["y"] + 10)
        page.mouse.down()
        page.wait_for_timeout(150)          # the clock ticks in the middle of some of these
        page.mouse.up()
        assert page.evaluate("TMR.paused"), "a click on Pause was lost"
    page.click("#tpause")
    page.focus("#tstop")
    page.wait_for_timeout(1300)
    same(page.evaluate("document.activeElement.id"), "tstop")
    assert page.inner_text(".tclock") != "10:00"


@test
def a_second_timer_asks_first(k):
    page = k.open()
    page.evaluate("openRecipe('r1')")
    page.click(".timer >> nth=0")
    page.click(".timer >> nth=1")
    same(page.inner_text(".cfmsg"), "A timer for 1 1/2 hours is already set. Replace it with 5 to 10 minutes?")
    page.click("#cfno")
    same(page.inner_text(".tlabel"), "1 1/2 hours")
    page.click(".timer >> nth=1")
    page.click("#cfyes")
    same(page.inner_text(".tlabel"), "5 to 10 minutes")
    page.evaluate("TMR.end=Date.now()")
    page.wait_for_selector("#timerBar.done")
    page.click(".timer >> nth=0")           # the old one is over, so there's nothing to ask
    same(page.inner_text(".tlabel"), "1 1/2 hours")


@test
def an_empty_item_with_a_replacement_is_not_on_restock(k):
    page = k.open()
    names = "restockView().low.map(i=>i.id)"
    assert "i4" not in page.evaluate(names)                                          # empty milk, and i5 is a new one
    page.evaluate("DB.inventory.find(i=>i.id==='i4').qty=1; usedUp('i4')")
    same(page.inner_text("#toast"), "Marked out. You still have another one.")
    page.evaluate("DB.inventory.find(i=>i.id==='i5').qty=1")
    same(page.evaluate(names + ".filter(i=>i==='i4'||i==='i5')"), ["i5"])            # the new one is low
    page.evaluate("DB.inventory.find(i=>i.id==='i5').bestBy='2020-01-01'")
    assert "i4" in page.evaluate(names)                                              # nothing left to use
    page.evaluate("DB.inventory=DB.inventory.filter(i=>i.id!=='i5')")
    assert "i4" in page.evaluate(names)


@test
def keyboard_keeps_its_place(k):
    page = k.open()
    focused = "document.activeElement.getAttribute('aria-label')||document.activeElement.innerText"
    page.focus("#view .meal:last-child [aria-label='One more serving']")
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    same(page.evaluate(focused), "One more serving")
    same(page.evaluate("DB.prepped.find(p=>p.id==='p2').servings"), 6)
    page.click("[data-tab=inventory]")
    page.focus(".csel.filter")
    page.keyboard.press("Enter")
    page.wait_for_selector(".cselpop")
    page.wait_for_timeout(50)
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    same(page.evaluate(focused), "Protein")
    page.evaluate("openRecipe('r1')")
    page.focus("[aria-label='More servings']")
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    same(page.evaluate(focused), "More servings")
    same(page.inner_text(".servscale .val"), "4")


@test
def calendar_stays_inside_a_short_window(k):
    page = k.open({"width": 915, "height": 412})
    page.evaluate("editInv('i7'); $('#i_best_btn').scrollIntoView({block:'center'})")
    page.wait_for_timeout(100)
    page.click("#i_best_btn")
    top, bottom = page.evaluate("(()=>{ const b=$('.calpop').getBoundingClientRect(); return [b.top,b.bottom]; })()")
    assert top >= 0 and bottom <= 412, (top, bottom)
    page.click(".calpop >> text=Today")
    same(page.evaluate("$('#i_best').value===today()"), True)


@test
def sort_arrow_stays_beside_sort(k):
    page = k.open(PHONE)
    for width in (320, 360, 384, 412):
        page.set_viewport_size({"width": width, "height": 800})
        for tab in ("prepped", "inventory", "recipes", "restock"):
            page.click("[data-tab=%s]" % tab)
            sort, arrow = page.evaluate("(()=>{ const a=$('.dirbtn'); return [[...document.querySelectorAll('.csel.filter')].pop(),a].map(x=>x.getBoundingClientRect().top); })()")
            assert abs(sort - arrow) < 2, (width, tab, sort, arrow)


@test
def opens_while_the_site_has_an_error(k):
    device = k.device()
    page = k.window(device)
    until(page, "navigator.serviceWorker.controller")
    page.evaluate("navigator.serviceWorker.ready.then(()=>1)")
    page.wait_for_timeout(500)
    k.hub.down = True
    page.reload()
    page.wait_for_selector("#nav button")
    assert "Chicken curry" in page.inner_text("#view")
    k.hub.down = False


@test
def sizes_travel_with_the_amount(k):
    """Cooking here and changing a note there must not mix one side's sizes with the other's amount."""
    page = k.open()
    got = page.evaluate("""(()=>{ const item=(qty,packs)=>({id:'a',name:'Beans',unit:'oz',startQty:30,qty,...(packs?{packs}:{})}), only=i=>({prepped:[],recipes:[],inventory:[i]});
        return merge(only(item(30,[{size:15,count:2}])), only(item(20,[{size:15,count:2}])), only(item(45,[{size:15,count:3}]))).inventory[0]; })()""")
    same([got["qty"], got["packs"]], [20, [{"size": 15, "count": 2}]])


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
def no_timers_on_the_phone(k):
    device = k.device(PHONE, user_agent="Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Mobile Safari/537.36")
    page = k.window(device)
    page.evaluate("openRecipe('r1')")
    assert "Simmer for 1 1/2 hours." in page.inner_text("#sheet")
    same(page.locator("#sheet .timer, #sheet .rd-steps [onclick]").count(), 0)
    page.evaluate("closeSheet(); startTimer(600,'10 minutes')")         # one left from before they were taken out
    page = start_over(page)
    same(page.locator("#timerBar.show").count(), 0)


@test
def comes_back_where_you_were(k):
    k.edit(lambda d: d["recipes"][0].update(instructions="Stir well.\n" * 80))
    k.edit(lambda d: d["inventory"].extend(github.inv("x%d" % n, "Rice %d" % n, 1, "lb") for n in range(40)))
    leave = "Object.defineProperty(document,'hidden',{value:true,configurable:true}); document.dispatchEvent(new Event('visibilitychange'))"
    where = "[TAB, search.inventory, FILT.inv.loc, Math.round(scrollY)]"
    device = k.device(PHONE)
    page = k.window(device)
    page.click("[data-tab=inventory]")
    page.evaluate("search.inventory='rice'; FILT.inv.loc='Pantry'; render(); scrollTo(0,700)")
    want = page.evaluate(where)
    same(want, ["inventory", "rice", "Pantry", 700])
    page.evaluate(leave)
    # Android closed it: the app comes back as a reload, or starts from scratch.
    page.reload()
    page.wait_for_selector("#nav button")
    page.wait_for_timeout(300)
    same(page.evaluate(where), want)
    same(page.input_value("#invSearch"), "rice")
    page = start_over(page)
    page.wait_for_timeout(300)
    same(page.evaluate(where), want)
    # An open recipe, scaled and scrolled. Back still closes it.
    page.click("[data-tab=recipes]")
    page.evaluate("openRecipe('r1',6); $('.sheet-scroll').scrollTop=400")
    for again in ("reload", "from scratch"):
        if again == "reload":
            page.evaluate(leave)
            page.reload()
            page.wait_for_selector("#nav button")
        else:
            start_over(page)
        page.wait_for_timeout(300)
        same(page.evaluate("[TAB, isOpen('#scrim'), $('.stepper .val').textContent, Math.round($('.sheet-scroll').scrollTop)]"), ["recipes", True, "6", 400])
    page.evaluate("history.back()")
    page.wait_for_timeout(300)
    same(page.evaluate("[TAB, anythingOpen(), !!history.state.layer]"), ["recipes", False, False])
    # A closed recipe stays closed, and so does one that was deleted elsewhere.
    page.evaluate(leave)
    page.reload()
    page.wait_for_selector("#nav button")
    same(page.evaluate("anythingOpen()"), False)
    page.evaluate("openRecipe('r1')")
    page.evaluate(leave)
    page.evaluate("DB.recipes=DB.recipes.filter(r=>r.id!=='r1'); save()")
    settle(page)
    page.reload()
    page.wait_for_selector("#nav button")
    page.wait_for_timeout(200)
    same(page.evaluate("[TAB, anythingOpen(), !!history.state.layer]"), ["recipes", False, False])


LEAVE = "Object.defineProperty(document,'hidden',{value:true,configurable:true}); document.dispatchEvent(new Event('visibilitychange'))"


def start_over(page, wait=0, warned=True):
    """Android closes the app in the background and wipes its session storage. It's still among the open apps, so its history comes back."""
    if warned:
        page.evaluate(LEAVE)
    else:
        page.evaluate("window.removeEventListener('pagehide',savePlace)")
    page.add_init_script("if(location.protocol!=='about:') sessionStorage.removeItem('minkitchen-place')")
    page.goto("about:blank")
    time.sleep(wait)
    page.go_back()
    page.wait_for_selector("#nav button")
    page.wait_for_timeout(200)
    return page


@test
def half_filled_forms_come_back(k):
    device = k.device(PHONE)
    page = k.window(device)
    boxes = "sheetState()"
    # A new item, with a second size, a picked category and a date.
    page.click("[data-tab=inventory]")
    page.click("#fab")
    page.fill("#i_name", "Oat milk")
    page.evaluate("addPackLine(); $('#i_cat').value='Beverage'; $('#i_cat').dispatchEvent(new Event('change')); $('#i_best').value='2030-05-06'; $('#i_unit').value='cup'")
    page.fill("#i_amt0", "2")
    page.fill(".packrow:nth-child(2) .pk-size", "3")
    page.fill("#i_notes", "From the market")
    want = page.evaluate(boxes)
    page = start_over(page)
    same(page.evaluate(boxes), want)
    same(page.inner_text("#i_cat_btn"), "Beverage")
    assert "2030" in page.inner_text("#i_best_btn")
    assert "5 cups total" in page.inner_text("#i_amthint")
    page.fill("#i_name", "Oat milk eggs")                   # a category picked by hand isn't guessed over
    same(page.input_value("#i_cat"), "Beverage")
    page.evaluate("history.back()")
    page.wait_for_selector("#cfsave")                       # leaving still asks
    page.click("#cfsave")
    settle(page)
    got = k.saved()["inventory"][-1]
    same((got["name"], got["qty"], got["packs"], got["notes"]), ("Oat milk eggs", 5, [{"size": 2, "count": 1}, {"size": 3, "count": 1}], "From the market"))
    # Saved, so it doesn't come back, even if the app is closed without warning.
    start_over(page, warned=False)
    same(page.evaluate("anythingOpen()"), False)
    # A meal being edited.
    page.evaluate("editPrep('p1')")
    page.fill("#p_notes", "Extra mild")
    page = start_over(page)
    page.click("#sheet .btn.primary")
    settle(page)
    same((k.item("prepped", "p1")["notes"], len(k.saved()["prepped"])), ("Extra mild", 2))
    # A recipe, with an added section, a substitute, a range and a second source.
    page.evaluate("editRecipe('r1'); addSection(); addAlt(0,1); addSrc()")
    page.fill("#pn_0_0_0_0", "2")
    page.fill("#pn_1_0_0_0", "4")
    page.fill(".sec:nth-child(2) .altname", "Yogurt")
    page.locator(".sec").nth(1).locator(".sectitle").fill("Topping")
    page.locator(".src-in").nth(1).fill("Grandma")
    page.fill("#r_instr", "Rinse.\nBoil.")
    page.evaluate("rDraft.sections[0].items[0].optional=true; secRerender()")
    want = page.evaluate("[sheetState(), JSON.stringify(rDraft.sections)]")
    page = start_over(page)
    page = start_over(page)                      # twice in a row
    same(page.evaluate("[sheetState(), JSON.stringify(rDraft.sections)]"), want)
    page.click("#sheet .btn.primary >> text=Save")
    settle(page)
    got = k.item("recipes", "r1")
    same((got["instructions"], got["sources"], got["sections"][1]["title"], got["sections"][1]["items"][0]["alts"][0]["parts"][0]["name"], got["sections"][0]["items"][0]["optional"], len(k.saved()["recipes"])),
         ("Rinse.\nBoil.", ["https://example.com/cumin-rice", "Grandma"], "Topping", "Yogurt", True, 4))
    # "I made this".
    page.evaluate("openCook('r3'); cookAdj(0,0,1)")
    page.fill("#ck_serv", "7")
    want = page.evaluate(boxes)
    page = start_over(page)
    same(page.evaluate(boxes), want)
    page.click("text=Done")
    settle(page)
    same((k.saved()["prepped"][-1]["name"], k.saved()["prepped"][-1]["servings"], k.item("inventory", "i7")["qty"]), ("Chickpea stew", 7, 0))
    # Its item was deleted while the app was closed.
    page.evaluate("editPrep('p2')")
    page.fill("#p_name", "Kept soup")
    page.evaluate(LEAVE)
    page.evaluate("DB.prepped=DB.prepped.filter(x=>x.id!=='p2'); save()")
    settle(page)
    start_over(page)
    page.click("#sheet .btn.primary")
    settle(page)
    assert "Kept soup" in [x["name"] for x in k.saved()["prepped"]]


@test
def timers_come_back(k):
    device = k.device(PHONE)
    page = k.window(device)
    page.evaluate("startTimer(600,'10 minutes')")
    page = start_over(page, 2)
    assert 590 <= page.evaluate("TMR.remain") <= 598, page.evaluate("TMR.remain")      # it kept counting
    assert "10 minutes" in page.inner_text("#timerBar.show") and page.evaluate("!!TMR.iv")
    page.click("#tpause")
    left = page.evaluate("TMR.remain")
    page = start_over(page, 2)
    same(page.evaluate("[TMR.remain, TMR.paused]"), [left, True])
    same(page.inner_text("#tpause"), "Resume")
    page.click("#tpause")
    page.wait_for_timeout(1300)
    assert page.evaluate("TMR.remain") < left
    page.click("#tstop")
    start_over(page, warned=False)                          # stopped, so it doesn't come back
    same(page.locator("#timerBar.show").count(), 0)
    page.evaluate("startTimer(2,'2 seconds')")
    page = start_over(page, 2)
    assert "Time’s up!" in page.inner_text("#timerBar.done")


@test
def closing_the_app_starts_on_prepped(k):
    fresh = "[TAB, search.recipes, anythingOpen(), scrollY, !!TMR.total]"
    for size in (PC, PHONE):
        device = k.device(size)
        page = k.window(device)
        page.click("[data-tab=recipes]")
        page.evaluate("search.recipes='stew'; render(); startTimer(600,'10 minutes'); editPrep('p1')")
        page.fill("#p_notes", "Half typed")
        page.evaluate(LEAVE)
        page.close()
        page = k.window(device)
        same(page.evaluate(fresh), ["prepped", "", False, 0, False])
        start_over(page)                                    # and nothing old turns up later
        same(page.evaluate(fresh), ["prepped", "", False, 0, False])
        # A copy saved before the app had ids counts as closed too.
        page.close()
        page = device.new_page()
        page.add_init_script("localStorage.setItem('minkitchen-place',JSON.stringify({at:Date.now(),tab:'restock'}))")
        page.goto(URL)
        page.wait_for_selector("#nav button")
        same(page.evaluate("TAB"), "prepped")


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
    same(page.evaluate("[anythingOpen(), !!history.state.layer]"), [False, False])
    page.evaluate("openRecipe('r1')")
    page.evaluate("editRecipe('r1')")
    page.evaluate("history.back()")
    page.wait_for_timeout(300)
    same(page.evaluate("[anythingOpen(), !!history.state.layer, location.href===%s]" % json.dumps(k.url)), [False, False, True])
    page.click("#menuBtn")
    page.evaluate("history.back()")
    page.wait_for_timeout(200)
    same(page.locator("#menu.show").count(), 0)
    page.evaluate("openRecipe('r1'); closeSheet(); openRecipe('r2')")          # closed and opened at once
    page.wait_for_timeout(300)
    same(page.evaluate("[anythingOpen(), !!history.state.layer]"), [True, True])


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
    with open(os.path.join(github.SITE, "Food.svg"), encoding="utf-8") as f:
        svg = f.read()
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
    for width, count in ((1198, 5), (850, 5), (850, 4), (799, 5), (412, 5)):     # the last card still scrolls clear of the Add button and the tabs
        page.set_viewport_size({"width": width, "height": 500})
        page.evaluate("n=>{ DB.prepped=DB.prepped.slice(0,n); render(); scrollTo(0,99999); }", count)
        card, add = page.locator(".meal").last.bounding_box(), page.locator("#fab").bounding_box()
        clear = card["y"] + card["height"] <= add["y"] or card["y"] >= add["y"] + add["height"]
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


LID = "s => getComputedStyle(document.querySelector(s+' .lid')).fill"


@test
def jars_open_their_details(k):
    for size in (PC, PHONE):
        device = k.device(size)
        page = k.window(device)
        page.click("[data-tab=inventory]")
        jar = page.locator(".item >> nth=1")
        name = jar.locator(".nm").inner_text()
        color = page.evaluate(LID, ".item:nth-child(2)")
        jar.focus()
        page.keyboard.press("Enter")                        # the keyboard opens it too
        same((page.inner_text("#sheet h3"), page.evaluate(LID, "#sheet")), (name, color))
        page.reload()                                       # and it's still open after Android closes the app
        page.wait_for_selector("#sheet h3 >> visible=true")
        same(page.inner_text("#sheet h3"), name)
        page.evaluate("history.back()")
        page.wait_for_timeout(300)
        same(page.evaluate("[anythingOpen(), TAB]"), [False, "inventory"])
        jar.click()
        page.click("#sheet >> text=Edit")
        same(page.input_value("#i_name"), name)
        page.click("#sheet >> text=Cancel")
    page.evaluate("openItem('i2')")
    page.click("#sheet >> text=Used it all")
    settle(page)
    same((k.item("inventory", "i2")["qty"], page.evaluate("anythingOpen()")), (0, False))
    page.evaluate("openItem('i2')")
    page.click("#sheet >> text=Delete")
    page.click("#confirm >> text=Delete >> nth=-1")
    settle(page)
    same((k.item("inventory", "i2"), page.evaluate("anythingOpen()")), (None, False))


@test
def jars_and_books_sit_on_whole_shelves(k):
    page = k.open()
    page.evaluate("""() => { DB.inventory=Array.from({length:23},(_,n)=>({...DB.inventory[0],id:'j'+n,name:'Jar '+n,qty:n%5,startQty:4}));
        DB.recipes=Array.from({length:11},(_,n)=>({...DB.recipes[0],id:'b'+n,name:'Book '+n})); }""")
    for width in (320, 412, 600, 799, 800, 950, 1198):
        page.set_viewport_size({"width": width, "height": 900})
        for tab, card in (("inventory", ".item"), ("recipes", ".recipe")):
            page.click("[data-tab=%s]" % tab)
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), "%s scrolls sideways at %s" % (tab, width)
            rows = page.evaluate("""card => { const rows={}; document.querySelectorAll(card).forEach(c=>(rows[Math.round(c.getBoundingClientRect().top)]??=[]).push([...c.classList].find(x=>/^lid\\d/.test(x)))); return Object.values(rows); }""", card)
            assert all(a != b for row in rows for a, b in zip(row, row[1:])), "%s at %s: two of one color side by side" % (tab, width)
    full, empty = page.evaluate("[jarArt({name:'Salt',qty:4,startQty:4}), jarArt({name:'Salt',qty:0,startQty:4})].map(x=>x.includes('filling'))")
    same((full, empty), (True, False))


@test
def dishes_never_reach_the_title(k):
    page = k.open()
    seen = set()
    for tab in ("prepped", "inventory", "recipes", "restock"):
        page.click('#nav button[data-tab="%s"]' % tab)
        for width in (320, 360, 412, 600, 700, 799, 800, 1000, 1400):
            page.set_viewport_size({"width": width, "height": 900})
            r = page.evaluate("""() => {
                const box = e => e.getBoundingClientRect(), head = document.querySelector('.viewhead');
                const shown = [...head.querySelectorAll('.dishes svg')].filter(e => box(e).width), n = head.querySelector('.count');
                const words = document.createRange(); words.selectNodeContents(n);
                return {shown: shown.map(e => e.getAttribute('class')), gap: shown[0] ? box(shown[0]).left - words.getBoundingClientRect().right : null,
                        past: shown[0] ? box(shown[0]).right - box(head).right : 0, stand: shown[0] ? box(shown[0]).bottom - box(head).bottom : 0,
                        top: shown[0] ? box(shown[0]).top - box(document.querySelector('header')).bottom : 0,
                        sideways: document.documentElement.scrollWidth - innerWidth}}""")
            where = "%s at %d: %s" % (tab, width, r)
            assert len(r["shown"]) <= 1 and r["sideways"] <= 0 and r["past"] <= 0.5 and 0 <= r["stand"] <= 1 and r["top"] >= 0, where
            assert r["gap"] is None or r["gap"] >= 6, where
            assert width < 1000 or r["shown"] == ["all"], where
            seen.update(r["shown"])
    assert seen == {"all", "few"}, seen


@test
def buttons_that_would_do_nothing(k):
    page = k.open(PHONE)
    page.evaluate("DB.inventory.push({id:'e0',name:'Empty jar',qty:0,startQty:2,unit:'jar',category:'',location:'Freezer'}); TAB='inventory'; render()")
    page.click("text=Empty jar")
    assert page.locator("#sheet >> text=Edit").count() == 1 and page.locator("#sheet >> text=Used it all").count() == 0, "an empty item can be used up again"
    same(page.locator("#sheet .filling").count(), 0)
    page.evaluate("DB.recipes[0].servings=1; openRecipe('r1')")
    assert page.locator("#sheet .stepper button >> nth=0").is_disabled(), "servings can go below 1"


@test
def restock_headings_have_room(k):
    page = k.open(PHONE)
    page.evaluate("DB.inventory.push({id:'s0',name:'Leek',qty:1,startQty:1,unit:'each',category:'',location:'Fridge',bestBy:today()}); TAB='restock'; render()")
    gap = page.evaluate("()=>{ const [a,b]=document.querySelectorAll('.cols>div'); return b.querySelector('.group-h').getBoundingClientRect().top-a.getBoundingClientRect().bottom; }")
    assert gap > 15, "the Restock heading touches the list above it: %s px" % gap


@test
def the_name_goes_to_the_first_tab(k):
    for size in (PC, PHONE):
        page = k.open(size)
        for tab in ("inventory", "recipes", "restock"):
            page.click("[data-tab=%s]" % tab)
            page.evaluate("document.body.style.minHeight='3000px'; window.scrollTo(0,500)")
            page.click("#homeBtn")
            same(page.evaluate("[TAB, document.querySelector('#nav [aria-current]').dataset.tab, scrollY]"), ["prepped", "prepped", 0])
        page.click("[data-tab=recipes]")
        page.click("#menuBtn")
        page.click("#homeBtn")
        page.wait_for_timeout(200)
        same(page.evaluate("[TAB, isOpen('#menu'), !!history.state.layer]"), ["prepped", False, False])
        page.click("[data-tab=recipes]")
        page.focus("#homeBtn")
        page.keyboard.press("Enter")
        same(page.evaluate("TAB"), "prepped")
        assert page.locator("#homeBtn").bounding_box()["width"] < 200, "the empty bar beside the name can be clicked too"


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
def backup_reminder_comes_once_a_month(k):
    def last(date):
        k.edit(lambda d: d.update(lastBackup=date) if date else d.pop("lastBackup", None))
    last(github.day(-29))
    page = k.open()
    same(page.locator(".backup").count(), 0)
    last(github.day(-30))
    pc, phone = k.open(), k.open(PHONE)
    assert "The last one was on" in pc.inner_text(".backup")
    pc.click("[data-tab=inventory]")
    same(pc.locator(".backup").count(), 0)          # only on the first tab
    pc.click("[data-tab=prepped]")
    with pc.expect_download() as download:
        pc.click(".backup button")
    settle(pc)
    same(download.value.suggested_filename, "MinKitchen Backup %s.json" % github.day(0))
    same((pc.locator(".backup").count(), k.saved()["lastBackup"]), (0, github.day(0)))
    with open(download.value.path(), encoding="utf-8") as f:
        same(json.load(f), k.saved())               # the file is the whole kitchen
    phone.evaluate("window.dispatchEvent(new Event('focus'))")
    until(phone, "!$('.backup')")                   # and the phone stops asking too
    # Never backed up: it asks, but not with nothing to back up. The menu's export counts as well.
    last(None)
    page = k.open(PHONE)
    assert "one file with all your food" in page.inner_text(".backup")
    with page.expect_download():
        page.click("#menuBtn")
        page.click("text=Export my data (.json)")
    same(page.locator(".backup").count(), 0)
    page.evaluate("DB={prepped:[],inventory:[],recipes:[]}; render()")
    same(page.locator(".backup").count(), 0)


@test
def a_backup_date_survives_merging_and_importing(k):
    k.edit(lambda d: d.update(lastBackup=github.day(-40)))
    a, b = k.open(), k.open(PHONE)
    b.evaluate("usedUp('i1')")
    settle(b)
    with a.expect_download():
        a.click(".backup button")                   # saves on top of the phone's newer version
    settle(a)
    same((k.saved()["lastBackup"], k.item("inventory", "i1")["qty"]), (github.day(0), 0))
    b.evaluate("DB.inventory[1].notes='x'; save()") # and the phone's older date doesn't come back
    settle(b)
    same((k.saved()["lastBackup"], k.saved()["inventory"][1]["notes"]), (github.day(0), "x"))
    old = dict(github.kitchen(), lastBackup=github.day(-90))
    a.set_input_files("#fileInput", {"name": "minkitchen-data-2026-12-01.json", "mimeType": "application/json", "buffer": json.dumps(old).encode()})
    a.click("#cfyes")
    settle(a)
    same((k.saved()["lastBackup"], k.item("inventory", "i1")["qty"]), (github.day(0), 5))


@test
def backup_reminder_fits(k):
    k.edit(lambda d: d.update(lastBackup="2025-09-30"))
    for width in (320, 360, 412, 600, 800, 1100):
        page = k.open({"width": width, "height": 800})
        page.wait_for_selector(".backup")
        assert page.evaluate("document.documentElement.scrollWidth<=document.documentElement.clientWidth"), "slides sideways at %d" % width
        assert page.evaluate("[...$('.backup').querySelectorAll('.nm,.btn')].every(e=>{ const r=document.createRange(); r.selectNodeContents(e); return r.getClientRects().length===1; })"), "wraps at %d" % width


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


def run(part):
    failed = 0
    folder = tempfile.mkdtemp()
    server = github.start(folder)
    only = sys.argv[1] if len(sys.argv) > 1 else ""
    with sync_playwright() as p:
        # Playwright hides scrollbars unless it's told not to.
        browser = p.chromium.launch(executable_path=CHROME, ignore_default_args=["--hide-scrollbars"], args=[
            "--no-proxy-server", "--ignore-certificate-errors",
            "--host-resolver-rules=MAP * 127.0.0.1:%d" % server.server_address[1]])
        for n, t in enumerate(t for t in TESTS if only in t.__name__):
            if n % AT_ONCE != part:
                continue
            k = Kitchen(browser, server.hub)
            try:
                t(k)
                assert not k.errors, "errors on the page: %s" % k.errors
                print("ok    ", t.__name__, flush=True)
            except Exception as e:
                failed += 1
                print("FAILED", t.__name__, "|", str(e).splitlines()[0] if str(e) else traceback.format_exc().splitlines()[-3].strip(), flush=True)
            finally:
                k.close()
        browser.close()
    shutil.rmtree(folder, ignore_errors=True)
    return failed


def main():
    if "TEST_PART" in os.environ:
        sys.exit(run(int(os.environ["TEST_PART"])))
    parts = [subprocess.Popen([sys.executable] + sys.argv, env=dict(os.environ, TEST_PART=str(n))) for n in range(AT_ONCE)]
    failed = sum(p.wait() for p in parts)
    print("\n%s" % ("All passed." if not failed else "%d failed." % failed))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()

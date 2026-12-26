"""Starts a throwaway copy of MinKitchen for the tests, with made-up food.

It copies MinKitchen.pyw into a temporary folder first, so the real kitchen_data.json
next to the app is never opened. "Run Tests.py" starts this file; you don't need to.

  python "Test Kitchen.py" <temporary folder> <port>
"""
import datetime
import importlib.util
import json
import os
import shutil
import sys
from importlib.machinery import SourceFileLoader

APP = os.environ.get("MINKITCHEN_APP") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "MinKitchen.pyw")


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


def main():
    folder, port = sys.argv[1], int(sys.argv[2])
    copy = os.path.join(folder, "MinKitchen.pyw")
    shutil.copy(APP, copy)
    with open(os.path.join(folder, "kitchen_data.json"), "w", encoding="utf-8") as f:
        json.dump(kitchen(), f)
    loader = SourceFileLoader("minkitchen", copy)
    spec = importlib.util.spec_from_loader("minkitchen", loader)
    app = importlib.util.module_from_spec(spec)
    loader.exec_module(app)
    app.PORT = app.PHONE_PORT = port      # the phone port is then taken, so it falls back to PORT
    app.FIRST_WINDOW_WAIT = app.CLOSE_AFTER = 10 ** 6
    app.open_app = lambda: None
    app.Pairing.code = "123456"
    # A request with this header is treated as coming from the phone, not this PC.
    real = app.Handler._from_this_pc
    app.Handler._from_this_pc = lambda self: not self.headers.get("X-Test-Phone") and real(self)
    app.main()


if __name__ == "__main__":
    main()

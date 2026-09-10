MINDY'S KITCHEN - quick start (Windows)
=======================================

Keep these files together in ONE folder:
  - Mindy's Kitchen.bat        (double-click this to open the app)
  - server.py                 (the local server; the launcher runs this)
  - index.html                (the app's page)
  - style.css                 (the app's styling)
  - app.js                    (the app's code)
  - kitchen_data.json         (your data - created automatically on first run)
  - kitchen_lookup_cache.json (nutrition/density lookups - created automatically)

START IT (on your PC)
  - Double-click  "Mindy's Kitchen"
  - A small window opens and stays open - that's the server; leave it running.
  - Your browser opens to the app automatically.

USE IT ON YOUR PHONE
  - The server window prints an address like  http://192.168.x.x:8765
  - Type that into your phone's browser (same WiFi).
  - Use "Add to Home Screen" for an app icon.

WHERE'S MY DATA?
  - It lives in a plain file, kitchen_data.json, in this folder - NOT in the browser.
  - Clearing your browser cache will not delete it.
  - Phone and PC share this one file, so they always match.
  - The app menu also has "Back up my data" to save an extra copy.
  - Updating the app will NOT touch your data: the server only creates
    kitchen_data.json if it doesn't already exist.

WHAT THE APP DOES FOR YOU
  - Sorts new ingredients into a Category AND a Location (Fridge/Freezer/Pantry)
    by name - you can change either.
  - Flags things Low on its own (about a quarter of what you bought left),
    so there are no alert numbers to set.
  - "Used it all" on any inventory item marks it out and drops it on Restock.
  - "I made this" on a recipe subtracts the ingredients from inventory and can
    log the meal to Prepped.
  - Recipes can have sections (Marinade, Sauce, etc.) and either/or ingredients
    (e.g. oil OR butter OR ghee) - you only need one of the options in stock.
  - Open a recipe and use "Scale to N servings" to rescale the amounts.

NEEDS: Python 3 from python.org (tick "Add Python to PATH" when installing).


NUTRITION & UNIT CONVERSIONS (automatic, online)
  The app looks up nutrition facts and densities for ingredients from the free
  USDA FoodData Central database, so volume<->weight conversions and per-serving
  nutrition work for any ingredient without setup. Each ingredient is fetched
  once and cached in kitchen_lookup_cache.json, then works offline after that.
  It works out of the box. For higher lookup limits, get a free key in seconds at
  https://fdc.nal.usda.gov/api-key-signup.html and paste it into server.py
  (the USDA_KEY line near the top). If a lookup ever fails, the app quietly falls
  back to its built-in estimates - nothing breaks.

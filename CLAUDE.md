# MinKitchen: project context

Mindy's kitchen app, used on her PC and Pixel 8. A static page on GitHub Pages, straight from `main`
(no build step). Until 2026-12-26 it was a Python program on her PC (last version: commit ab8ddba).

- `index.html`, `Kitchen.css`, `Kitchen.js`: the app. `Food.svg`: every food drawing. `QR Code.js`: third party, only loaded for "Set up phone".
- **This repo is public.** Kitchen data, keys and personal details never go in it.
- The kitchen is `kitchen_data.json` in the private repo `ydniM/MinKitchen-Data`, read and written through GitHub's contents
  API with a fine-grained key (Contents only, that repo only) in localStorage (`minkitchen-key`). Never change the file's format in a way that loses data.
- ydnim.github.io is shared with MinReader and MinTools, so localStorage names start with `minkitchen-`, the cache is
  `minkitchen`, and there are no outside scripts. The page's security policy only allows GitHub.
- **Saving:** a save names the version it started from, and GitHub refuses it if there's a newer one. `merge` then puts this
  window's changes on top, field by field. Anything it can't combine is shown in a message, never dropped silently.
- Unsaved changes also sit in localStorage (`minkitchen-waiting-<window>`) until GitHub has them. The next window picks up
  what a closed one left. A closing window hands its save to the service worker.
- **Backups** (M, 2027-01-02): Prepped shows a reminder when `lastBackup` in the kitchen's file is 30 days old or missing. Exporting the .json sets it, so a backup
  on one device quiets the other. `merge` and importing keep the newest date. The page can't tell whether the download was really kept.
- Right after a save GitHub can still answer with the version before it (`outdated`).
- Android closes the app after a while in the background, and it reloads itself for new versions. `savePlace` keeps the tab,
  searches, filters, scrolling, timer, and open recipe or half-filled form (`minkitchen-place`), but only while the app is open: after a full close it starts on
  Prepped (Mindy's rule, 2026-12-27). It's in sessionStorage for reloads, and in localStorage because Android can wipe the first. The localStorage copy only counts
  if its id is also in `history.state`, which comes back with a window Android closed and not after a full close (not confirmed on the Pixel yet). So every history step must carry `place`.
  A form is reopened the normal way and its boxes filled in order (`reopenForm`), so a new form needs a `form` in its `openSheet` call and a line there.
- Timers in a recipe's instructions are only for the PC. On Android the times are plain text, because a web app can't ring once Android
  closes it, and Google's Clock app can't be handed one: Chrome can't send SET_TIMER, and Clock refuses its own `clock-app://` address
  from a web page ("can't verify the app sending this request", tried on the Pixel 2026-12-27). Don't try again.
- **Look: "Pantry shelves with mixed lids"** (Mindy's pick, 2026-12-29). One plain pale blue page (M, 2027-01-02, in place of a pink to blue fade), one dark blue ink, white cards. Meals are tubs, inventory is
  jars, recipes are books, and restock is torn receipts. Lids and spines take turns in pink, mint, peach, and blue (`lid` in Kitchen.js). A jar is as full as what's left (`jarArt`, `tubArt`).
  Red is only for expired and missing. Rejected: yellow wallpaper, patterns, quirky fonts, colored book covers, and one color for everything (mint).
  Sansita is only for the app name and titles, Hanken Grotesk for the rest.
- Every tab's title stands on a shelf with dishes (M's pick, 2027-01-02). `viewHead` builds it, and the drawings are in index.html. They're shaded like the food: a darker right side, no
  highlights. When the title leaves too little room, only the plant and mugs stay, or nothing.
- The name at the top goes to the first tab (M, 2027-01-02).
- `Food.svg`: outlines are `currentColor` and fills come from a few soft tints, so a new drawing should use those. A food whose picture is a jar needs a `spoonjar` twin for its label.
- Each jar and book draws its shelf far past its right side and the list cuts it off, so shelves reach across with any number in a row.
- Icon: a pantry jar with a carrot label. The one in index.html switches to a plain jar at 16 px. `Icon-Maskable.png` fills the square for Android.
  Installed apps only notice a new icon when its address changes (Chrome 144), so raise `?v=` in Manifest.json with every icon change.
- Amounts on screen go through `amountStr` or `tidyAmount` ("3 cans"), but the file keeps the plain unit ("can").
- Drawing a list or form again replaces its buttons, so `focusMark` puts the keyboard back, and the timer only changes its clock between ticks (new buttons swallowed clicks).
- Scrollbars are the browser's own, styled in CSS: 8px wide to look at and 14px to grab, like in every Min app, in the lids' pink. Never script them.
- Tests: `python "Tests/Run Tests.py"`. They use a stand-in for GitHub at the real addresses, with made-up food. Never test on the real kitchen. Add a check for every fix.

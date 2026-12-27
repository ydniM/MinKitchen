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
- Right after a save GitHub can still answer with the version before it (`outdated`).
- Android closes the app after a while in the background, and it reloads itself for new versions. `savePlace` keeps the tab, and for
  12 hours the searches, filters, scrolling, timer, and open recipe or half-filled form (`minkitchen-place`): in sessionStorage for reloads, and on touch screens
  also in localStorage, because the phone can start it from scratch. A new PC window starts on Prepped.
  A form is reopened the normal way and its boxes filled in order (`reopenForm`), so a new form needs a `form` in its `openSheet` call and a line there.
- Timers in a recipe's instructions: on Android they're links that start a timer in Google's Clock app (`clockLink`), because a web app can't ring
  once Android closes it. Chrome only opens apps that allow it: the normal SET_TIMER action doesn't, but the Clock app's own `clock-app://` address does.
  It's undocumented, so an update to the Clock app could break it. On the PC MinKitchen runs the timer itself.
- Scrollbars are the browser's own, styled in CSS. Never script them.
- Tests: `python "Tests/Run Tests.py"`. They use a stand-in for GitHub at the real addresses, with made-up food. Never test on the real kitchen. Add a check for every fix.

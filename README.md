# MinKitchen

## Setup

1. Install Python 3 from python.org. In the installer, tick **Add Python to PATH**.
2. Put the files in a folder, like `Documents\Miscellaneous\Projects\MinKitchen`.
3. Double-click `MinKitchen.pyw`. The first time, it also adds itself to the Start menu.

**Matching title bar:** with MinKitchen open, go to `http://localhost:8791` in a normal Chrome tab and click the install icon at the right end of the address bar. Chrome adds a second MinKitchen to the Start menu, in the **Chrome Apps** folder. That one doesn't start the program, so delete it: press **Windows key + R**, type `shell:programs`, press Enter, and open **Chrome Apps**.

**Phone:** with MinKitchen open on the PC, go to the menu, **About & sync**. Type the address shown into the phone's browser, then enter the code shown there (only needed once per phone). If Windows asks about the firewall, allow Python on private networks.

**Install on the phone (own window, no address bar):** in Chrome, go to `chrome://flags`, find **Insecure origins treated as secure**, enter the address (like `http://192.168.1.11`), set it to **Enabled**, and tap **Relaunch**. Then open the address, tap **⋮**, **Add to home screen**, **Install**. If the PC's address ever changes, update the flag.

Data is in `kitchen_data.json`. `MinKitchen Phone Key.txt` remembers paired phones; delete it to unpair them all.

## Updating

1. On GitHub, click **Code**, then **Download ZIP**, and unzip it.
2. Copy the files over the old ones. `kitchen_data.json` isn't in the ZIP, so your data is safe.
3. Right-click inside the MinKitchen folder, choose **Open in Terminal**, and run `Get-ChildItem -Recurse | Unblock-File` (Smart App Control blocks downloaded files until they're unblocked).

If the folder moved, double-click `MinKitchen.pyw` in its new place once to fix the Start menu.

## Removing

1. Close MinKitchen. Press **Windows key + R**, type `shell:programs`, press Enter, and delete the **MinKitchen** shortcut.
2. Back up `kitchen_data.json` if you want it, then delete the folder.

## Credits

Food drawings by [OpenMoji](https://openmoji.org), [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Some were recolored or added to match.

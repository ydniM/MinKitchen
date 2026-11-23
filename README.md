# Mindy's Kitchen

Keeps track of prepped food, kitchen inventory and recipes. It runs on the PC, and a phone on the same WiFi can open it too.

## Setup

1. Install Python 3 from python.org if it isn't installed already. In the installer, tick **Add Python to PATH**.
2. Put the files in a folder, like `Documents\Miscellaneous\Projects\Mindy's Kitchen`.
3. Double-click `Make Shortcut.bat` to add Mindy's Kitchen to the Start menu.
4. Open Mindy's Kitchen from the Start menu. It opens in its own Chrome window.

When you close the window, Mindy's Kitchen stops by itself a few seconds later. If the PC sleeps or your phone locks with the app open, it keeps running so the app can pick up where it left off.

To open it on your phone, keep it open on the PC, then open the menu (the three dots) and click **About & sync**. Type the address shown there into your phone's browser. If Windows asks whether to let Python through the firewall, allow it on private networks, or the phone won't be able to connect.

Everything you enter is saved in `kitchen_data.json`, in the same folder as the app.

## Updating

Download the repo as a ZIP (green **Code** button, then **Download ZIP**) and copy the files into the Mindy's Kitchen folder, replacing the old ones. Your `kitchen_data.json` isn't part of the repo, so updating doesn't touch it.

If you moved the folder, run `Make Shortcut.bat` again.

## Removing

1. Close Mindy's Kitchen.
2. Press **Windows key + R**, type `shell:programs`, and press Enter. Delete the **Mindy's Kitchen** shortcut in the folder that opens.
3. If you want to keep your data, copy `kitchen_data.json` somewhere else. Then delete the Mindy's Kitchen folder.

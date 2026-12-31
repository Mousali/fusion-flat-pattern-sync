# Fusion Flat Pattern Sync

A free Windows add-in for Autodesk Fusion. Activate a sheet metal milling setup in **Manufacture** and Fusion shows its flat pattern, turns the setup’s Z axis upright and settles into an isometric view.

[Download ZIP](https://github.com/Mousali/fusion-flat-pattern-sync/archive/refs/heads/main.zip) · [Installation](#installation) · [MIT License](LICENSE)

## Why this exists

When you program several folded panels in one design, each flat pattern can have a different machining orientation. Switching setups can leave you looking at the wrong sheet or the underside of the part.

Fusion normally offers [Synchronize active setup](https://help.autodesk.com/cloudhelp/ENU/Fusion-CAM/files/MFG-SYNC-VIEWS-WITH-SETUP.htm). [Autodesk documents a limitation](https://www.autodesk.com/support/technical/article/caas/sfdcarticles/sfdcarticles/Synchronize-Active-Setup-is-not-shown-in-the-navigation-bar-at-the-bottom-of-the-screen-in-Fusion-manufacture.html) that hides this control in designs containing flat patterns or manufacturing models. Flat Pattern Sync handles the sheet metal case. It uses the active setup’s work coordinate system (WCS), so the blue Z arrow points up even if the design ViewCube shows **Bottom**.

## Installation

You need Autodesk Fusion for Windows. Fusion supplies Python and all required modules.

1. [Download the ZIP](https://github.com/Mousali/fusion-flat-pattern-sync/archive/refs/heads/main.zip) and extract it.
2. Move the inner **FlatPatternSync** folder to a permanent location, such as `Documents\Fusion Add-Ins\FlatPatternSync`. Keep these two files together.

   ```text
   FlatPatternSync/
   ├── FlatPatternSync.manifest
   └── FlatPatternSync.py
   ```

3. In Fusion, open **Utilities → Add-Ins → Scripts and Add-Ins**.
4. Click **+** and choose **Script or add-in from device**. Select the **FlatPatternSync** folder containing the two files above. The outer folder also contains this README and is one level too high.
5. Select **FlatPatternSync**, click **Run**, and enable **Run on Startup** if you want it to start with Fusion.

Fusion links to that folder. Keep it in place after installation. See [Autodesk’s guide to linking an add-in](https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/WritingDebugging_UM.htm) for the dialog and startup controls.

## Try it

1. In **Manufacture**, open a design with two milling setups. Each setup should use one flat pattern as its **Model**.
2. Expand **Setups** in the Browser. Click the small **activation circle** at the right of a setup row. Highlighting the name alone may leave the previous setup active.
3. Activate the other setup. The visible sheet should change and the camera should frame it with Z up. You can pan or orbit manually after the move.

No document IDs, component names or setup numbers need to be entered. The add-in runs in the background without a toolbar button.

## What changes

- **Visibility** — Shows the active flat pattern and hides the other flat patterns used by supported setups in the same document. Shared patterns stay visible when switching between setups that use the same sheet. The last visibility state remains when you stop the add-in.
- **Camera** — If Z is tilted or upside down, the camera turns around the setup Y axis first. After a brief pause it pans, rotates and zooms to a Z-up orthographic isometric view. If Z is already up it goes straight to the final move.
- **Framing** — For fixed box stock with the WCS origin at the lower corner from which X, Y and Z increase (Fusion API value `bottom 1`), the view fits the stock. Other origins and stock modes use the flat pattern bounds. Oversized stock or fixtures may extend outside the view.

The add-in changes the view and flat pattern visibility only. It does not edit geometry, WCS settings, machining operations or toolpaths. It does not post code, save designs or send data over the network.

## Compatibility and troubleshooting

- Tested in Autodesk Fusion for Windows with single-flat-pattern milling setups. Setups containing ordinary solids, several models or other operation types are skipped. Other objects can remain visible.
- **Nothing moves** — Check that the add-in is running, finish any open command, and activate another supported setup. Confirm that the setup uses a flat pattern occurrence. A temporarily unfolded body is a different model type.
- **The view jumps twice** — Stop any other add-in that controls the setup camera. Use only one view synchronizer at a time.
- **Adjust the speed** — Stop the add-in and edit `TURN_SECONDS`, `UPRIGHT_HOLD` or `FINISH_SECONDS` near the top of [FlatPatternSync.py](FlatPatternSync/FlatPatternSync.py). Run it again. A 180° turn targets 4 seconds, followed by a 0.22-second pause and about 2.25 seconds for a 90° final move. Slow redraws can extend those times.
- **Update or remove** — Stop the add-in in **Scripts and Add-Ins**. To update, replace both files in the linked folder and click **Run**. To remove, clear **Run on Startup** and unlink the entry.

## Development

Run `python -m unittest discover -s tests` from the repository root. The tests use a small stand-in for the Fusion API. Check actual camera movement and visibility in Fusion using the steps above.

## License

Free for personal and commercial use under the [MIT License](LICENSE). Keep the copyright and license notice when distributing copies or substantial portions of the code.

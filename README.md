# QReplace — QGIS "Find & Replace" plugin

A "find and replace" tool for vector layer attribute fields, spreadsheet
(Excel/OpenOffice Calc) style. Not to be confused with the existing
"Field find/replace" plugin in the QGIS repository (right-click in the
attribute table + the field calculator's `regex_replace`): QReplace works
instead from the toolbar/Vector menu/Ctrl+F, with a step-by-step "Find
Next" preview in addition to "Replace All".

## How it works

- **Icon in the attribute table's toolbar**: every time you open a layer's
  attribute table, the plugin automatically adds a "Find & Replace" button
  to its toolbar (next to the standard QGIS ones: editing, field
  calculator, etc.). Clicking it opens the window with the **layer of that
  table already preselected** (and, if QGIS can determine it, the
  field/column your cursor is on too).
- **Ctrl+F with the attribute table open and active**: same result as the
  button above, from the keyboard.
- **Ctrl+F (or the icon in the QGIS toolbar / Vector menu) with no
  attribute table active**: if you have an **active layer** in the Layers
  panel, that one is automatically preselected; otherwise it opens empty,
  with dropdowns to choose the **layer** and **field** to work on.
- **Automatic attribute table opening**: as soon as you press "Find Next",
  "Replace" or "Replace All", the plugin opens (or brings to the front) the
  selected layer's attribute table, so you immediately see the values and
  the highlighted row as you work.

In the window you can set:
- **Match case**: case-sensitive search.
- **Whole word**: won't match substrings (e.g. "Via" won't match "Viale").
- **Regular expression**: the "Find" field is treated as a Python regex; in
  this case the "Replace with" field supports backreferences (`\1`, etc.).
- **Selected features only**: restricts the search to features currently
  selected on the layer.

Buttons:
- **Find Next**: steps through matches one at a time, selecting and
  highlighting the feature on the map.
- **Replace**: replaces the current match and moves to the next one.
- **Replace All**: replaces every occurrence in one go.

The plugin **never enables editing silently**: in the window you always
see, clearly, whether the selected layer is in edit mode or not (green ✓ /
orange ⚠ label right under the dropdowns). If you try to use "Replace" or
"Replace All" on a layer that isn't in edit mode, you'll be asked to
confirm explicitly before it's enabled — you can cancel the operation if
you'd rather do it manually. Changes stay in the editing buffer: remember
to **save the edits** on the layer as you normally would in QGIS.

## Installation

1. Zip the `qreplace` folder (if it isn't already).
2. In QGIS: **Plugins → Manage and Install Plugins → Install from ZIP**,
   pick the zip and install.
3. Alternatively, copy the `qreplace` folder into your QGIS profile's
   plugins folder, typically:
   `~/.local/share/QGIS/QGIS3/profiles/default/python/plugins/` (Linux/Mac)
   or `%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\` (Windows).
4. Restart QGIS (or reload plugins) and enable "QReplace" from the Plugin
   Manager.

## If Ctrl+F doesn't respond because of a conflict with another command

QGIS warns in the message bar if Ctrl+F is assigned to another
command/plugin at the same time. To find and resolve the conflict:

1. **Settings → Keyboard Shortcuts** (Configure Shortcuts).
2. Search for "Find & Replace" in the search box: that's our action.
3. Select it and click "Change Shortcut", then press Ctrl+F again: if
   another command already owns it, QGIS will tell you explicitly which
   command that is (this is the fastest way to find out *who* is using
   Ctrl+F).
4. From there you can choose to free up Ctrl+F on the other command, or
   assign QReplace a different combination (e.g. Ctrl+Alt+F) from the same
   window.

In the meantime, the button in the attribute table's toolbar and the entry
in the Vector menu work regardless of Ctrl+F.

## Diagnostics if the button doesn't show up in the toolbar

This part relies on QGIS internal structure that isn't guaranteed as a
stable public API, so it may not behave identically on every version. The
plugin writes diagnostic messages to QGIS's **Log Messages** panel
(**View → Panels → Log Messages**, "QReplace" tab) every time you open an
attribute table:

- if *no* message appears when the table opens → the Show event isn't
  being intercepted, or no `QgsDualView` is found inside it (a different
  structure than expected);
- if "No QToolBar found while walking up the parents..." appears → the
  container widget exists but doesn't have its own `QToolBar` in that
  hierarchy (the most likely concrete cause);
- if "button successfully injected..." appears but you still don't see
  it → it was probably added to the wrong or a hidden toolbar.

Send me the content of those messages (the lines tagged "QReplace" are
enough) and we can find the real cause from there instead of continuing to
guess. In the meantime, **Ctrl+F and the Vector menu remain the reliable
way** to use the tool, independent of how the toolbar injection goes.

## Technical note on attribute table detection

QGIS's attribute table window (`QgsAttributeTableDialog`) is a class
**internal to the QGIS application** and is not exposed to the Python
bindings: that's why the plugin never tries to import it or do
`isinstance` checks against it. Instead it hooks into `QgsDualView`, the
widget that actually renders the table/form and is public and documented:
it looks for this widget inside the active window (or, for "docked"
tables, among all visible widgets of the main window) and works its way
back to the layer and field from there. Detecting the **current
field/column** remains "best effort" either way: if it isn't determined
automatically, just pick it manually from the "Field" dropdown — the
layer, at least, will already be the right one.

## Technical note on the button in the attribute table's toolbar

For the same reason as above, the button isn't injected by looking for
`QgsAttributeTableDialog`, but by intercepting the opening of every
`QDialog` that contains a `QgsDualView` (application-wide Show event), and
walking up from the `QgsDualView`'s parents until a container with its own
toolbar is found. If, for some reason (e.g. a "docked" table with a
different internal structure), no toolbar of its own is found before
reaching the QGIS main window, the plugin skips the injection for that
window rather than risk altering QGIS's general toolbars: in that case
Ctrl+F or the Vector menu are still available.

Tested for QGIS ≥ 3.28, compatible with both PyQt5-based and PyQt6-based
(Qt6) builds.

## License

This plugin is free software, licensed under the GNU General Public
License v2.0 or later (GPL-2.0-or-later). See the [LICENSE](LICENSE) file
for the full text.

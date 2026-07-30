# -*- coding: utf-8 -*-
#
# Copyright (C) 2026 Andrea Mocco - Vertical Srl
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License along
# with this program; if not, see <https://www.gnu.org/licenses/>.

import os

from qgis.PyQt.QtCore import Qt, QObject, QEvent
from qgis.PyQt.QtGui import QIcon, QKeySequence
from qgis.PyQt.QtWidgets import QAction, QApplication, QToolBar, QDialog

# NB: QgsAttributeTableDialog lives in src/app (the QGIS application itself),
# not in src/gui: it is NOT exposed to the Python bindings. That's why we
# never use it here. Instead we hook into QgsDualView, the widget that
# actually renders the table/form, which is public and documented (qgis.gui).
from qgis.gui import QgsDualView
from qgis.core import QgsMessageLog, Qgis, QgsVectorLayer

from .find_replace_dialog import FindReplaceDialog

# On PyQt6/Qt6 many enums are "scoped" (e.g. Qt.ShortcutContext.ApplicationShortcut
# instead of Qt.ApplicationShortcut, QEvent.Type.Show instead of QEvent.Show).
# Here we try the scoped form (Qt6) first and fall back to the unscoped one
# (Qt5) if it isn't available, so the plugin works on both versions.
try:
    _SHORTCUT_CONTEXT_APPLICATION = Qt.ShortcutContext.ApplicationShortcut
except AttributeError:
    _SHORTCUT_CONTEXT_APPLICATION = Qt.ApplicationShortcut

try:
    _EVENT_TYPE_SHOW = QEvent.Type.Show
except AttributeError:
    _EVENT_TYPE_SHOW = QEvent.Show

# QGIS's own enums (not just Qt's) have also been "scoped" from a certain
# version onward: same safe-guard treatment.
try:
    _MSG_INFO = Qgis.MessageLevel.Info
    _MSG_WARNING = Qgis.MessageLevel.Warning
except AttributeError:
    _MSG_INFO = Qgis.Info
    _MSG_WARNING = Qgis.Warning

_LOG_TAG = "QReplace"

# Property used to mark the container (window/dock) where we've already
# injected the button, so we don't add it twice.
_INJECTED_PROP = "qreplace_button_injected"


class _AttributeTableWatcher(QObject):
    """Application-wide event filter: intercepts the opening (Show event)
    of any window/dock that contains an attribute table (QgsDualView) and
    injects the "Find & Replace" button into it."""

    def __init__(self, plugin):
        super().__init__()
        self._plugin = plugin

    def eventFilter(self, obj, event):
        if event.type() == _EVENT_TYPE_SHOW and isinstance(obj, QDialog):
            dual_view = obj.findChild(QgsDualView)
            if dual_view is not None:
                QgsMessageLog.logMessage(
                    f"Detected a QgsDualView inside a window of type "
                    f"'{type(obj).__name__}' (objectName='{obj.objectName()}').",
                    _LOG_TAG, _MSG_INFO,
                )
                self._plugin._inject_table_button(dual_view)
        return False


class FindReplacePlugin:
    """QGIS plugin: Find & Replace for vector layer attribute fields."""

    MENU_NAME = "&QReplace"

    def __init__(self, iface):
        self.iface = iface
        self.plugin_dir = os.path.dirname(__file__)
        self.action = None
        self.dialog = None  # kept alive: the window is non-modal
        self._icon = None
        self._watcher = None

    # ------------------------------------------------------------------ GUI

    def initGui(self):
        icon_path = os.path.join(self.plugin_dir, "icon.png")
        self._icon = QIcon(icon_path) if os.path.exists(icon_path) else QIcon()

        # Shortcut assigned directly to the QAction (not a separate
        # QShortcut): this way it's visible and reassignable from
        # Settings -> Keyboard Shortcuts, and QGIS itself warns you if it's
        # already used by another command when you try to reassign it.
        # Qt.ApplicationShortcut makes it fire even when the focus is on a
        # secondary window such as the attribute table.
        self.action = QAction(self._icon, "Find && Replace...", self.iface.mainWindow())
        self.action.setShortcut(QKeySequence("Ctrl+F"))
        self.action.setShortcutContext(_SHORTCUT_CONTEXT_APPLICATION)
        self.action.setStatusTip("Find and replace values in attribute fields")
        self.action.triggered.connect(self.launch)

        self.iface.addPluginToVectorMenu(self.MENU_NAME, self.action)
        self.iface.addToolBarIcon(self.action)

        # Inject a button into the toolbar of every attribute table that
        # opens from now on...
        self._watcher = _AttributeTableWatcher(self)
        QApplication.instance().installEventFilter(self._watcher)

        # ...and into any that are already open when the plugin is (re)loaded.
        for dv in self.iface.mainWindow().findChildren(QgsDualView):
            if dv.isVisible():
                self._inject_table_button(dv)

    def unload(self):
        self.iface.removePluginVectorMenu(self.MENU_NAME, self.action)
        self.iface.removeToolBarIcon(self.action)

        if self._watcher is not None:
            QApplication.instance().removeEventFilter(self._watcher)
            self._watcher = None

        for dv in self.iface.mainWindow().findChildren(QgsDualView):
            try:
                container, toolbar = self._find_container_toolbar(dv)
                if container is not None and container.property(_INJECTED_PROP):
                    action = container.findChild(QAction, "qreplaceTableAction")
                    if action is not None:
                        if toolbar is not None:
                            toolbar.removeAction(action)
                        action.deleteLater()
            except RuntimeError as exc:
                QgsMessageLog.logMessage(
                    f"Skipped cleanup of an already-destroyed attribute "
                    f"table widget: {exc}",
                    _LOG_TAG, _MSG_WARNING,
                )

        if self.dialog is not None:
            self.dialog.close()
            self.dialog = None

    # --------------------------------------------------------- Table button

    def _find_container_toolbar(self, dual_view):
        """Walks up the parents of a QgsDualView until it finds a
        container that has its own QToolBar (the attribute table's
        window/dock), stopping if it reaches the QGIS main window without
        finding one (so we never accidentally touch QGIS's general
        toolbars in unusual docked configurations)."""
        main_window = self.iface.mainWindow()
        node = dual_view.parentWidget()
        chain = []
        while node is not None and node is not main_window:
            chain.append(f"{type(node).__name__}(objectName='{node.objectName()}')")
            toolbars = node.findChildren(QToolBar)
            if toolbars:
                QgsMessageLog.logMessage(
                    f"Found QToolBar '{toolbars[0].objectName()}' inside "
                    f"{type(node).__name__}. Parent chain: {' -> '.join(chain)}.",
                    _LOG_TAG, _MSG_INFO,
                )
                return node, toolbars[0]
            node = node.parentWidget()

        QgsMessageLog.logMessage(
            "No QToolBar found while walking up the QgsDualView's parents "
            f"before reaching the main window. Parent chain: "
            f"{' -> '.join(chain) if chain else '(empty)'}.",
            _LOG_TAG, _MSG_WARNING,
        )
        return None, None

    def _inject_table_button(self, dual_view):
        """Adds the 'Find & Replace' button to the toolbar of the
        window/dock containing this QgsDualView, if not already done."""
        container, toolbar = self._find_container_toolbar(dual_view)
        if toolbar is None:
            return
        if container.property(_INJECTED_PROP):
            return

        action = QAction(self._icon, "Find && Replace", container)
        action.setObjectName("qreplaceTableAction")
        action.setToolTip("Find and replace in the selected field (Ctrl+F)")
        action.triggered.connect(lambda checked=False, dv=dual_view: self._launch_from_table(dv))

        toolbar.addSeparator()
        toolbar.addAction(action)

        container.setProperty(_INJECTED_PROP, True)

        QgsMessageLog.logMessage(
            f"'Find & Replace' button successfully injected into toolbar "
            f"'{toolbar.objectName()}'. Actions now present: "
            f"{[a.text() or a.objectName() for a in toolbar.actions()]}.",
            _LOG_TAG, _MSG_INFO,
        )

    def _launch_from_table(self, dual_view):
        layer, field_name = self._layer_and_field_from_dual_view(dual_view)
        self._open_dialog(layer, field_name)

    # --------------------------------------------------- Table detection

    def _layer_and_field_from_dual_view(self, dual_view):
        """From a QgsDualView, returns (layer, current_field_name).

        Note: detecting the current field is "best effort" because QGIS's
        attribute table uses internal models/proxies that can change
        between versions; if it can't be determined, the layer is still
        preselected, which is the most useful part anyway.
        """
        if dual_view is None:
            return None, None

        layer = None
        try:
            layer = dual_view.masterModel().layer()
        except Exception:
            layer = None

        field_name = None
        try:
            view = dual_view.tableView()
            idx = view.selectionModel().currentIndex()
            if idx.isValid() and layer is not None:
                model = dual_view.masterModel()
                source_field = model.fieldIdx(idx.column())
                if source_field is not None and source_field >= 0:
                    field_name = layer.fields().at(source_field).name()
        except Exception:
            field_name = None

        return layer, field_name

    def _active_attribute_table(self):
        """Finds the active/visible QgsDualView (if any), to figure out
        which attribute table (if any) the global Ctrl+F shortcut was
        invoked from, since it doesn't know that in advance."""
        dual_view = None

        active = QApplication.activeWindow()
        if active is not None:
            dual_view = active.findChild(QgsDualView)

        if dual_view is None:
            # "Docked" attribute table instead of a separate window, or
            # simply not the currently focused window.
            for dv in self.iface.mainWindow().findChildren(QgsDualView):
                if dv.isVisible():
                    dual_view = dv
                    break

        return self._layer_and_field_from_dual_view(dual_view)

    # ------------------------------------------------------------------ Launch

    def _open_dialog(self, layer, field_name, source="the attribute table"):
        if self.dialog is None:
            self.dialog = FindReplaceDialog(self.iface.mainWindow())

        if layer is not None:
            self.dialog.set_layer(layer, field_name, source)
        else:
            self.dialog.refresh_layers()

        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def launch(self):
        """Called from the menu/toolbar/global Ctrl+F."""
        layer, field_name = self._active_attribute_table()
        source = "the attribute table"

        if layer is None:
            # No attribute table open/active: if there's an active vector
            # layer in the Layers panel, preselect that one.
            active_layer = self.iface.activeLayer()
            if isinstance(active_layer, QgsVectorLayer):
                layer = active_layer
                source = "the active layer"

        self._open_dialog(layer, field_name, source)

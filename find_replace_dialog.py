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

import re

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QLineEdit,
    QComboBox, QCheckBox, QPushButton, QMessageBox
)

from qgis.core import (
    QgsProject, QgsVectorLayer, QgsFeatureRequest, QgsMessageLog, Qgis
)

# On PyQt6/Qt6 QMessageBox enums are "scoped"
# (QMessageBox.StandardButton.Yes instead of QMessageBox.Yes). We try the
# scoped form first and fall back to the classic one if unavailable, so the
# plugin works on both Qt5 and Qt6.
try:
    _MB_YES = QMessageBox.StandardButton.Yes
    _MB_NO = QMessageBox.StandardButton.No
except AttributeError:
    _MB_YES = QMessageBox.Yes
    _MB_NO = QMessageBox.No

# Same scoping caveat as above, this time for QGIS's own enums.
try:
    _MSG_WARNING = Qgis.MessageLevel.Warning
except AttributeError:
    _MSG_WARNING = Qgis.Warning

_LOG_TAG = "QReplace"


class FindReplaceDialog(QDialog):
    """Non-modal window for finding/replacing values in attribute fields."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("QReplace — Find & Replace")
        self.setMinimumWidth(440)

        self._layer = None
        self._matches = []    # fids of matching features, in scan order
        self._match_pos = -1  # current index into _matches

        self._build_ui()
        self.refresh_layers()

        QgsProject.instance().layersAdded.connect(lambda *_: self.refresh_layers())
        QgsProject.instance().layersRemoved.connect(lambda *_: self.refresh_layers())

    # ------------------------------------------------------------------ UI

    def _build_ui(self):
        layout = QVBoxLayout(self)

        self.editing_label = QLabel("")
        self.editing_label.setWordWrap(True)
        layout.addWidget(self.editing_label)

        form = QFormLayout()

        self.layer_combo = QComboBox()
        self.layer_combo.currentIndexChanged.connect(self._on_layer_changed)
        form.addRow("Layer:", self.layer_combo)

        self.field_combo = QComboBox()
        self.field_combo.currentIndexChanged.connect(self._reset_matches)
        form.addRow("Field:", self.field_combo)

        self.find_edit = QLineEdit()
        self.find_edit.returnPressed.connect(self.find_next)
        form.addRow("Find:", self.find_edit)

        self.replace_edit = QLineEdit()
        self.replace_edit.returnPressed.connect(self.replace_current)
        form.addRow("Replace with:", self.replace_edit)

        layout.addLayout(form)

        opts = QHBoxLayout()
        self.case_check = QCheckBox("Match case")
        self.whole_check = QCheckBox("Whole word")
        self.regex_check = QCheckBox("Regular expression")
        self.selected_check = QCheckBox("Selected features only")
        for cb in (self.case_check, self.whole_check, self.regex_check, self.selected_check):
            cb.stateChanged.connect(self._reset_matches)
            opts.addWidget(cb)
        layout.addLayout(opts)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        btns = QHBoxLayout()
        self.find_next_btn = QPushButton("Find Next")
        self.replace_btn = QPushButton("Replace")
        self.replace_all_btn = QPushButton("Replace All")
        self.close_btn = QPushButton("Close")

        self.find_next_btn.clicked.connect(self.find_next)
        self.replace_btn.clicked.connect(self.replace_current)
        self.replace_all_btn.clicked.connect(self.replace_all)
        self.close_btn.clicked.connect(self.close)

        btns.addWidget(self.find_next_btn)
        btns.addWidget(self.replace_btn)
        btns.addWidget(self.replace_all_btn)
        btns.addStretch()
        btns.addWidget(self.close_btn)
        layout.addLayout(btns)

    # ------------------------------------------------------------ Layer/field

    def refresh_layers(self):
        current_id = self._layer.id() if self._layer else None

        self.layer_combo.blockSignals(True)
        self.layer_combo.clear()
        for layer in QgsProject.instance().mapLayers().values():
            if isinstance(layer, QgsVectorLayer):
                self.layer_combo.addItem(layer.name(), layer.id())
        self.layer_combo.blockSignals(False)

        if current_id:
            idx = self.layer_combo.findData(current_id)
            if idx >= 0:
                self.layer_combo.setCurrentIndex(idx)
                self._on_layer_changed()
                return

        if self.layer_combo.count():
            self.layer_combo.setCurrentIndex(0)
        self._on_layer_changed()

    def set_layer(self, layer, field_name=None, source="the attribute table"):
        """Used by the plugin to preselect a layer (from the active
        attribute table, or from the active layer in the Layers panel)."""
        self.refresh_layers()
        idx = self.layer_combo.findData(layer.id())
        if idx >= 0:
            self.layer_combo.setCurrentIndex(idx)

        if field_name:
            fidx = self.field_combo.findText(field_name)
            if fidx >= 0:
                self.field_combo.setCurrentIndex(fidx)
                self.status_label.setText(
                    f"Layer \u00ab{layer.name()}\u00bb and field \u00ab{field_name}\u00bb "
                    f"preselected from {source}."
                )
                return

        self.status_label.setText(f"Layer \u00ab{layer.name()}\u00bb preselected from {source}.")

    def _on_layer_changed(self, *_):
        # disconnect the previous layer's signals, if any
        if self._layer is not None:
            try:
                self._layer.editingStarted.disconnect(self._update_editing_status)
                self._layer.editingStopped.disconnect(self._update_editing_status)
            except (TypeError, RuntimeError):
                pass  # were not connected, or the layer no longer exists

        layer_id = self.layer_combo.currentData()
        self._layer = QgsProject.instance().mapLayer(layer_id) if layer_id else None

        self.field_combo.blockSignals(True)
        self.field_combo.clear()
        if self._layer:
            for f in self._layer.fields():
                self.field_combo.addItem(f.name())
        self.field_combo.blockSignals(False)

        if self._layer is not None:
            self._layer.editingStarted.connect(self._update_editing_status)
            self._layer.editingStopped.connect(self._update_editing_status)

        self._reset_matches()
        self._update_editing_status()

    def _update_editing_status(self):
        """Always shows, clearly, whether the selected layer is currently
        in edit mode or not."""
        if self._layer is None:
            self.editing_label.setText("")
            return
        if self._layer.isEditable():
            self.editing_label.setText(f"\u2713 Layer \u00ab{self._layer.name()}\u00bb is in edit mode.")
            self.editing_label.setStyleSheet("color: #1a7a1a; font-weight: bold;")
        else:
            self.editing_label.setText(
                f"\u26a0 Layer \u00ab{self._layer.name()}\u00bb is NOT in edit mode. "
                "You'll be asked to confirm before any values are replaced."
            )
            self.editing_label.setStyleSheet("color: #b35c00; font-weight: bold;")

    def _reset_matches(self, *_):
        self._matches = []
        self._match_pos = -1

    # ------------------------------------------------------------------ Search

    def _current_field(self):
        return self.field_combo.currentText()

    def _build_matcher(self):
        needle = self.find_edit.text()
        if not needle:
            return None

        flags = 0 if self.case_check.isChecked() else re.IGNORECASE

        if self.regex_check.isChecked():
            pattern = needle
        else:
            pattern = re.escape(needle)
            if self.whole_check.isChecked():
                pattern = r"\b" + pattern + r"\b"

        try:
            return re.compile(pattern, flags)
        except re.error as e:
            QMessageBox.warning(self, "Invalid expression", f"Invalid regular expression:\n{e}")
            return None

    def _iter_features(self):
        request = QgsFeatureRequest()
        if self.selected_check.isChecked():
            ids = self._layer.selectedFeatureIds()
            if not ids:
                return []
            request.setFilterFids(ids)
        return self._layer.getFeatures(request)

    def _find_all_matches(self):
        self._reset_matches()
        field = self._current_field()
        if not self._layer or not field:
            return
        matcher = self._build_matcher()
        if not matcher:
            return

        for feat in self._iter_features():
            value = feat[field]
            if value is None:
                continue
            if matcher.search(str(value)):
                self._matches.append(feat.id())

    def find_next(self):
        if not self._validate_selection():
            return

        self._show_attribute_table()

        if not self._matches:
            self._find_all_matches()
            if not self._matches:
                self.status_label.setText("No matches found.")
                return

        self._match_pos = (self._match_pos + 1) % len(self._matches)
        fid = self._matches[self._match_pos]
        self._select_feature(fid)
        self.status_label.setText(
            f"Match {self._match_pos + 1} of {len(self._matches)} (feature id {fid})."
        )

    def _show_attribute_table(self):
        """Opens (or brings to front) the current layer's attribute table,
        so you can see the values while finding/replacing."""
        if not self._layer:
            return
        try:
            from qgis.utils import iface
            iface.showAttributeTable(self._layer)
        except Exception as exc:
            QgsMessageLog.logMessage(
                f"Could not open the attribute table for layer "
                f"«{self._layer.name()}»: {exc}",
                _LOG_TAG, _MSG_WARNING,
            )

    def _select_feature(self, fid):
        self._layer.removeSelection()
        self._layer.select(fid)
        try:
            from qgis.utils import iface
            iface.mapCanvas().zoomToFeatureIds(self._layer, [fid])
        except Exception as exc:
            QgsMessageLog.logMessage(
                f"Could not zoom to feature {fid} on layer "
                f"«{self._layer.name()}»: {exc}",
                _LOG_TAG, _MSG_WARNING,
            )

    def _validate_selection(self):
        if not self._layer:
            QMessageBox.information(self, "Find & Replace", "Please select a layer.")
            return False
        if not self._current_field():
            QMessageBox.information(self, "Find & Replace", "Please select a field.")
            return False
        if not self.find_edit.text():
            QMessageBox.information(self, "Find & Replace", "Please enter the text to search for.")
            return False
        return True

    # ------------------------------------------------------------------ Replace

    def _compute_replacement(self, value, matcher):
        replacement = self.replace_edit.text()
        if self.regex_check.isChecked():
            # in regex mode, backreferences (\1, \g<name>, etc.) are honoured
            return matcher.sub(replacement, str(value))
        # in plain-text mode a backslash is literal, not a backreference
        return matcher.sub(replacement.replace("\\", "\\\\"), str(value))

    def _ensure_editable(self):
        """Returns True if the layer is (or has just been put) in edit
        mode, False if the user declined. Never enables editing silently:
        it always asks first."""
        if self._layer.isEditable():
            return True

        reply = QMessageBox.question(
            self,
            "Enable editing?",
            f"Layer \u00ab{self._layer.name()}\u00bb is not in edit mode.\n"
            "Editing needs to be enabled to replace values.\n\n"
            "Enable editing and proceed?",
            _MB_YES | _MB_NO,
            _MB_YES,
        )
        if reply != _MB_YES:
            self.status_label.setText(
                "Operation cancelled: the layer is not in edit mode."
            )
            return False

        self._layer.startEditing()
        self._update_editing_status()
        self.status_label.setText(f"Edit mode enabled for \u00ab{self._layer.name()}\u00bb.")
        return True

    def replace_current(self):
        if not self._validate_selection():
            return

        self._show_attribute_table()

        if self._match_pos < 0 or self._match_pos >= len(self._matches):
            self.find_next()
            return

        matcher = self._build_matcher()
        if not matcher:
            return

        field = self._current_field()
        field_idx = self._layer.fields().indexOf(field)
        fid = self._matches[self._match_pos]

        if not self._ensure_editable():
            return

        feat = next(self._layer.getFeatures(QgsFeatureRequest(fid)))
        old_value = feat[field]
        new_value = self._compute_replacement(old_value, matcher)

        self._layer.changeAttributeValue(fid, field_idx, new_value, old_value)
        self.status_label.setText(f"Replaced in feature {fid}: \u00ab{old_value}\u00bb \u2192 \u00ab{new_value}\u00bb")

        self._matches.pop(self._match_pos)
        if self._matches:
            self._match_pos = self._match_pos % len(self._matches)
            self._select_feature(self._matches[self._match_pos])
        else:
            self._match_pos = -1
            self.status_label.setText(self.status_label.text() + " — no more matches.")

    def replace_all(self):
        if not self._validate_selection():
            return

        self._show_attribute_table()

        matcher = self._build_matcher()
        if not matcher:
            return

        field = self._current_field()
        field_idx = self._layer.fields().indexOf(field)

        if not self._ensure_editable():
            return

        count = 0
        for feat in list(self._iter_features()):
            value = feat[field]
            if value is None:
                continue
            if matcher.search(str(value)):
                new_value = self._compute_replacement(value, matcher)
                if new_value != value:
                    self._layer.changeAttributeValue(feat.id(), field_idx, new_value, value)
                    count += 1

        self._reset_matches()
        self.status_label.setText(f"Replaced {count} occurrence(s) in field \u00ab{field}\u00bb.")

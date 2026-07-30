# -*- coding: utf-8 -*-
"""
QReplace
--------
QGIS plugin for finding and replacing values in vector layer attribute
fields, spreadsheet-style.

Entry point required by QGIS.
"""


def classFactory(iface):
    from .find_replace_plugin import FindReplacePlugin
    return FindReplacePlugin(iface)

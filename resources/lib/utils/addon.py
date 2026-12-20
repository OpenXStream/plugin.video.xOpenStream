# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
Ein gemeinsames xbmcaddon.Addon-Objekt je Prozess. Jedes Addon() kostet Zeit (Kodi schreibt je Aufruf eine
Zeile „setting section not found“ ins Log), deshalb nicht bei jeder Klasse neu anlegen.
"""
import threading

import xbmcaddon

_lock = threading.Lock()
_state = {'addon': None}


def getAddon():
    """Das Addon-Objekt dieses Prozesses (einmal angelegt)."""
    if _state['addon'] is None:
        with _lock:
            if _state['addon'] is None:
                _state['addon'] = xbmcaddon.Addon()
    return _state['addon']

# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
Singleton über eine Metaklasse: die Instanz wird einmal angelegt, __init__ läuft nur einmal.
Ein __new__-Singleton würde __init__ bei jedem Aufruf erneut ausführen.
"""
import threading


class _SingletonMeta(type):
    _instances = {}
    _lock = threading.Lock()  # Kodi() wird auch aus Worker-Threads aufgerufen

    def __call__(cls, *args, **kwargs):
        if cls not in cls._instances:
            with cls._lock:
                if cls not in cls._instances:
                    cls._instances[cls] = super().__call__(*args, **kwargs)
        return cls._instances[cls]


class Singleton(metaclass=_SingletonMeta):
    pass

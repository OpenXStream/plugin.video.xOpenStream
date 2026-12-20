# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
"""

# lib/utils/settings.py

from .addon import getAddon


class Settings:  # kein Singleton: jede Site hat ihr eigenes Site-Präfix
    """
    settings = Settings()
    settings.setSetting("username", "max")
    print(settings.getSetting("username"))          # "max"
    #
    settings = Settings(site="someSite")
    self.settings.setSiteSetting("quality", new_quality)
    self.settings.getSiteSetting("max_items", "30")
    #
    # setting: "plugin.someSite.quality"
    """

    def __init__(self, addon=None, site=None):
        self._addon = addon or getAddon()
        self._site = site.lower() if site else None

    # ────────────────────────────────────────────────

    def setSetting(self, key, value):
        return self._addon.setSetting(key, str(value))

    def getSetting(self, key, default=None):
        value = self._addon.getSetting(key)
        if value:
            return value
        if default is not None:
            return default
        return ""

    # ────────────────────────────────────────────────

    def _makeKey(self, key):
        # type: (str) -> str
        if not self._site:
            return key
        return "plugin.{0}.{1}".format(self._site, key)

    def setSiteSetting(self, key, value):
        # type: (str, any) -> bool
        return self.setSetting(self._makeKey(key), value)

    def getSiteSetting(self, key, default=None):
        # type: (str, str|None) -> str
        return self.getSetting(self._makeKey(key), default)

    def setSiteSettings(self, settings_dict):
        # type: (dict) -> None
        for k, v in settings_dict.items():
            self.setSiteSetting(k, v)


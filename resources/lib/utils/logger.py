# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
"""

import xbmc

from .addon import getAddon

"""
class SomeClass:
    log = Logger(__name__)                  # nutzt globale Addon-ID
    log = Logger(__name__, "my.addon.id")   # explizite Addon-ID

    def doSomething(self):
        self.log.debug("loading {}", self.url)
        try:
            self.log.info("Loaded {} items", len(items))
        except Exception as e:
            self.log.error("error on load: {}", e)
"""

class Logger:

    def __init__(self, module=None, addon_id=None):
        resolved_module = module or "Unknown"
        resolved_addon  = addon_id or getAddon().getAddonInfo("id")
        self.prefix = "[%s] [%s] " % (resolved_addon, resolved_module)

    def _format(self, msg, args, kwargs):
        msg = str(msg)
        if args or kwargs:
            msg = msg.format(*args, **kwargs)
        return self.prefix + msg

    def debug(self, msg, *args, **kwargs):
        xbmc.log(self._format(msg, args, kwargs), xbmc.LOGDEBUG)

    def info(self, msg, *args, **kwargs):
        xbmc.log(self._format(msg, args, kwargs), xbmc.LOGINFO)

    def warning(self, msg, *args, **kwargs):
        xbmc.log(self._format(msg, args, kwargs), xbmc.LOGWARNING)

    def error(self, msg, *args, **kwargs):
        xbmc.log(self._format(msg, args, kwargs), xbmc.LOGERROR)
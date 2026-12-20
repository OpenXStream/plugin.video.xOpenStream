# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
Hintergrunddienst: startet den Site-Check im Hintergrund. Der Check selbst läuft nur einmal am Tag.
"""
import threading

import xbmc

from resources.lib.utils import siteCheck

RETRY_SECONDS = 300  # alle 5 Minuten nachsehen (Netz weg, Check noch nicht heute gelaufen)


class SiteCheckService(object):

    def __init__(self):
        self.monitor = xbmc.Monitor()
        self.worker = None

    def run(self):
        while not self.monitor.abortRequested():
            if self.worker is None or not self.worker.is_alive():
                self.worker = threading.Thread(target=siteCheck.run_daily_check,
                                               name='xOpenStream-SiteCheck', daemon=True)
                self.worker.start()
            if self.monitor.waitForAbort(RETRY_SECONDS):
                break


if __name__ == '__main__':
    SiteCheckService().run()

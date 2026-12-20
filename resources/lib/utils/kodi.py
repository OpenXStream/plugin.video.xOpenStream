# -*- coding: utf-8 -*-
"""
Kodi Interface

SPDX-License-Identifier: MIT
"""
import sys
import xbmc
import xbmcvfs
import xbmcgui
import xbmcplugin
from urllib.parse import urlencode
from urllib.parse import parse_qs
from .addon import getAddon
from .singleton import Singleton
from .logger import Logger

class Kodi(Singleton):

    def __init__(self):
        self.log = Logger(self.__class__.__name__)
        self._addonClass = getAddon()
        # Im Dienst (service.py) hat sys.argv nur einen Eintrag: Handle und Parameter gibt es dort nicht
        argv = sys.argv
        self._addonUrl = argv[0] if len(argv) > 0 else ''
        self._parameter = parse_qs(argv[2][1:]) if len(argv) > 2 else {}

    def getAddonHandle(self):
        return int(sys.argv[1]) if len(sys.argv) > 1 else -1

    def getAddonDataPath(self):
        return xbmcvfs.translatePath(self._addonClass.getAddonInfo('profile'))

    def getAddonPath(self):
        return self._addonClass.getAddonInfo('path')
    
    def getKodiVersion(self):
        xbmc_version = xbmc.getInfoLabel("System.BuildVersion")
        return int(xbmc_version.split('-')[0].split('.')[0])

    def getLocalizedString(self, pParam):
        rt = self._addonClass.getLocalizedString(pParam)
        if rt == '':
            rt = str(pParam)
        return rt
    
    def executebuiltin(self, builtin):
        xbmc.executebuiltin(builtin)

    def getParameters(self, pName=None, default=None):
        if pName == None:
            return self._parameter
        try:
            argument = self._parameter[pName][0]
            return argument
        except TypeError:
            return default
        except KeyError:
            return default

    def generateUrl(self, params):
        if params == None:
            return self._addonUrl
        return self._addonUrl + '?' + urlencode(params)

    def keyboard(self, heading=None, deftext=None, hidden=False):
        heading = self.getLocalizedString(heading) if isinstance(heading, int) else heading if heading is not None else ''
        deftext = self.getLocalizedString(deftext) if isinstance(deftext, int) else deftext if deftext is not None else ''
        # Kodi 22 erwartet bool, nicht int (sonst TypeError in new_Keyboard)
        keyboard = xbmc.Keyboard(deftext, heading, bool(hidden))
        keyboard.doModal()
        if keyboard.isConfirmed():
            enteredText = keyboard.getText();
            return (enteredText, True, )
        return (deftext, False, )
    
    def sleep(self, pMillis = 100):
        xbmc.sleep(pMillis)

    def eod(self, succeeded = True, cacheToDisc = False ):
        xbmcplugin.endOfDirectory(self.getAddonHandle(), succeeded=succeeded, cacheToDisc=cacheToDisc)

    def createSingleListitem(self, pUrl, pSubTitle=None):
        listitem = xbmcgui.ListItem(path=pUrl, offscreen=True)
        listitem.setProperty('IsPlayable', 'true')
        if pSubTitle is not None:
            listitem.setSubtitles(pSubTitle)
        # MimeType setzen damit Kodi das Format nativ erkennt
        if '.mpd' in pUrl:
            listitem.setMimeType('application/dash+xml')
            listitem.setContentLookup(False)
        elif '.m3u8' in pUrl:
            listitem.setMimeType('application/vnd.apple.mpegurl')
            listitem.setContentLookup(False)
        self.log.debug('createSingleListitem {}', pUrl)
        return listitem

    def playItem(self, pUrl, pSubTitle=None):
        listitem = self.createSingleListitem(pUrl, pSubTitle)
        if self.getAddonHandle() > 0 and False:
            xbmcplugin.setResolvedUrl(self.getAddonHandle(), True, listitem)
        else:
            xbmc.executebuiltin('Dialog.Close(busydialog)')
            xbmc.sleep(1200)
            xbmc.Player().play(pUrl, listitem)
        self.log.debug('playItem {} on handle {}', listitem, self.getAddonHandle())

    def _close_busy_dialog(self):
        for dialog in ('busydialog', 'busydialognocancel'):
            if xbmc.getCondVisibility('Window.IsVisible(%s)' % dialog):
                xbmc.executebuiltin('Dialog.Close(%s)' % dialog)

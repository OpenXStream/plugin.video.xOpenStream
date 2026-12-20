# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
"""
import xbmcplugin
import xbmcgui
import xbmc
import pkgutil
import importlib
from .utils.baseSite import BaseSite
from . import sites
from .utils.listItems import ListItems
from .utils.listItemdto import ListItemDTO, meta_from_payload, meta_payload, hoster_label
from .utils.params import Params
from .utils import watched
from .utils.logger import Logger
from .utils.kodi import Kodi
from .utils.player import TrackedPlayer
from .utils.settings import Settings
from .utils.menuIcons import applyMenuIcons


class Main:

    def __init__(self):
        self.log = Logger(__name__)

    def run(self):
        for _, name, _ in pkgutil.iter_modules(sites.__path__):
            importlib.import_module(f".sites.{name}", package=__package__)

        inactive = []
        for providerId, providerClass in list(BaseSite.registry.items()):
            provider = providerClass()
            if not provider.isActive():
                inactive.append(providerId)
                BaseSite.registry.pop(providerId, None)
        self.log.debug("Active registry: {}", list(BaseSite.registry.keys()))
        if inactive:
            self.log.debug("Inactive providers skipped: {}", inactive)

        params = Params().load()
        self.log.debug('run input params {}', params)
        #
        if params.action == 'listSearch':
            if not Settings().getSetting('searchTerm'):
                userValue, confirmed = Kodi().keyboard('Search')
                if confirmed:
                    # Roh speichern: die Sites kodieren den Begriff selbst (quotePlus), sonst doppelt kodiert
                    params.searchTerm = userValue
                    Settings().setSetting('searchTerm', userValue)
                else:
                    Kodi().eod(False, False)
                    return
            else:
                params.searchTerm = Settings().getSetting('searchTerm')
        elif params.action == 'listByYear':
            self.log.debug('listbyyear {}', Settings().getSetting('searchYear'))
            if not Settings().getSetting('searchYear'):
                userValue, confirmed = Kodi().keyboard('Year')
                if confirmed:
                    params.searchYear = userValue
                    Settings().setSetting('searchYear', userValue)
                    self.log.debug('listbyyear 2 {}', Settings().getSetting('searchYear'))
                else:
                    Kodi().eod(False, False)
                    return
            else:
                params.searchYear = Settings().getSetting('searchYear')
        elif params.action == 'listMenu':
            Settings().setSetting('searchYear','')
            Settings().setSetting('searchTerm','')
        
        if params.action == 'listGlobalSearch':
            self.listGlobalSearch()
        elif params.action == 'listGlobalSearchGroup':
            self.listGlobalSearchGroup(params)
        elif params.action in ('listGlobalMenu', 'listGlobalGenre', 'listGlobalMenuGroup'):
            self.listGlobalMenu(params)
        elif params.action == 'play':
            self.log.debug('player {}', params.url)
            self.playIt(params)
        elif params.action == 'listRecent':
            self.listRecent()
        elif params.action in ('setWatched', 'removeRecent', 'clearRecent'):
            self.changeWatched(params)

        elif params.site is None:
            self.listMain()
        else:
            self.log.debug('execute {}', params)
            cls = BaseSite.registry.get(params.site)
            data = cls().execute(params)
            self.inheriteListItemDtoProperties(data)
            if params.action == 'listMenu':
                applyMenuIcons(data)
            if data and not self.checkAutoPlay(data):
                x = ListItems(pCacheToDisc=data.cacheToDisc)
                x.load(data)
                x.render()

    def listGlobalSearch(self):
        # Gespeicherter Begriff: ohne Eingabe, Treffer aus dem Zwischenspeicher (z. B. nach Zurück aus einer Gruppe)
        from .utils import globalSearch
        userValue = Settings().getSetting('globalSearchTerm', '')
        if not userValue:
            userValue, confirmed = Kodi().keyboard('Search')
            if not confirmed:
                Kodi().eod(False, False)
                return
            Settings().setSetting('globalSearchTerm', userValue)
        data = globalSearch.run_cached(userValue)
        self.inheriteListItemDtoProperties(data)
        x = ListItems(pCacheToDisc=data.cacheToDisc) 
        x.load(data)
        x.render()

    def listGlobalSearchGroup(self, pParams):
        from .utils import globalSearch
        data = globalSearch.group(pParams.term, pParams.key)
        self.inheriteListItemDtoProperties(data)
        x = ListItems()
        x.load(data)
        x.render()

    def listGlobalMenu(self, pParams):
        """Globale Menüs (Neu, Filme, Serien, Genre) über alle Sites, siehe utils/globalMenu.py."""
        from .utils import globalMenu
        if pParams.action == 'listGlobalMenuGroup':
            data = globalMenu.group(pParams.term, pParams.key)
        elif pParams.action == 'listGlobalGenre':
            data = globalMenu.genre(pParams.key)
        elif pParams.menu == 'listByGenre':
            data = globalMenu.genres()
        elif pParams.menu in globalMenu.MENUS:
            data = globalMenu.run(pParams.menu)
        else:
            Kodi().eod(False, False)
            return
        self.inheriteListItemDtoProperties(data)
        x = ListItems()
        x.load(data)
        x.render()

    def inheriteListItemDtoProperties(self, pListItemsDto):
        # Hoster-Einträge: Bild und Beschreibung aus dem Metadaten-Objekt (Feld 'meta');
        # das Label setzt schon ListItemDTO.add (labels.py)
        for entry in pListItemsDto.listItems:
            self.log.debug('inheriteListItemDtoProperties {}', entry)
            if entry.type != 'HI' or not entry.meta:
                continue
            meta = meta_from_payload(entry.meta)
            if meta.get('icon'):
                entry.icon = meta['icon']
            if meta.get('plot'):
                entry.plot = meta['plot']

    def playIt(self, pParams):
        if not pParams.url:
            return
        meta = meta_from_payload(pParams.meta)
        title = hoster_label(meta) or 'Stream'
        h = Kodi().getAddonHandle()
        self.log.debug('setResolvedUrl {}', h)
        listitem = TrackedPlayer.createListItem(pParams.url, title, meta)
        # Player vor dem Start anlegen: sonst verpasst er frühe Ereignisse (schneller Fehler, Start)
        player = TrackedPlayer()
        # Gesehen-Status (AUFGABEN 14cb) auf beiden Wegen: Kodi spielt Hoster-Einträge selbst ab (Handle > 0,
        # Log Pi 12.12.), RunPlugin/Autoplay ohne Handle
        store = watched.Watched() if watched.enabled() and watched.key_from_meta(meta) else None
        if store:
            # Mit Handle fragt Kodi selbst (Stand aus dem Hoster-Eintrag bzw. Kodis Datenbank) und springt auch
            # selbst dorthin (Pi 13.12.: zwei Dialoge, Start an der richtigen Stelle) - dann hier nicht noch einmal
            if h <= 0 and not self._prepareResume(store, meta, player):
                if h > 0:
                    xbmcplugin.setResolvedUrl(h, False, listitem)
                return
            origin = pParams.get('from')
            player.onStarted = lambda: self._started(store, meta, origin)
        if h > 0:
            if player.startAt:
                # Startposition gleich am Eintrag; seekTime beim Start bleibt als Rückfall
                listitem.setProperty('StartOffset', str(player.startAt))
            xbmcplugin.setResolvedUrl(h, True, listitem)
            if not store:
                return
        else:
            # Pfad aus dem ListItem: bei HLS über ISA ohne Pipe-Header (die stehen in den ISA-Properties)
            player.play(listitem.getPath(), listitem)
        # Kodi wartet nur auf setResolvedUrl, nicht auf das Ende dieses Aufrufs: hier mitlaufen bis zum Ende
        player.monitorPlaybackFeedback()
        if store:
            result = store.finished(meta, player.lastTime, player.lastTotal)
            self.log.info('Gesehen-Status: {} bei {:.0f}/{:.0f} s ({})', result, player.lastTime, player.lastTotal,
                          meta.get('title'))

    def _started(self, store, meta, origin):
        store.started(meta, origin, self._originSite(origin))
        self.log.info('Zuletzt gesehen: aufgenommen {} (Weg zurück: {})', meta.get('title'), 'ja' if origin else 'nein')

    def _prepareResume(self, store, meta, player):
        """Gespeicherte Position: fragen „Fortsetzen ab mm:ss / Von Anfang“. False = abgebrochen."""
        rec = store.get(meta)
        resume = int((rec or {}).get('resume') or 0)
        if resume <= 0 or not watched.ask_resume():
            return True
        t = Kodi().getLocalizedString
        stamp = '%d:%02d:%02d' % (resume // 3600, resume % 3600 // 60, resume % 60)
        choice = xbmcgui.Dialog().contextmenu([t(31137) % stamp, t(31138)])
        if choice < 0:
            return False
        if choice == 0:
            player.startAt = resume
        return True

    @staticmethod
    def _originSite(origin):
        if not origin:
            return None
        try:
            return Params().fromPayload(origin).get('site')
        except Exception:
            return None

    def listRecent(self):
        """„Zuletzt gesehen“: neueste zuerst, bis 200, nur aktive Sites. Klick öffnet den Film-/Folgen-Eintrag."""
        li = ListItemDTO()
        if watched.enabled():
            for rec in watched.Watched().recent(set(BaseSite.registry)):
                try:
                    origin = Params().fromPayload(rec['entry'])
                except Exception:
                    continue
                meta = rec.get('meta') or {}
                data = Params()
                data.site = origin.get('site')
                data.type = 'LI'
                data.url = Params().dump(dict(origin))
                data.label = hoster_label(meta) or meta.get('title') or ''
                data.icon = meta.get('icon')
                data.plot = meta.get('plot') or data.label
                data.playable = 'False'
                data.folder = True
                data.meta = meta_payload(meta)
                data.recent = True
                li.addListItemDtoElement(data)
        x = ListItems()
        x.load(li)
        x.render()

    def changeWatched(self, pParams):
        """Kontextmenü: gesehen/ungesehen, aus „Zuletzt gesehen“ entfernen (komplett), Liste leeren."""
        store = watched.Watched()
        meta = meta_from_payload(pParams.meta)
        if pParams.action == 'setWatched':
            store.set_watched(meta, pParams.state == '1')
        elif pParams.action == 'removeRecent':
            store.remove(meta)
        else:
            t = Kodi().getLocalizedString
            if not xbmcgui.Dialog().yesno(t(31129), t(31139)):
                return
            store.remove_recent()
        Kodi().executebuiltin('Container.Refresh')

    def checkAutoPlay(self, pData):
        # Bei Autoplay wartet Kodi weiter auf das Verzeichnis: ohne endOfDirectory meldet es
        # "GetDirectory - Error". succeeded=False: Kodi bleibt in der Liste, kein leerer Ordner.
        if isinstance(pData, ListItemDTO) and pData.len() == 1 and pData.get(0).type == 'HI':
            self.log.debug('autoplay')
            Kodi().executebuiltin('RunPlugin(%s)' % pData.get(0).url)
            Kodi().eod(False, False)
            return True
        elif isinstance(pData, ListItemDTO) and pData.len() > 0 and pData.get(0).type == 'HI' and Settings().getSetting('autoPlayHoster', 'false') == 'true':
            for i in pData.listItems:
                self.log.debug('autoplay By Config')
                if Kodi().executebuiltin('RunPlugin(%s)' % i.url):
                    break
            Kodi().eod(False, False)
            return True
        else:
            self.log.debug('not autoplay')
        return False


    def listMain(self):
        self.log.debug('listMain')
        # Hauptseite: der nächste Aufruf der Suche fragt wieder nach dem Begriff
        Settings().setSetting('globalSearchTerm', '')
        li = ListItems()
        li.add(Kodi().getLocalizedString(31120), Params().dump({'action': 'listGlobalSearch'}), pIcon='menu_suche.png')
        from .utils import globalMenu
        for menu, (_, _, label, icon) in globalMenu.MENUS.items():
            if globalMenu.isEnabled(menu):
                li.add(Kodi().getLocalizedString(label), Params().dump({'action': 'listGlobalMenu', 'menu': menu}),
                       pIcon=icon)
        # Nach den globalen Menüs, vor den Sites; keine Site (sonst globale Suche, Menüs und Tages-Check)
        if watched.recent_menu():
            li.add(Kodi().getLocalizedString(31129), Params().dump({'action': 'listRecent'}), pIcon='menu_menu.png')
        for siteClass in BaseSite.registry.values():
            site = siteClass()  # einmal anlegen, nicht dreimal je Site
            li.add(
                site.getName(),
                Params().dump({'site': site.getId(), 'action': 'listMenu'}),
                pIcon=site.getIcon()
            )
        li.render()

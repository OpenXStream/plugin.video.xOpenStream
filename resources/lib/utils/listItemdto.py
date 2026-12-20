# -*- coding: utf-8 -*-
"""
Kodi Interface

SPDX-License-Identifier: MIT
"""
from .logger import Logger
from .settings import Settings
from .params import Params
from .release import split_quality, strip_invisible
from .labels import entry_label, hoster_label  # noqa: F401  (hoster_label: Import für main.py und Tests)

# Beschreibung im Metadaten-Objekt höchstens so lang (Länge der URL)
META_PLOT_MAX = 500
# Felder, die ein Metadaten-Objekt tragen darf
META_KEYS = ('title', 'sub', 'hoster', 'plot', 'icon', 'year', 'resolution', 'source', 'lang', 'season', 'episode')


def meta_payload(meta):
    """Flaches Metadaten-Objekt als komprimierter Base64-String (wie Params.toPayload)."""
    p = Params()
    p.update({k: v for k, v in meta.items() if v not in (None, '')})
    return p.toPayload()


def meta_from_payload(payload):
    """Zurück in ein dict. Leeres dict bei fehlendem oder ungültigem Payload."""
    if not payload:
        return {}
    try:
        p = Params()
        p.fromPayload(payload)
        return {k: v for k, v in p.items() if k in META_KEYS}
    except Exception:
        return {}


def _parent_meta(pPrevious):
    """Metadaten des Elternteils aus den Request-Parametern (Feld 'meta')."""
    if pPrevious is None:
        return {}
    if isinstance(pPrevious, Params):
        return meta_from_payload(pPrevious.get('meta'))
    return {}


def build_meta(parent, pType, name, plot, icon, year, resolution, source, season, episode, lang):
    """
    Meta eines Eintrags: Elternwerte bleiben (Titel der Serie/des Films), eigene Werte ergänzen.
    HI-Einträge bekommen den Hostnamen (name) als 'hoster'.
    """
    meta = dict(parent)
    # Namen können Zahlen sein (Menü-Labels wie 30500): immer als Text speichern
    name = '' if name is None else str(name)
    if pType == 'HI':
        meta['hoster'] = name
    elif (season or episode) and meta.get('title'):
        # Staffel/Folge: der Serientitel bleibt. Nur der Folgentitel wird Zusatz ('sub'), der Name einer
        # Staffel nicht (Label „Staffel 1“ kommt aus labels.py). Folge ohne Titel: kein alter Zusatz bleibt.
        meta.pop('sub', None)
        if episode and name and not name.isdigit():
            # Beginnt der Name mit dem Serientitel ("Shogun S01E01 Anjin"), nur den Rest nehmen
            sub = name[len(meta['title']):].strip(' -–:') if name.startswith(meta['title']) else name
            if sub:
                meta['sub'] = sub
    elif name and not name.isdigit():
        # Sonst bleibt der letzte Name: die Ebene überschreibt den Titel des Elternteils
        meta['title'] = name
        meta.pop('sub', None)
    own = {
        'plot': str(plot)[:META_PLOT_MAX] if plot else None,
        'icon': icon, 'year': year, 'resolution': resolution, 'source': source,
        'season': season, 'episode': episode, 'lang': lang,
    }
    for k, v in own.items():
        if v not in (None, '', 'None'):
            meta[k] = str(v)
    return {k: v for k, v in meta.items() if v not in (None, '')}


# Auflösungsversuche je Hoster-Liste: Faktor × Hoster-Limit (Einstellung maxHosters)
HOSTER_TRY_FACTOR = 2


class ListItemDTO(object):

    def __init__(self, pContentType = 'videos', pCacheToDisc = False ):
        self.log = Logger(self.__class__.__name__)
        self.settings = Settings(site=self.__class__.__name__)
        self.contentType = pContentType
        self.cacheToDisc = pCacheToDisc
        self.listItems = []
    
    def len(self):
        return len(self.listItems)

    def hosterCount(self):
        return sum(1 for item in self.listItems if item.type == 'HI')

    def hosterLimit(self):
        # Einstellung maxHosters (Standard 5), gilt für alle Seiten. Einmal je DTO lesen, nicht je Hoster.
        if getattr(self, '_hosterLimit', None) is None:
            try:
                self._hosterLimit = max(1, int(self.settings.getSetting('maxHosters', '5')))
            except ValueError:
                self._hosterLimit = 5
        return self._hosterLimit

    def hosterFull(self):
        return self.hosterCount() >= self.hosterLimit()

    def hosterTriesLeft(self):
        # Höchstens HOSTER_TRY_FACTOR × Hoster-Limit Auflösungen je Liste: sonst laufen Filme mit vielen
        # toten Streams alle durch (movie2k „Santa Pfote 2“: 189 gescheiterte Auflösungen, 41 s, AUFGABEN 14br)
        return getattr(self, '_hosterTries', 0) < HOSTER_TRY_FACTOR * self.hosterLimit()

    def hosterLimitReached(self):
        """Schleifen prüfen das vor jeder Auflösung: Limit voll, keine Versuche mehr oder Kodi wird beendet
        (ResolveURL ruft die Hoster an unserer Abbruchprüfung vorbei ab, deshalb hier)."""
        from .requestHandler import cRequestHandler  # spät: requestHandler zieht Kodi-Module
        return self.hosterFull() or not self.hosterTriesLeft() or cRequestHandler.abortRequested()

    def resolveHoster(self, sUrl, noCache=False):
        """Hoster-Adresse auflösen und den Versuch zählen. Ohne Versuche mehr: None."""
        if not self.hosterTriesLeft():
            self.log.debug('Hoster-Versuche erschöpft, nicht aufgelöst: {}', sUrl)
            return None
        self._hosterTries = getattr(self, '_hosterTries', 0) + 1
        if not self.hosterTriesLeft():
            self.log.info('Hoster-Versuche {} erreicht, weitere Hoster werden übersprungen', self._hosterTries)
        from .requestHandler import ResolveHoster  # spät: requestHandler zieht Kodi-Module
        return ResolveHoster.resolve(sUrl, noCache=noCache)

    def get(self, pIndex):
        if self.len() == 0:
            return None
        else:
            return self.listItems[pIndex]

    def add(self, pSite, pType, pLabel, pUrl, pName=None, pPlot=None, pEpisode=None, pSeason=None, pGenre=None, pQuality=None, pDuration=None, pAired=None, pYear=None, pIcon=None, pContextMenu=None, pPlayable='False', pFolder=True, pPrevious=None, pLang=None, pResolution=None, pSource=None):
        # Unsichtbare Zeichen aus Titel und Name (Vergleich in der globalen Gruppierung, Anzeige)
        pLabel = strip_invisible(pLabel)
        pName = strip_invisible(pName)
        # Qualität gehört nicht in den Titel: Auflösung (720p) und Quelle (HD, WEBRip) getrennt in die Meta.
        # pQuality bleibt als Alias für Seiten, die nur eine Angabe haben.
        if pQuality and not (pResolution or pSource):
            pResolution, pSource = split_quality(pQuality)
        pResolution = pResolution or None
        pSource = pSource or None
        # Nur das Limit zählt hier: ein mit dem letzten Versuch aufgelöster Hoster wird noch eingetragen
        if pType == 'HI' and self.hosterFull():
            self.log.debug('Hoster-Limit erreicht, verworfen: {}', pLabel)
            return
        # Ohne eigene Beschreibung: die des Elternteils aus dem Metadaten-Objekt übernehmen
        parent = _parent_meta(pPrevious)
        # Ohne eigenes Bild: das des Elternteils übernehmen (wie bei der Beschreibung)
        if not pIcon and parent.get('icon'):
            pIcon = parent['icon']
        plot_own = pPlot  # nur die eigene Beschreibung ins Metadaten-Objekt (ohne Namens-Rückfallebene)
        if not pPlot and parent.get('plot'):
            pPlot = parent['plot']
        # Hoster ohne Beschreibung: Titel des Films/der Serie (und Folgentitel) aus der Eltern-Meta,
        # nicht den Hosternamen (AUFGABEN 14ca a)
        if not pPlot and pType == 'HI' and parent.get('title'):
            pPlot = ' - '.join(v for v in (parent['title'], parent.get('sub')) if v)
        # Letzte Rückfallebene: ohne jede Beschreibung den Namen nehmen (Einträge der obersten Ebene)
        if not pPlot:
            fallback = pName if pName else pLabel
            # Zahlen (Menü-Labels wie 30500) sind keine Beschreibung
            pPlot = None if fallback is None or str(fallback).isdigit() else str(fallback)
        # Beschreibungen für die Liste auf die Meta-Länge begrenzen (volle Texte sind zu lang für die Anzeige)
        if pPlot and len(str(pPlot)) > META_PLOT_MAX:
            pPlot = str(pPlot)[:META_PLOT_MAX - 1].rstrip() + '…'
        data = Params()
        data.site        = pSite
        data.type        = pType
        data.url         = pUrl
        data.name        = pName
        data.plot        = pPlot
        data.episode     = pEpisode
        data.season      = pSeason
        data.genre       = pGenre
        data.resolution  = pResolution
        data.source      = pSource
        data.duration    = pDuration
        data.aired       = pAired
        data.year        = pYear
        data.icon        = pIcon
        data.contextMenu = pContextMenu
        data.playable    = pPlayable
        data.folder      = pFolder
        # Metadaten: flaches Objekt, das vom Elternteil über alle Ebenen bis zum Hoster und zum Player läuft
        meta = build_meta(parent, pType, pName or pLabel, plot_own, pIcon, pYear, pResolution, pSource, pSeason, pEpisode, pLang)
        # Label zentral aus den Feldern (labels.py); Sites übergeben nur den Namen. pName vor pLabel.
        data.label = entry_label(pType, pLabel if isinstance(pLabel, int) else (pName or pLabel),
                                 pSeason, pEpisode, meta)
        # Ohne Namen (Staffel, Folge ohne Titel) ist das fertige Label die letzte Rückfallebene der Beschreibung
        if not data.plot and isinstance(data.label, str) and data.label:
            data.plot = data.label
        data.meta = meta_payload(meta)
        if data.url:
            separator = '&' if '?' in data.url else '?'
            data.url = data.url + separator + 'meta=' + data.meta
            if pType == 'HI' and isinstance(pPrevious, Params):
                # Weg zurück: Parameter der Hosterliste = Film-/Folgen-Eintrag („Zuletzt gesehen“, AUFGABEN 14cb)
                origin = Params()
                origin.update(pPrevious)
                data.url = data.url + '&from=' + origin.toPayload()
        self.listItems.append(data)
        self.log.debug('ADD {}', data)
        if pType == 'HI' and self.hosterFull():
            self.log.info('Hoster-Limit {} erreicht, weitere Hoster werden übersprungen', self.hosterLimit())

    def getListItemData(self):
        return self.listItems
    
    def setListItemData(self, data):
        self.listItems = data

    def contains(self, pFieldName, pValue):
        return any(d[pFieldName] == pValue for d in self.listItems)

    def addListItemDtoElement(self, aElement):
        self.listItems.append(aElement)
    
    def addListItemDto(self, aListItemDto):
        for x in aListItemDto.getListItemData():
            self.listItems.append(x)
    
    def sort(self, attributeName):
        self.listItems = sorted(self.getListItemData(), key=lambda k: int(k[attributeName]))
# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
Globale Menüs (Neu, Filme, Serien, Genre) über alle Sites, nach dem Muster der globalen Suche:
- Einbezogen werden Sites, die aktiv sind, das Flag globalSearch haben und die Methode selbst umsetzen.
- Die Sites laufen parallel (gemeinsames Zeitlimit), die Treffer werden wie in der Suche gruppiert
  und zwischengespeichert.
- Genre ist zweistufig: Stufe 1 führt die Genre-Listen aller Sites nach Namen zusammen,
  Stufe 2 lädt das gewählte Genre bei allen Sites, die es anbieten.
"""
import re

from . import globalSearch as G
from .baseSite import BaseSite
from .cache import cCache
from .listItemdto import ListItemDTO
from .logger import Logger
from .params import Params
from .settings import Settings

CACHE_PREFIX = 'globalmenu:'
GROUP_ACTION = 'listGlobalMenuGroup'
GENRES_KEY = '@genres'

# Menüpunkt -> (Site-Methode, Einstellung, Textschlüssel, Icon)
MENUS = {
    'listNew': ('listNew', 'globalMenuNew', 31123, 'menu_neu.png'),
    'listMovie': ('listMovie', 'globalMenuMovie', 31124, 'menu_film.png'),
    'listSeries': ('listSeries', 'globalMenuSeries', 31125, 'menu_serien.png'),
    'listByGenre': ('listByGenre', 'globalMenuGenre', 31126, 'menu_genre.png'),
}

log = Logger(__name__)


def implements(cls, method):
    """True, wenn die Site die Methode selbst umsetzt (nicht nur den leeren Platzhalter aus BaseSite)."""
    own = getattr(cls, method, None)
    return own is not None and own is not getattr(BaseSite, method, None)


def selectSites(method, siteClasses=None):
    """Aktive Sites mit globalSearch-Flag, die method umsetzen."""
    if siteClasses is None:
        siteClasses = list(BaseSite.registry.values())
    return [cls for cls in G.selectSites(siteClasses) if implements(cls, method)]


def isEnabled(menu):
    """Schalter des Menüpunkts in den Einstellungen (Standard an)."""
    return Settings().getSetting(MENUS[menu][1], 'true').lower() in ('true', '1', 'yes', 'on')


def _call(method):
    def call(cls):
        p = Params()
        p.action = method
        return getattr(cls(), method)(p)
    return call


def _open(url):
    """Liste einer Site hinter einer Plugin-URL laden (Stufe 2 des Genres)."""
    def call(cls):
        p = Params()
        p.load(url)
        return cls().execute(p)
    return call


# --- Neu, Filme, Serien -------------------------------------------------------

def collect(menu, timeout=None, siteClasses=None):
    """Fragt alle passenden Sites ab, speichert die Treffer und gibt sie zurück."""
    method = MENUS[menu][0]
    classes = selectSites(method, siteClasses)
    results, _ = G._collect(classes, _call(method), timeout)
    hits = G._hits(classes, results)
    cCache().set(CACHE_PREFIX + menu, hits)
    return hits


def run(menu, timeout=None, siteClasses=None):
    """Gruppierte Ansicht eines Menüpunkts, aus dem Zwischenspeicher, sonst neu abgefragt."""
    hits = cCache().get(CACHE_PREFIX + menu)
    if not hits:
        hits = collect(menu, timeout, siteClasses)
    return G._view(hits, menu, GROUP_ACTION)


# --- Genre --------------------------------------------------------------------

def collectGenres(timeout=None, siteClasses=None):
    """Stufe 1: Genre-Listen aller Sites. Liefert {Schlüssel: {'label': Name, 'sites': {Site: URL}}}."""
    classes = selectSites('listByGenre', siteClasses)
    results, _ = G._collect(classes, _call('listByGenre'), timeout)
    genres = {}
    for hit in G._hits(classes, results):
        if hit['type'] not in ('LI', 'DI') or not hit['url']:
            continue
        key = G._norm(hit['label'])
        if not key:
            continue
        label = re.sub(r'\s*\(\d+\)\s*$', '', hit['label']).strip() or hit['label']  # Zähler „(12)“ weg
        genre = genres.setdefault(key, {'label': label, 'sites': {}})
        genre['sites'].setdefault(hit['site'], hit['url'])  # je Site der erste Eintrag
    cCache().set(CACHE_PREFIX + GENRES_KEY, genres)
    return genres


def _genres(timeout=None, siteClasses=None):
    return cCache().get(CACHE_PREFIX + GENRES_KEY) or collectGenres(timeout, siteClasses)


def genres(timeout=None, siteClasses=None):
    """Stufe 1 als Ansicht: je Genre ein Ordner „Name (n Sites)“ (ohne Zusatz bei globalShowSite=false), alphabetisch."""
    entries = []
    for key, genre in _genres(timeout, siteClasses).items():
        e = Params()
        e.type = 'DI'
        e.label = G._siteLabel(genre['label'], '%d Sites' % len(genre['sites']))
        e.url = Params().dump({'action': 'listGlobalGenre', 'key': key})
        e.icon = None
        e.plot = None
        e.playable = 'False'
        e.folder = True
        e.meta = None
        e.hideFavourite = True  # verweist auf den Zwischenspeicher, nicht auf eine Site
        entries.append(e)
    out = ListItemDTO()
    out.setListItemData(sorted(entries, key=lambda e: e.label.lower()))
    return out


def _genreTerm(key):
    return 'genre:' + key


def collectGenre(key, timeout=None, siteClasses=None):
    """Stufe 2: das Genre bei allen Sites laden, die es anbieten. Speichert und liefert die Treffer."""
    if siteClasses is None:
        siteClasses = list(BaseSite.registry.values())
    sites = _genres(timeout, siteClasses).get(key, {}).get('sites', {})
    classes = [cls for cls in siteClasses if cls.__name__ in sites]
    results = {}
    if classes:
        # je Site eine eigene URL: Aufruf über den Klassennamen zuordnen
        results, _ = G._collect(classes, lambda cls: _open(sites[cls.__name__])(cls), timeout)
    hits = G._hits(classes, results)
    cCache().set(CACHE_PREFIX + _genreTerm(key), hits)
    return hits


def genre(key, timeout=None, siteClasses=None):
    """Stufe 2 als gruppierte Ansicht."""
    term = _genreTerm(key)
    hits = cCache().get(CACHE_PREFIX + term)
    if not hits:
        hits = collectGenre(key, timeout, siteClasses)
    return G._view(hits, term, GROUP_ACTION)


# --- Gruppen ------------------------------------------------------------------

def group(term, key, siteClasses=None):
    """Gruppenansicht eines Titels mit mehreren Sites. Fehlt der Zwischenspeicher, wird das Menü neu geladen."""
    hits = cCache().get(CACHE_PREFIX + term)
    if not hits:
        if term.startswith('genre:'):
            hits = collectGenre(term[len('genre:'):], siteClasses=siteClasses)
        elif term in MENUS:
            hits = collect(term, siteClasses=siteClasses)
        else:
            hits = []
    return G.groupView(hits, key)

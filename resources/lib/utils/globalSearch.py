# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
Globale Suche: alle aktiven Sites mit globalSearch parallel fragen.
- Eindeutige Treffer (nur eine Site) verweisen direkt in die Site, Label „Titel (Site)“.
- Mehrdeutige Treffer (mehrere Sites) erscheinen einmal als „Titel (n Sites)“; die Gruppe zeigt alle Sites.
- Die Treffer werden zwischengespeichert (Laufzeit = globale Cache-Zeit), damit die Gruppe nicht neu sucht.
"""
import re
import threading
import time

from .baseSite import BaseSite, norm_title
from .cache import cCache
from .kodi import Kodi
from .listItemdto import ListItemDTO
from .logger import Logger
from .params import Params
from .requestHandler import setQuiet, setCancelEvent
from .settings import Settings

DEFAULT_TIMEOUT = 15
NEXT_PAGE_TEXT = 30600
CACHE_PREFIX = 'globalsearch:'

log = Logger(__name__)


def timeoutSetting():
    try:
        return max(1, int(Settings().getSetting('searchTimeout', str(DEFAULT_TIMEOUT))))
    except ValueError:
        return DEFAULT_TIMEOUT


def selectSites(siteClasses):
    """Nur Sites, die aktiv sind und in der globalen Suche erscheinen sollen."""
    chosen = []
    for cls in siteClasses:
        site = cls()
        if site.isActive() and site.isGlobalSearchEnabled():
            chosen.append(cls)
    return chosen


def _searchOne(cls, term):
    site = cls()
    p = Params()
    p.searchTerm = term
    return site.listSearch(p)


def _label(entry):
    text = entry.label
    if isinstance(text, int):
        text = Kodi().getLocalizedString(text)
    return str(text)


_norm = norm_title  # Vergleichsschlüssel, auch in globalMenu genutzt


def _yearOf(h):
    """Jahr aus dem Feld oder aus dem Titel, z. B. „Matrix (1999)“."""
    if h.get('year'):
        return str(h['year'])
    m = re.search(r'\((19|20)\d{2}\)', h['label'])
    return m.group(0)[1:-1] if m else None


def _collect(classes, call, timeout=None):
    """
    Ruft call(cls) für alle Klassen parallel auf (Zeitlimit gesamt). Liefert ({cls: Ergebnis}, [stumme Namen]).
    Gemeinsamer Ablauf für globale Suche und globale Menüs.
    """
    timeout = timeout or timeoutSetting()
    results = {}
    cancel = threading.Event()

    def worker(cls):
        setQuiet(True)  # Fehlerdialoge gehören zum Haupt-Thread, hier nur Log
        setCancelEvent(cancel)
        try:
            results[cls] = call(cls)
        except Exception as e:
            # Fehler ist eine Antwort (0 Treffer), keine Zeitüberschreitung: sonst meldet Kodi „Keine Antwort“
            log.error('Global {}: {}', cls.__name__, e)
            results[cls] = None

    threads = [threading.Thread(target=worker, args=(cls,), daemon=True) for cls in classes]
    for t in threads:
        t.start()
    deadline = time.time() + timeout
    for t in threads:
        t.join(max(0.0, deadline - time.time()))

    cancel.set()  # Nachzügler brechen beim nächsten Abruf ab, ihr Ergebnis wird ohnehin verworfen
    results = dict(results)  # Momentaufnahme: Nachzügler ändern die Auswertung nicht mehr
    silent = [cls.__name__ for cls in classes if cls not in results]
    if silent:
        log.warning('Global: keine Antwort im Zeitlimit von {} s: {}', timeout, ', '.join(silent))
        Kodi().executebuiltin('Notification(xOpenStream,Keine Antwort: %s)' % '; '.join(silent))
    return results, silent


def _hits(classes, results):
    """Ergebnisse je Site -> flache Trefferliste (dicts) für LI/DI und NP."""
    hits = []
    for cls in classes:
        if results.get(cls) is None:
            continue
        # Auswertung je Site getrennt: eine kaputte Antwort darf die anderen Treffer nicht verlieren
        try:
            for entry in results[cls].getListItemData():
                if entry.type == 'NP':
                    hits.append({'site': cls.__name__, 'type': 'NP', 'label': Kodi().getLocalizedString(NEXT_PAGE_TEXT),
                                 'url': entry.url, 'icon': None, 'plot': None, 'year': None})
                elif entry.type in ('LI', 'DI'):
                    hits.append({'site': cls.__name__, 'type': entry.type, 'label': _label(entry),
                                 'url': entry.url, 'icon': getattr(entry, 'icon', None),
                                 'plot': getattr(entry, 'plot', None), 'year': getattr(entry, 'year', None),
                                 'meta': getattr(entry, 'meta', None)})
        except Exception as e:
            log.error('Global {}: Antwort nicht auswertbar: {}', cls.__name__, e)
    return hits


def search(term, timeout=None, siteClasses=None):
    """Sucht bei allen ausgewählten Sites und speichert die Treffer. Gibt die Trefferliste (dicts) zurück."""
    if siteClasses is None:
        siteClasses = list(BaseSite.registry.values())
    classes = selectSites(siteClasses)
    results, _ = _collect(classes, lambda cls: _searchOne(cls, term), timeout)
    hits = _hits(classes, results)
    cCache().set(CACHE_PREFIX + term, hits)
    return hits


def _entry(hit, label, url, folder, hideFavourite=False):
    e = Params()
    # Film/Serie mit Meta bleibt LI: nur dann zeigt listItems den Gesehen-Status (AUFGABEN 14cb). Der Titel-Schlüssel
    # ist je Site gleich, darum trägt auch der Gruppen-Eintrag „x Sites“ die Meta des ersten Treffers.
    meta = hit.get('meta') if hit.get('type') == 'LI' else None
    e.type = 'LI' if meta else ('DI' if folder else hit.get('type', 'LI'))
    e.label = label
    e.url = url
    e.icon = hit.get('icon')
    e.plot = hit.get('plot')
    e.playable = 'False'
    e.folder = folder
    e.meta = meta
    # Gruppen-Einträge verweisen auf den Zwischenspeicher der Suche, nicht auf eine Site: nicht in die Favoriten
    e.hideFavourite = hideFavourite
    return e


def _is_folder(url):
    """Ordner, sobald der Eintrag eine Liste öffnet. Nur action=play ist abspielbar (sonst bleibt Kodi stehen)."""
    return 'action=play' not in (url or '')


def _groups(hits):
    """Trefferliste -> {Schlüssel: [Treffer]} für LI/DI. Gleicher Titel = eine Gruppe.
    Jahre:
    - Ein Jahr, das mindestens zwei verschiedene Sites bestätigen, ist das Hauptjahr des Titels.
      Abweichende Jahre einzelner Sites (Ausreißer) und Treffer ohne Jahr gehören dann zur Hauptgruppe.
    - Gibt es kein bestätigtes Jahr, bleibt jedes Jahr eine eigene Gruppe (z. B. Remake mit je einer Site)."""
    byTitle = {}
    for h in hits:
        if h['type'] in ('LI', 'DI'):
            byTitle.setdefault(_norm(h['label']), []).append(h)
    groups = {}
    for norm, items in byTitle.items():
        sitesByYear = {}
        for h in items:
            y = _yearOf(h)
            if y:
                sitesByYear.setdefault(y, set()).add(h['site'])
        major = sorted(y for y, s in sitesByYear.items() if len(s) >= 2)
        if not major:
            years = sorted(sitesByYear)
            if len(years) <= 1:
                groups[norm + ('|' + years[0] if years else '')] = items
                continue
            for y in years:
                groups[norm + '|' + y] = [h for h in items if _yearOf(h) == y]
            noYear = [h for h in items if not _yearOf(h)]
            if noYear:
                groups[norm] = noYear
            continue
        if len(major) == 1:
            groups[norm + '|' + major[0]] = items  # ein bestätigtes Jahr: Ausreißer und ohne Jahr dazu
            continue
        # mehrere bestätigte Jahre (Remake): je Jahr eine Gruppe, Rest zur größten
        largest = max(major, key=lambda y: len([h for h in items if _yearOf(h) == y]))
        for y in major:
            groups[norm + '|' + y] = [h for h in items if _yearOf(h) == y]
        for h in items:
            if _yearOf(h) not in major:
                groups[norm + '|' + largest].append(h)
    return groups


def _title(items):
    return items[0]['label']


def _siteLabel(title, suffix):
    """Hauptebene: „Titel (Site)“ bzw. „Titel (n Sites)“, mit globalShowSite=false nur der Titel."""
    if Settings().getSetting('globalShowSite', 'true') == 'false':
        return title
    return '%s (%s)' % (title, suffix)


def _view(hits, term, groupAction='listGlobalSearchGroup'):
    out = ListItemDTO()
    titled, nextPages = [], []
    for key, items in _groups(hits).items():
        sites = []
        for h in items:
            if h['site'] not in sites:
                sites.append(h['site'])
        if len(sites) == 1:
            h = items[0]
            titled.append(_entry(h, _siteLabel(_title(items), h['site']), h['url'], _is_folder(h['url'])))
        else:
            url = Params().dump({'action': groupAction, 'term': term, 'key': key})
            titled.append(_entry(items[0], _siteLabel(_title(items), '%d Sites' % len(sites)), url, True,
                                 hideFavourite=True))
    for h in hits:
        if h['type'] == 'NP':
            nextPages.append(_entry(h, '%s (%s)' % (h['label'], h['site']), h['url'], _is_folder(h['url'])))
    titled.sort(key=lambda e: e.label.lower())
    out.setListItemData(titled + nextPages)
    return out


def run(term, timeout=None, siteClasses=None):
    """Suche und Anzeige der Hauptebene (gruppiert). Die Treffer bleiben im Zwischenspeicher."""
    return _view(search(term, timeout, siteClasses), term)


def run_cached(term, timeout=None, siteClasses=None):
    """Wie run(), aber ohne neue Anfrage, wenn die Treffer noch im Zwischenspeicher liegen."""
    hits = cCache().get(CACHE_PREFIX + term)
    if hits:
        return _view(hits, term)
    return run(term, timeout, siteClasses)


def group(term, key, siteClasses=None):
    """Gruppenansicht: alle Sites mit einem Treffer für diesen Schlüssel. Nutzt den Zwischenspeicher."""
    hits = cCache().get(CACHE_PREFIX + term)
    if not hits:
        hits = search(term, siteClasses=siteClasses)
    return groupView(hits, key)


def groupView(hits, key):
    """Einträge einer Gruppe: je Site ein Eintrag „Titel (Site)“, immer mit Site (unabhängig von globalShowSite)."""
    items = _groups(hits).get(key, [])
    out = ListItemDTO()
    seen = set()
    entries = []
    for h in items:
        if h['site'] in seen:
            continue
        seen.add(h['site'])
        entries.append(_entry(h, '%s (%s)' % (_title(items), h['site']), h['url'], _is_folder(h['url'])))
    out.setListItemData(sorted(entries, key=lambda e: e.label.lower()))
    return out

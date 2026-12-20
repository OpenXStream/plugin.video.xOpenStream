# -*- coding: utf-8 -*-
"""
Gesehen-Status, Fortsetz-Position und „Zuletzt gesehen“ (AUFGABEN 14cb).

Kodi bucht „gesehen“ nur auf abspielbare Einträge; bei uns sind Film und Folge Ordner und der Hoster
wird mit Handle -1 gespielt. Deshalb eine eigene Ablage, Schlüssel aus der Meta (Titel, Staffel, Folge),
die vom Film/von der Folge bis zum Hoster gleich bleibt. Gespeichert über cStore (cache.py).

SPDX-License-Identifier: MIT
"""
import re
import time

from .cache import cStore
from .settings import Settings

STORE_KEY = 'watched'
WATCHED_PERCENT = 0.9   # ab hier gesehen (wie Kodi)
RESUME_MIN_SECONDS = 180  # darunter keine Fortsetz-Position (wie Kodi)
RECENT_LIMIT = 200

# Titel, der nur eine Folgen-/Staffelbezeichnung ist: der Serientitel fehlt, kein Schlüssel
_GENERIC_TITLE = re.compile(r'^\s*(folge|episode|staffel|season)\s*\d+\s*$', re.IGNORECASE)
# Felder der Meta, die nur zum Hoster gehören (nicht zum Eintrag in „Zuletzt gesehen“)
HOSTER_ONLY = ('hoster', 'lang', 'resolution', 'source')


def enabled():
    return Settings().getSetting('watchedEnabled', 'true') == 'true'


def ask_resume():
    return Settings().getSetting('watchedResumeAsk', 'true') == 'true'


def recent_menu():
    return enabled() and Settings().getSetting('recentMenu', 'true') == 'true'


def context_menu(meta_payload, is_watched, in_recent=False):
    """Kontextmenü eines Eintrags mit Schlüssel: gesehen/ungesehen; in „Zuletzt gesehen“ dazu entfernen und leeren."""
    from .kodi import Kodi
    from .params import Params
    t = Kodi().getLocalizedString
    run = lambda data: 'RunPlugin(%s)' % Params().dump(data)
    items = [(t(31134) if is_watched else t(31133),
              run({'action': 'setWatched', 'state': '0' if is_watched else '1', 'meta': meta_payload}))]
    if in_recent:
        items.append((t(31135), run({'action': 'removeRecent', 'meta': meta_payload})))
        items.append((t(31136), run({'action': 'clearRecent'})))
    return items


def _num(value):
    """Staffel/Folge als Zahl ('03' = '3' = 'E3'); ohne Ziffern der Text klein; leer bleibt leer."""
    s = str(value or '').strip()
    if not s:
        return ''
    m = re.search(r'\d+', s)
    return str(int(m.group())) if m else s.lower()


def _year(meta):
    y = str(meta.get('year') or '').strip()
    return y if y.isdigit() else ''


def key_from_meta(meta):
    """Schlüssel 'titel|staffel|folge' ohne Jahr, oder None (kein Titel, Staffel ohne Folge, Titel „Folge 3“)."""
    if not meta:
        return None
    from .baseSite import norm_title  # spät: baseSite zieht requestHandler/bs4
    title = str(meta.get('title') or '')
    if not title or _GENERIC_TITLE.match(title):
        return None
    season, episode = _num(meta.get('season')), _num(meta.get('episode'))
    if season and not episode:
        return None
    base = norm_title(title)
    if not base:
        return None
    return '%s|%s|%s' % (base, season, episode)


def decide(pos, total):
    """'watched' ab 90 %, 'resume' ab 3 Minuten, sonst None."""
    try:
        pos, total = float(pos or 0), float(total or 0)
    except (TypeError, ValueError):
        return None
    if total <= 0 or pos <= 0:
        return None
    if pos >= total * WATCHED_PERCENT:
        return 'watched'
    if pos >= RESUME_MIN_SECONDS:
        return 'resume'
    return None


class Watched(object):
    """Ablage: dict id -> Datensatz. id = Schlüssel + '|' + Jahr. Lesen einmal je Instanz (Listenaufbau),
    Änderungen lesen frisch und schreiben sofort (ein anderer Plugin-Aufruf kann dazwischen geschrieben haben)."""

    def __init__(self, store=None):
        self._store = store or cStore()
        self._data = None
        self._index = None

    # --- lesen

    def _load(self):
        data = self._store.get(STORE_KEY, {})
        return data if isinstance(data, dict) else {}

    def data(self):
        if self._data is None:
            self._data = self._load()
            self._index = None
        return self._data

    @staticmethod
    def _find_in(data, index, meta):
        base = key_from_meta(meta)
        if not base:
            return None
        ids = index.get(base, ())
        year = _year(meta)
        for rid in ids:
            if data[rid].get('year', '') == year:
                return rid
        # Jahr fehlt auf einer Seite: Liste und Hoster-Meta haben nicht immer beide eins
        for rid in ids:
            if not year or not data[rid].get('year'):
                return rid
        return None

    @staticmethod
    def _build_index(data):
        index = {}
        for rid, rec in data.items():
            index.setdefault(rec.get('key'), []).append(rid)
        return index

    def get(self, meta):
        """Datensatz zum Eintrag oder None."""
        data = self.data()
        if self._index is None:
            self._index = self._build_index(data)
        rid = self._find_in(data, self._index, meta)
        return data[rid] if rid else None

    # --- schreiben

    def _change(self, meta, fn):
        """Frisch lesen, Datensatz holen oder anlegen, fn(rec) ändern lassen, schreiben. Ohne Schlüssel: nichts."""
        base = key_from_meta(meta)
        if not base:
            return None
        data = self._load()
        rid = self._find_in(data, self._build_index(data), meta)
        if rid is None:
            rid = '%s|%s' % (base, _year(meta))
            data[rid] = {'key': base, 'year': _year(meta), 'playcount': 0, 'resume': 0, 'total': 0}
        rec = data[rid]
        if not rec.get('year') and _year(meta):
            rec['year'] = _year(meta)
        if fn(rec) is False:
            del data[rid]
        self._store.set(STORE_KEY, data)
        self._data, self._index = data, None
        return rec

    def started(self, meta, entry_payload=None, site=None):
        """Wiedergabe läuft (onAVStarted): in „Zuletzt gesehen“ aufnehmen, mit Weg zurück zum Eintrag."""
        own = {k: v for k, v in (meta or {}).items() if k not in HOSTER_ONLY}

        def fn(rec):
            rec['last_played'] = time.time()
            rec['meta'] = own
            if entry_payload:
                rec['entry'] = entry_payload
            if site:
                rec['site'] = site
        return self._change(meta, fn)

    def finished(self, meta, pos, total):
        """Wiedergabe zu Ende: gesehen ab 90 %, sonst Position ab 3 Minuten; darunter bleibt der alte Stand."""
        result = decide(pos, total)
        if not result:
            return None

        def fn(rec):
            if result == 'watched':
                rec['playcount'] = int(rec.get('playcount') or 0) + 1
                rec['resume'], rec['total'] = 0, 0
            else:
                rec['resume'], rec['total'] = int(pos), int(total)
        self._change(meta, fn)
        return result

    def set_watched(self, meta, watched=True):
        """Von Hand (Kontextmenü). Ungesehen ohne Eintrag in „Zuletzt gesehen“: Datensatz weg."""
        def fn(rec):
            rec['playcount'] = 1 if watched else 0
            rec['resume'], rec['total'] = 0, 0
            if not watched and not rec.get('last_played'):
                return False
        return self._change(meta, fn)

    def remove(self, meta):
        """Eintrag komplett löschen (auch Gesehen-Status und Position)."""
        return self._change(meta, lambda rec: False)

    def remove_recent(self):
        """„Liste leeren“: alle Datensätze aus „Zuletzt gesehen“ komplett löschen. Gibt die Anzahl zurück."""
        data = self._load()
        keep = {rid: rec for rid, rec in data.items() if not rec.get('last_played')}
        self._store.set(STORE_KEY, keep)
        self._data, self._index = keep, None
        return len(data) - len(keep)

    def recent(self, sites=None, limit=RECENT_LIMIT):
        """Neueste zuerst, höchstens limit; mit sites (Menge aktiver Site-IDs) nur Einträge dieser Sites."""
        recs = [r for r in self.data().values() if r.get('last_played') and r.get('entry')]
        if sites is not None:
            recs = [r for r in recs if r.get('site') in sites]
        recs.sort(key=lambda r: r['last_played'], reverse=True)
        return recs[:limit]

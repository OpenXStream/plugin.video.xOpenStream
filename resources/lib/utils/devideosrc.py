# -*- coding: utf-8 -*-
"""
devideosrc.co (gleiche Plattform wie meinecloud.click): Hoster eines Films oder einer Serie.

Ein Weg für Filme und Serien:
    1. GET  <host>/movie/<imdb>  bzw.  <host>/serial/<imdb>
       Die Seite trägt im Inline-Skript  token: "<b64>.<sig>"  (Nutzlast type|id|season|episode|ablauf).
    2. POST <host>/api/embed-links  JSON {type: movie|tv, id, token}
       movie -> {"ok":true, "sources":[{name, url, ...}]}
       tv    -> {"ok":true, "tv":{"seasons":[{"season_number", "episodes":[{"episode_number",
                 "title", "description", "sources":[...]}]}]}}   alle Folgen in EINEM Aufruf.
       Eine Anfrage mit falschem Typ bekommt 403.
Ist der Token einer Seite beim Ausliefern schon abgelaufen (Cache der Plattform), folgt der nächste Host aus HOSTS.
Die gefundenen Hoster werden danach über ResolveURL aufgelöst (add_hoster).

SPDX-License-Identifier: MIT
"""
import base64
import re
import time
from email.utils import parsedate_to_datetime

from .baseSite import add_hoster
from .cache import cCache
from .logger import Logger
from .requestHandler import cRequestHandler

log = Logger(__name__)

_RE_TOKEN = re.compile(r"token\s*:\s*[\"']([^\"']{16,})[\"']")
# Alle Adressformen der Plattform in einem Ausdruck: Art, ID, bei Folgen-Adressen Staffel und Folge.
# Die ID endet vor Backslash, Slash, Query oder Anführungszeichen.
_RE_URL = re.compile(r'(?:devideosrc|meinecloud)\.[a-z]+/(embed/download|custom/serial|serial|movie)/(tt\d+)'
                     r'(?:/(\d+)/(\d+))?', re.I)


def hoster_name(sName):
    """Name aus der API ohne Endung („dropload.io“ -> „dropload“), sonst „Hoster“."""
    return re.sub(r'\.[a-z]{2,4}$', '', (sName or '').strip(), flags=re.I) or 'Hoster'


def _token_fresh(sToken, now=None, margin=30):
    """True, wenn der Ablauf in der Nutzlast noch margin Sekunden nach now liegt; unlesbar -> True (die API entscheidet).
    now ist die Zeit der Antwort (Date-Header): so fällt die Seite aus dem Cache der Plattform auf, deren Token schon
    beim Ausliefern alt war, und eine Aufnahme bleibt im Replay gültig."""
    try:
        sRaw = (sToken or '').split('.', 1)[0]
        aParts = base64.b64decode(sRaw + '=' * (-len(sRaw) % 4)).decode('utf-8', 'replace').split('|')
        return int(aParts[4]) > int(now if now is not None else time.time()) + margin
    except Exception:
        return True


def _response_time(oRequest):
    """Zeitpunkt der Antwort aus dem Date-Header, None wenn keiner da ist."""
    try:
        return parsedate_to_datetime(oRequest.getResponseHeader().get('Date')).timestamp()
    except Exception:
        return None


def _is_platform(sUrl):
    return 'devideosrc' in sUrl or 'meinecloud' in sUrl


def _clean_sources(aSources):
    """Quellen der API: nur dicts mit URL, ohne Verweise auf die Plattform selbst, ohne Dubletten."""
    out, seen = [], set()
    for oSource in aSources or []:
        if not isinstance(oSource, dict):
            continue
        sUrl = (oSource.get('url') or '').strip()
        if not sUrl or _is_platform(sUrl) or sUrl in seen:
            continue
        seen.add(sUrl)
        out.append({'name': oSource.get('name') or '', 'url': sUrl})
    return out


def parse_tv(oTv):
    """'tv'-Objekt der API -> {(staffel, folge): {'title', 'description', 'sources'}}, Schlüssel als int."""
    out = {}
    if not isinstance(oTv, dict):
        return out
    for oSeason in oTv.get('seasons') or []:
        try:
            iSeason = int(oSeason.get('season_number'))
        except (TypeError, ValueError, AttributeError):
            continue
        for oEp in oSeason.get('episodes') or []:
            try:
                iEpisode = int(oEp.get('episode_number'))
            except (TypeError, ValueError, AttributeError):
                continue
            out[(iSeason, iEpisode)] = {
                'title': (oEp.get('title') or '').strip(),
                'description': (oEp.get('description') or '').strip(),
                'sources': _clean_sources(oEp.get('sources')),
            }
    return out


class Devideosrc(object):
    # Hosts der Reihe nach (gleicher Katalog). meinecloud.click war bis 10/2026 der Ausweg, liefert seit
    # spätestens 05.12.2026 auf /movie und /serial nur 404 – kostete je Fehlschlag 0,8 s ohne Nutzen.
    HOSTS = ('https://devideosrc.co',)
    API_PATH = '/api/embed-links'
    SERIES_CACHE_SECONDS = 900

    def __init__(self, imdb, kind='movie', season=None, episode=None):
        self.imdb = imdb
        self.kind = 'tv' if kind in ('tv', 'serial') else 'movie'
        # aus einer Folgen-Adresse (/custom/serial/<imdb>/<s>/<e>), sonst None
        self.season = season
        self.episode = episode

    @classmethod
    def from_url(cls, sUrl):
        """Plattform-Adresse -> Devideosrc, None wenn keine. /serial und /custom/serial sind Serien."""
        m = _RE_URL.search(sUrl or '')
        if not m:
            return None
        sKind, sImdb, sSeason, sEpisode = m.groups()
        if 'serial' not in sKind.lower():
            return cls(sImdb, 'movie')
        if sKind.lower() == 'custom/serial' and sSeason:
            return cls(sImdb, 'tv', int(sSeason), int(sEpisode))
        return cls(sImdb, 'tv')

    # ---- Plattform-Aufrufe ----

    def _request(self):
        """Token-Seite je Host, bis ein frischer Token da ist; dann EIN API-Aufruf. -> Antwort-dict (ok) oder None.
        Lehnt die API ab (meist 403: falscher Typ), wird kein weiterer Host gefragt – gleicher Katalog."""
        sPath = 'serial' if self.kind == 'tv' else 'movie'
        for sHost in self.HOSTS:
            sPage = '%s/%s/%s' % (sHost, sPath, self.imdb)
            oPage = cRequestHandler(sPage, caching=False, ignoreErrors=True)
            html = oPage.request() or ''
            m = _RE_TOKEN.search(html)
            if not m:
                log.info('devideosrc: kein Token auf {}', sPage)
                continue
            if not _token_fresh(m.group(1), _response_time(oPage)):
                log.info('devideosrc: Token auf {} abgelaufen, nächster Host', sPage)
                continue
            oRequest = cRequestHandler(sHost + self.API_PATH, caching=False, ignoreErrors=True, method='POST',
                                       data={'type': self.kind, 'id': self.imdb, 'token': m.group(1)}, jspost=True)
            oRequest.addHeaderEntry('Origin', sHost)
            oRequest.addHeaderEntry('Referer', sPage)
            oData = oRequest.requestJson()
            if isinstance(oData, dict) and oData.get('ok'):
                return oData
            log.info('devideosrc: API lehnt {}/{} ab (Status {})', self.kind, self.imdb, oRequest.getStatus())
            return None  # Typ passt nicht (403) – ein anderer Host weiß es auch nicht besser
        return None

    def movie_sources(self):
        """Quellen eines Films: [{'name', 'url'}]."""
        return _clean_sources((self._request() or {}).get('sources'))

    def series(self):
        """Alle Folgen einer Serie: {(staffel, folge): {'title', 'description', 'sources'}}; 15 min im Cache."""
        sKey = 'devideosrc:tv:%s' % self.imdb
        cache = cCache()
        out = cache.get(sKey, cacheTime=self.SERIES_CACHE_SECONDS)
        if out is not None:
            return out
        out = parse_tv((self._request() or {}).get('tv'))
        if out:
            cache.set(sKey, out)
        return out

    def episode_sources(self, season, episode):
        try:
            key = (int(season), int(episode))
        except (TypeError, ValueError):
            return []
        return (self.series().get(key) or {}).get('sources', [])

    def sources(self, season=None, episode=None):
        """Quellen dieses Eintrags: Film, oder Folge (Staffel/Folge aus den Argumenten oder der Adresse)."""
        if self.kind == 'movie':
            return self.movie_sources()
        season = season if season is not None else self.season
        episode = episode if episode is not None else self.episode
        if season is None or episode is None:
            return []
        return self.episode_sources(season, episode)

    def add_sources(self, li, pParams, siteName, seen=None, season=None, episode=None):
        """
        Quellen als HI-Einträge in li (Hoster-Limit beachtet).
        seen: optionale Menge bereits eingetragener Adressen (Dubletten), wird ergänzt.
        Gibt die Zahl der neu eingetragenen Hoster zurück.
        """
        added = 0
        for source in self.sources(season, episode):
            if li.hosterLimitReached():
                break
            sUrl = source['url']
            if seen is not None:
                if sUrl in seen:
                    continue
                seen.add(sUrl)
            if add_hoster(li, siteName, sUrl, pParams, hoster_name(source['name'])):
                added += 1
        return added


def add_sources(li, embedUrl, pParams, siteName, seen=None):
    """Kurzform für Sites mit einer Plattform-Adresse (iframe): Quellen eintragen, 0 wenn keine Adresse."""
    oSrc = Devideosrc.from_url(embedUrl)
    return oSrc.add_sources(li, pParams, siteName, seen) if oSrc else 0


def add_mirrors(li, soup, pParams, siteName, seen):
    """
    Spiegel der Seite (li[data-link], hdfilme-tv.co). Die Seite nennt sie „Sirius, Polaris, Vega …“,
    ResolveURL kennt nur die Adresse: Name und Sperrprüfung deshalb aus der URL.
    Plattform-Adressen (devideosrc) liefern ihre Hoster über die API. seen wird ergänzt.
    """
    from .requestHandler import ResolveHoster
    for oLink in soup.select('[data-link]'):
        if li.hosterLimitReached():
            break
        sUrl = (oLink.get('data-link') or '').strip()
        if not sUrl.startswith('http') or sUrl in seen:
            continue
        seen.add(sUrl)
        if _RE_URL.search(sUrl):
            add_sources(li, sUrl, pParams, siteName, seen)
        else:
            add_hoster(li, siteName, sUrl, pParams, ResolveHoster.nameFromUrl(sUrl), blockBy='url')

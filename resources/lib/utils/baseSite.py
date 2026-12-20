# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
"""

# __lib__/__utils__/baseSite.py

from .logger import Logger
from .settings import Settings
from .listItemdto import ListItemDTO
from .params import Params
from .requestHandler import cRequestHandler, ResolveHoster, REQUEST_ERRORS
from bs4 import BeautifulSoup
from urllib.parse import urljoin
import json
import re


def norm_title(title):
    """Vergleichsschlüssel: ohne Zusätze in () und [], ohne Typ-Wort, Groß-/Kleinschreibung, ohne Satzzeichen."""
    t = re.sub(r'\[[^\]]*\]|\([^)]*\)', ' ', str(title or ''))
    t = re.sub(r'\s+(film|serie)\s*$', '', t.strip(), flags=re.IGNORECASE)
    return re.sub(r'[\W_]+', '', t.lower())


def next_payload(html):
    """Text aller Next.js-Skripte (self.__next_f) mit aufgelösten Anführungszeichen."""
    soup = BeautifulSoup(html or '', 'html.parser')
    text = ''.join(sc.string or '' for sc in soup.select('script') if 'self.__next_f' in (sc.string or ''))
    return text.replace('\\"', '"')


def add_hoster(li, siteName, sUrl, pParams, sName=None, blockBy='name', **kwargs):
    """
    Einen Hoster als HI-Eintrag in li eintragen, mit aufgelöstem Link. Gibt True zurück, wenn ein Eintrag entstand.
    Gesperrt wird nach Name (Standard) oder nach URL (blockBy='url'): ResolveURL kennt die Adresse
    mancher Hoster nicht, der Name passt. Das Hoster-Limit wird vor dem Auflösen geprüft.
    """
    if not sUrl or li.hosterLimitReached():
        return False
    sName = sName or ResolveHoster.nameFromUrl(sUrl)
    if ResolveHoster.isBlockedHoster(sName if blockBy == 'name' else sUrl)[0]:
        return False
    link = li.resolveHoster(sUrl)
    if not link:
        return False
    li.add(siteName, 'HI', sName, Params().dump({'action': 'play', 'url': link}),
           pName=sName, pFolder=False, pPrevious=pParams, **kwargs)
    return True

# Tests: auf jeder Ebene werden so viele Einträge der Reihe nach probiert, bis einer bis zum
# Hoster führt. Ein neuer Film ohne Hoster oder eine Serie mit nur gesperrten Hostern soll die
# Prüfung nicht scheitern lassen (AUFGABEN 14bf; seit 07.12.2026 auf allen Ebenen, Nutzer).
ENTRY_TRIES = 3


def entry_tries(site):
    """Versuche je Ebene: ENTRY_TRIES, oder PROBE_LIMIT der Site, wenn sie mehr erlaubt."""
    return max(ENTRY_TRIES, getattr(site, 'PROBE_LIMIT', 1))


class BaseSite(object):
    registry = {}

    # Mehr Versuche je Ebene als ENTRY_TRIES für Sites mit vielen Einträgen ohne Hoster
    # (serienstream: 8). Wirkt über entry_tries(); kleinere Werte als ENTRY_TRIES haben keine Wirkung.
    PROBE_LIMIT = 1

    # Tages-Check: Schema der Startseite (https://<domain>/). Sites ohne TLS setzen 'http'.
    CHECK_SCHEME = 'https'

    def __init__(self):
        self.log = Logger(self.__class__.__name__)
        self.settings = Settings(site=self.__class__.__name__)

    def firstWorking(self, items, check, limit=None):
        """Erster Eintrag aus items, für den check(entry) truthy ist; höchstens limit Versuche. Sonst None."""
        limit = self.PROBE_LIMIT if limit is None else limit
        for entry in items.getListItemData()[:limit]:
            if check(entry):
                return entry
        return None

    def __init_subclass__(cls, **kwargs):
        super(BaseSite, cls).__init_subclass__(**kwargs)
        BaseSite.registry[cls.getId()] = cls

    @classmethod
    def getId(cls):
        return cls.__name__.lower()

    def getName(self):
        return self.__class__.__name__

    def getIcon(self):
        return "%s.png" % self.__class__.__name__.lower()

    def resolveHoster(self, pUrl, noCache=False):
        """Resolve a hoster URL through the shared ResolveHoster hook."""
        return ResolveHoster.resolve(pUrl, noCache=noCache)

    def keepMatching(self, li, term):
        """Suchtreffer ohne den Suchbegriff im Titel entfernen (Seiten, die nach einzelnen Wörtern suchen).
        Vergleich über norm_title, Weiter-Einträge (NP) bleiben."""
        key = norm_title(term)
        if key:
            li.listItems = [x for x in li.listItems if x.type == 'NP' or key in norm_title(x.name or x.label)]
        return li

    def addHoster(self, li, sUrl, pParams, sName=None, blockBy='name', **kwargs):
        """Hoster-Eintrag für eine (auch relative) Adresse, siehe add_hoster."""
        return add_hoster(li, self.getName(), self.toAbsUrl(sUrl), pParams, sName, blockBy, **kwargs)

    def isUserActive(self):
        """Vom Nutzer aktiviert (Einstellung active)."""
        return self.settings.getSiteSetting("active", "true").lower() in ("true", "1", "yes", "on")

    def isBroken(self):
        """Vom Tages-Check als kaputt markiert (Einstellung isBroken)."""
        return self.settings.getSiteSetting("isBroken", "false").lower() in ("true", "1", "yes", "on")

    def setBroken(self, broken):
        self.settings.setSiteSetting("isBroken", "true" if broken else "false")

    def isActive(self):
        """Aktiv nur, wenn der Nutzer sie aktiviert hat und der Check sie nicht als kaputt markiert."""
        return self.isUserActive() and not self.isBroken()

    def domainCandidates(self):
        """Aktuelle Domain zuerst, danach alle DOMAINS ohne Duplikate."""
        out = [self.getDomain()]
        for d in getattr(self.__class__, "DOMAINS", []):
            if d and d not in out:
                out.append(d)
        return out

    def withDomain(self, domain):
        """Setzt die Domain in den Einstellungen und liefert eine frische Instanz dafür."""
        self.settings.setSiteSetting("domain", domain)
        return self.__class__()

    def isGlobalSearchEnabled(self):
        return self.settings.getSiteSetting("globalSearch", "true").lower() in ("true", "1", "yes", "on")

    def schemeFor(self, domain):
        """Schema einer Domain: IP-Adressen ohne gültiges Zertifikat über http, sonst CHECK_SCHEME."""
        import re
        if re.match(r'^\d{1,3}(\.\d{1,3}){3}(:\d+)?$', str(domain or '')):
            return 'http'
        return self.CHECK_SCHEME

    def getDomain(self):
        """Return the configured domain, or the first fallback from DOMAINS."""
        from urllib.parse import urlparse

        configured = self.settings.getSiteSetting('domain', '')
        domains = getattr(self.__class__, 'DOMAINS', [])

        for domain in [configured] + list(domains):
            if not domain:
                continue
            domain = str(domain).strip()
            if '://' in domain:
                domain = urlparse(domain).netloc
            else:
                domain = urlparse('//' + domain).netloc or domain
            domain = domain.split('/')[0].strip().lower()
            if domain:
                return domain

        return ''

    # ---------------------------------------------------------------------------

    def execute(self, pParams):
        return getattr(self, pParams.action)(pParams)

    def listMenu(self, pParams):
        pass

    def listNew(self, pParams):
        pass

    def listCinema(self, pParams):
        pass

    def listMovie(self, pParams):
        pass

    def listSeries(self, pParams):
        pass

    def listSearch(self, pParams):
        pass

    # -----------------------------------------------------------------------------
    # Abruf-Helfer: Sites rufen den RequestHandler nur hierüber auf (fetch, fetchJson, initSoap, initJson,
    # redirectTarget). fetch nur, wo der Text roh gebraucht wird (Regex, next_payload, eigene Parser).
    # Standardwerte wie cRequestHandler(url) - sonst ändern sich Replay-Schlüssel und Cache.

    @staticmethod
    def newRequest(url, caching=True, method='GET', data=None, headers=None, ignoreErrors=False,
                   bypass_dns=False, jspost=False):
        request = cRequestHandler(url, caching=caching, ignoreErrors=ignoreErrors, method=method, data=data,
                                  jspost=jspost, bypass_dns=bypass_dns)
        for sKey, sValue in (headers or {}).items():
            request.addHeaderEntry(sKey, sValue)
        return request

    def fetch(self, url, caching=True, method='GET', data=None, headers=None, ignoreErrors=False,
              bypass_dns=False, jspost=False):
        """Seite als Text. Fehler (Fehlertext des RequestHandlers, Ausnahme) geben '' - der Grund steht
        im Log, der Status bleibt über request.getStatus() lesbar. Liefert (text, request)."""
        request = self.newRequest(url, caching, method, data, headers, ignoreErrors, bypass_dns, jspost)
        try:
            response = request.request()
        except Exception as e:
            self.log.error('fetch - Abruf fehlgeschlagen {} {}', url, e)
            return '', request
        if response in REQUEST_ERRORS:
            self.log.debug('fetch - {} (Status {}) für {}', response, request.getStatus(), url)
            return '', request
        return response or '', request

    def redirectTarget(self, url, referer):
        """Ziel-URL einer Weiterleitung (Hoster-Link), None bei Fehler. Ein toter Link öffnet keinen Dialog."""
        _, request = self.fetch(url, caching=False, ignoreErrors=True,
                                headers={'Referer': referer, 'Upgrade-Insecure-Requests': '1'})
        sRealUrl = request.getRealUrl()
        self.log.debug('redirectTarget {} -> {}', url, sRealUrl)
        return sRealUrl or None

    def initSoap(self, marker, pParams, pUrl=None, caching=True, **kwargs):
        """Wie fetch (gleiche Optionen als kwargs), dazu Soup. Liefert (li, soup, url, request, text)."""
        self.log.debug('{} {}', marker, pParams)
        li = ListItemDTO()
        url = pUrl if pUrl is not None else pParams.url
        response, request = self.fetch(url, caching=caching, **kwargs)
        soup = BeautifulSoup(response, 'html.parser')
        return li, soup, url, request, response

    def soapText(self, oElement, sSelector=None, strip=True):
        o = oElement.select_one(sSelector) if sSelector else oElement
        if o is None:
            self.log.debug('soapText - element not found: {}', sSelector)
            return None
        return o.get_text(strip=strip)

    def soapAttr(self, oElement, sSelector=None, sAttr=None, strip=True):
        o = oElement.select_one(sSelector) if sSelector else oElement
        if o is None:
            self.log.debug('soapAttr - element not found: {}', sSelector)
            return None
        val = o.get(sAttr)
        if val is None:
            self.log.debug('soapAttr - attribute not found: {} on {}', sAttr, sSelector)
            return None
        return val.strip() if strip else val

    def fetchJson(self, url, caching=True, **kwargs):
        """Wie fetch (gleiche Optionen als kwargs), dazu JSON. Liefert (data, request); data ist None bei
        Fehler, Sperre oder kaputtem JSON. Der Rohtext steht in request.lastContent."""
        text, request = self.fetch(url, caching=caching, **kwargs)
        request.lastContent = text
        if not text:
            return None, request
        try:
            return json.loads(text), request
        except ValueError as e:
            self.log.error('fetchJson - kein gültiges JSON ({}) {}', str(e)[:80], url)
            return None, request

    def initJson(self, marker, pParams, pDomain=None, pReferer=None, pOrigin=None, caching=True, pPostData=None,
                 pUrl=None, **kwargs):
        """Wie initSoap, aber JSON. Host/Referer/Origin als Header, pPostData als jspost-POST.
        Weitere fetch-Optionen als kwargs. Liefert (li, data, url, request, text)."""
        self.log.debug('{} {}', marker, pParams)
        li = ListItemDTO()
        url = pUrl if pUrl is not None else pParams.url
        headers = {k: v for k, v in (('Host', pDomain), ('Referer', pReferer), ('Origin', pOrigin)) if v}
        headers.update(kwargs.pop('headers', None) or {})
        if pPostData:
            # caching bleibt beim POST auf dem Standard wie bisher (Replay-Schlüssel)
            data, request = self.fetchJson(url, method='POST', data=pPostData, jspost=True, headers=headers, **kwargs)
        else:
            data, request = self.fetchJson(url, caching=caching, headers=headers, **kwargs)
        return li, data, url, request, request.lastContent

    def jsonText(self, oElement, sSelector=None, strip=True):
        o = oElement
        if sSelector:
            for sKey in sSelector.split('.'):
                if isinstance(o, list):
                    if not sKey.isdigit() or int(sKey) >= len(o):
                        self.log.debug('jsonText - index not found: {}', sSelector)
                        return None
                    o = o[int(sKey)]
                elif isinstance(o, dict):
                    if sKey not in o:
                        self.log.debug('jsonText - key not found: {}', sSelector)
                        return None
                    o = o[sKey]
                else:
                    self.log.debug('jsonText - path invalid: {}', sSelector)
                    return None

        if o is None or o == '':
            self.log.debug('jsonText - value empty: {}', sSelector)
            return None

        sText = str(o)
        return sText.strip() if strip else sText

    # -----------------------------------------------------------------------------
    
    def toAbsUrl(self, sUrl, sHost=None):
        """Absolute Adresse aus einem Link: schema-relativ (//), pfad-relativ (/, ./, ../, ?) oder Dateiname."""
        if not sUrl:
            return None
        sUrl = sUrl.strip()
        if sUrl.startswith('//'):
            return 'https:' + sUrl
        if sUrl.startswith('http'):
            return sUrl
        return urljoin((sHost or self.URL_MAIN).rstrip('/') + '/', sUrl)
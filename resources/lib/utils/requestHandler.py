# -*- coding: utf-8 -*-
# Python 3

import time
import xbmc
import xbmcgui
import os
import hashlib
import json
import traceback
import ssl
import certifi
import socket
import zlib
import datetime
import http.client
import threading


_insecure_ssl = {'context': None}


def _insecureSslContext():
    """SSL-Kontext ohne Zertifikatsprüfung, einmal je Prozess gebaut (ca. 39 ms je Aufbau)."""
    if _insecure_ssl['context'] is None:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        _insecure_ssl['context'] = context
    return _insecure_ssl['context']


_resolver_lock = threading.Lock()
_resolver_state = {'loaded': False, 'module': None}


def _resolver():
    """
    resolveurl erst beim ersten Bedarf laden. Beim Modulimport kostet es bei jedem Addon-Aufruf rund 640 ms,
    auch bei Menüs und Listen, die es gar nicht brauchen. Ergebnis wird je Prozess gemerkt; None bei fehlendem Modul.
    """
    if not _resolver_state['loaded']:
        with _resolver_lock:
            if not _resolver_state['loaded']:
                try:
                    import resolveurl
                    _resolver_state['module'] = resolveurl
                except ImportError:
                    _resolver_state['module'] = None
                _resolver_state['loaded'] = True
    return _resolver_state['module']
#try:
#    import resolveurl as resolver
#except ImportError:
#    import urlresolver as resolver
from .kodi import Kodi
from .settings import Settings
from .logger import Logger
from .cache import cCache



from urllib.parse import quote, urlencode, urlparse, quote_plus
from urllib.error import HTTPError, URLError
from urllib.request import HTTPHandler, HTTPSHandler, Request, HTTPCookieProcessor, build_opener, urlopen, HTTPRedirectHandler
from http.cookiejar import LWPCookieJar
from http.client import HTTPException
from random import choice

# Prüfmodus pro Thread (Tages-Check): Hoster nicht auflösen. Wirkt nur im Check-Thread,
# eine Wiedergabe im Kodi-Hauptthread bleibt unberührt.
_check_mode = threading.local()


def set_check_mode(on):
    _check_mode.on = bool(on)

# Texte, die request() bei Fehlern statt einer Antwort zurückgibt
# Gesperrte Hoster: nur im Code gepflegt (keine Einstellung mehr). Abgleich per Teilstring mit Name oder Domain.
BLOCKED_HOSTERS = ('flashx', 'streamlare', 'evoload', 'hd-stream', 'vivo', 'supervideo', 'superplayer', 'dropload', 'dr0pstream')  # supervideo: 403 bei der Wiedergabe (Token an IP gebunden); dropload: ResolveURL verlangt einen 2Captcha-Schlüssel
HOSTER_LINK_CACHE_SECONDS = 30 * 60  # Hoster-Links laufen nach ca. 2 h ab, gecacht nur kurz
REQUEST_ERRORS = ('DDOS GUARD SCHUTZ', 'CLOUDFLARE-SCHUTZ AKTIV', 'SEITE NICHT ERREICHBAR', 'URL FEHLER', 'TIMEOUT')


_quiet = threading.local()
_cancel = threading.local()  # Abbruchsignal je Worker-Thread (globale Suche nach dem Zeitlimit)
_openerLock = threading.Lock()  # persistent_openers/-cookiejars werden von Worker-Threads (globale Suche) geteilt
_monitor = {'instance': None}  # xbmc.Monitor einmal je Prozess


def setQuiet(on):
    """Thread-lokal: Worker-Threads zeigen keine Fehlerdialoge, nur Log."""
    _quiet.on = bool(on)


def setCancelEvent(event):
    """Thread-lokal: ist das Ereignis gesetzt, liefert request() sofort '' statt weiter abzurufen."""
    _cancel.event = event


def _isCancelled():
    event = getattr(_cancel, 'event', None)
    return event is not None and event.is_set()


class RequestAborted(Exception):
    """Abruf abgebrochen (globale Suche nach dem Zeitlimit oder Kodi wird beendet) - kein Fehler."""


class CuiiBlocked(URLError):
    """Weiterleitung auf die CUII-Sperrseite; der Hinweis wurde schon angezeigt."""


def _dialogOk(title, msg):
    if getattr(_quiet, 'on', False):
        return
    xbmcgui.Dialog().ok(title, msg)


class ResolveHoster:

    _session = None

    @staticmethod
    def is_404(url):
        # Eine Session für alle Prüfungen: Zertifikatsliste nur einmal laden (sonst ~0,26 s je Aufruf),
        # Verbindungen je Host wiederverwenden
        import requests
        if ResolveHoster._session is None:
            ResolveHoster._session = requests.Session()
        session = ResolveHoster._session
        try:
            response = session.head(url, allow_redirects=True, timeout=10)
            if response.status_code == 405:
                response = session.get(url, stream=True, timeout=10)
                response.close()
            return response.status_code == 404
        except requests.RequestException:
            return False


    @staticmethod
    def resolve(pUrl, noCache=False):
        log = Logger(__name__)
        if getattr(_check_mode, 'on', False):
            # Tages-Check: nur prüfen, ob ein Hoster-Eintrag existiert, nicht auflösen (spart Anfragen)
            return pUrl
        cache = cCache()
        cachedLink = None if noCache else cache.get(pUrl, cacheTime=HOSTER_LINK_CACHE_SECONDS)
        if cachedLink:
            log.debug("resolved cached link {} → {}", pUrl, cachedLink)
            return cachedLink
        try:
            link = _resolver().resolve(pUrl)  # ohne resolveurl: AttributeError, wird unten geloggt
            #if ResolveHoster.is_404(link):
            #    return None
            log.debug("resolved {} → {}", pUrl, link)
            if not noCache:
                cache.set(pUrl, link)
            return link
        except Exception as e:
            log.error("Fehler beim Auflösen von {}: {}", pUrl, e)
            return None

    @staticmethod
    def isBlockedHoster(domain, checkResolver=True ):
        logger = Logger(__name__)
        domain = urlparse(domain).path if urlparse(domain).hostname == None else urlparse(domain).hostname
        for i in BLOCKED_HOSTERS:
            if i in domain.lower() or i.split('.')[0] in domain.lower(): return True, domain
        if checkResolver:   # Überprüfung in resolveUrl
            mod = _resolver()
            # Ohne resolveurl nicht als gesperrt werten: die Auflösung scheitert dann sauber mit Log
            if mod is not None and mod.relevant_resolvers(domain=domain) == []:
                logger.warning('In resolveUrl no domain for url: %s' % domain)
                return True, domain    # Domain nicht in resolveUrl gefunden
        return False, domain

    @staticmethod
    def nameFromUrl(url):
        """Hostname ohne Endung als Name, z. B. https://www.fsst.com/x -> Fsst."""
        from .parser import Parser
        return Parser.urlparse(url).split('.')[0].strip()

class IPHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host, ip=None, port=None, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, context=None):
        self.context = context
        # If an IP is provided, connect to it rather than the resolved host.
        self.ip = ip
        self.actual_host = host  # original hostname for SNI and Host header
        super().__init__(host if not ip else ip, port, timeout=timeout, context=context)

    def connect(self):
        # Create a socket connection to the provided IP (if any)
        if self.ip:
            self.sock = self._create_connection((self.ip, self.port), self.timeout)
            #if self._tunnel_host:
            #    self._tunnel()
            # Wrap the socket with our SSL context using the actual host for SNI.
            self.sock = self.context.wrap_socket(self.sock, server_hostname=self.actual_host)
        else:
            super().connect()

class CustomSecureHTTPSHandler(HTTPSHandler):
    def __init__(self, ip=None):
        # Create an SSL context with certifi's CA bundle.
        context = ssl.create_default_context(cafile=certifi.where())
        # If an IP is provided, disable hostname checking (since we'll verify using SNI later).
        context.check_hostname = False if ip else True
        context.verify_mode = ssl.CERT_REQUIRED
        self.ip = ip
        self.context = context
        super().__init__(context=context)

    def https_open(self, req):
        # Extract the hostname from the request URL.
        parsed = urlparse(req.full_url)
        host = parsed.hostname
        # Define a connection factory that returns an IPHTTPSConnection
        def connection_factory(*args, **kwargs):
            return IPHTTPSConnection(host, ip=self.ip, timeout=req.timeout, context=self.context)
        return self.do_open(connection_factory, req)


class RedirectFilter(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        if Settings().getSetting('bypassDNSlock', 'false') != 'true':
            if 'notice.cuii' in newurl:
                _dialogOk(Kodi().getLocalizedString(30265), Kodi().getLocalizedString(30260) + '\n' + Kodi().getLocalizedString(30261))
                # Ausnahme statt None: sonst wirft urllib HTTPError 302 und request() zeigt einen zweiten Dialog
                raise CuiiBlocked('CUII-Sperre: ' + newurl)
        return HTTPRedirectHandler.redirect_request(self, req, fp, code, msg, hdrs, newurl)

class cRequestHandler:
    # Opener je (Domain, ssl_verify, IP), Cookie-Sammlung je Cookie-Datei - beide je Prozess wiederverwendet
    persistent_openers = {}
    persistent_cookiejars = {}
    logger = Logger(__name__)

    @staticmethod
    def RandomUA():
        #Random User Agents aktualisiert 20.03.2026
        FF_USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:148.0) Gecko/20100101 Firefox/148.0'
        OPERA_USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36 OPR/129.0.0.0'
        ANDROID_USER_AGENT = 'Mozilla/5.0 (Linux; Android 15; SM-S938U Build/AP3A.241005.015; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/146.0.0.0 Mobile Safari/537.36'
        EDGE_USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36 Edg/145.0.0.0'
        CHROME_USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36'
        SAFARI_USER_AGENT = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Safari/605.1.15'

        _User_Agents = [FF_USER_AGENT, OPERA_USER_AGENT, EDGE_USER_AGENT, CHROME_USER_AGENT, SAFARI_USER_AGENT]
        return choice(_User_Agents)

    @staticmethod
    def sessionUA(today=None):
        """
        Ein User-Agent je Tag: bleibt über alle Abrufe des Tages gleich (Token-Abläufe, die den
        UA an die Sitzung binden), wechselt am nächsten Tag. Gespeichert in requestUA/requestUADate.
        """
        today = today or datetime.date.today().isoformat()
        settings = Settings()
        ua = settings.getSetting('requestUA', '')
        if ua and settings.getSetting('requestUADate', '') == today:
            return ua
        ua = cRequestHandler.RandomUA()
        settings.setSetting('requestUA', ua)
        settings.setSetting('requestUADate', today)
        return ua

    def __init__(self, sUrl, caching=True, ignoreErrors=False, method='GET', data=None, compression=True, jspost=False, ssl_verify=False, bypass_dns=False):
        self._sUrl = self.__cleanupUrl(sUrl)
        self._sRealUrl = ''
        self._USER_AGENT = self.sessionUA()
        self._aParameters = {}
        self._headerEntries = {}
        self._profilePath = Kodi().getAddonDataPath()
        self._cookiePath = ''
        self._Status = ''
        self._sResponseHeader = ''
        self._ssl_verify = ssl_verify
        self._bypass_dns = bypass_dns
        self.ignoreDiscard(False)
        self.ignoreExpired(False)
        self.caching = caching
        self.method = method
        self.data = data
        self.ignoreErrors = ignoreErrors
        self.compression = compression
        self.jspost = jspost
        self.requestTimeout = int(Settings().getSetting('requestTimeout', 10))
        # Gesamtdauer für das Lesen einer Antwort; requestTimeout gilt nur je Lesevorgang
        self.requestTotalTimeout = int(Settings().getSetting('requestTotalTimeout', 60))
        self.bypassDNSlock = (Settings().getSetting('bypassDNSlock', 'false') == 'true')
        self.removeBreakLines(True)
        self.removeNewLines(True)
        self.__setDefaultHeader()
        self.__setCookiePath()
        self.cache = cCache()
        self.lastContent = None  # Roh-Antwort des letzten requestJson()-Aufrufs

    def getStatus(self):
        return self._Status

    def removeNewLines(self, bRemoveNewLines):
        self.__bRemoveNewLines = bRemoveNewLines

    def removeBreakLines(self, bRemoveBreakLines):
        self.__bRemoveBreakLines = bRemoveBreakLines

    def addHeaderEntry(self, sHeaderKey, sHeaderValue):
        self._headerEntries[sHeaderKey] = sHeaderValue

    def getHeaderEntry(self, sHeaderKey):
        if sHeaderKey in self._headerEntries:
            return self._headerEntries[sHeaderKey]

    def addParameters(self, key, value, Quote=False):
        self._aParameters[key] = value if not Quote else quote(str(value))

    def getResponseHeader(self):
        return self._sResponseHeader

    def getRealUrl(self):
        return self._sRealUrl

    def getRequestUri(self):
        return self._sUrl + '?' + urlencode(self._aParameters)

    def __setDefaultHeader(self):
        self.addHeaderEntry('User-Agent', self._USER_AGENT)
        self.addHeaderEntry('Accept-Language', 'de,en-US;q=0.7,en;q=0.3')
        self.addHeaderEntry('Accept', 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8')
        if self.compression:
            self.addHeaderEntry('Accept-Encoding', 'gzip, deflate')
        self.addHeaderEntry('Connection', 'keep-alive')
        self.addHeaderEntry('Keep-Alive', 'timeout=5')
        # Sec-Fetch-* nur für Chromium- und Firefox-Agents (die senden sie). Ein Safari-UA bekommt keine.
        if 'Chrome' in self._USER_AGENT or 'Firefox' in self._USER_AGENT:
            if self.method == 'POST' or self.jspost:
                # Abruf aus der Seite heraus (fetch/XHR)
                self.addHeaderEntry('Sec-Fetch-Dest', 'empty')
                self.addHeaderEntry('Sec-Fetch-Mode', 'cors')
                self.addHeaderEntry('Sec-Fetch-Site', 'same-origin')
            else:
                # Seitenaufruf (Navigation)
                self.addHeaderEntry('Sec-Fetch-Dest', 'document')
                self.addHeaderEntry('Sec-Fetch-Mode', 'navigate')
                self.addHeaderEntry('Sec-Fetch-Site', 'none')
                self.addHeaderEntry('Sec-Fetch-User', '?1')

    @staticmethod
    def __getDefaultHandler(ssl_verify, ip=None):
        if ip:
            return [CustomSecureHTTPSHandler(ip=ip)]    
        elif ssl_verify:
            return [CustomSecureHTTPSHandler()]
        else:
            return [HTTPSHandler(context=_insecureSslContext())]

    @staticmethod
    def __cleanupUrl(url):
        #p = urlparse(url)
        #if p.query:
        #    query = quote_plus(p.query).replace('%3D', '=').replace('%26', '&')
        #    p = p._replace(query=p.query.replace(p.query, query))
        #else:
        #    path = quote_plus(p.path).replace('%2F', '/').replace('%26', '&').replace('%3D', '=')
        #    p = p._replace(path=p.path.replace(p.path, path))
        #return p.geturl()
        return url
    
    @staticmethod
    def abortRequested():
        """Kodi wird beendet. Nur ein echtes True zählt (im Test ist xbmc ein MagicMock)."""
        try:
            if _monitor['instance'] is None:
                _monitor['instance'] = xbmc.Monitor()
            return _monitor['instance'].abortRequested() is True
        except Exception:
            return False

    @staticmethod
    def readBody(oResponse, deadline, blockSize=65536):
        """Liest die Antwort blockweise. TimeoutError, wenn die Frist (time.monotonic) abläuft,
        RequestAborted bei Abbruch - ein tröpfchenweise sendender Server hält sonst ewig."""
        aParts = []
        while True:
            if _isCancelled() or cRequestHandler.abortRequested():
                raise RequestAborted()
            if time.monotonic() > deadline:
                raise TimeoutError('Gesamt-Zeitlimit überschritten')
            sBlock = oResponse.read(blockSize)
            if not sBlock:
                return b''.join(aParts)
            aParts.append(sBlock)

    def _getCookieJar(self):
        """Eine Cookie-Sammlung je Cookie-Datei und Prozess; beim ersten Zugriff aus der Datei geladen.
        Der Opener schreibt neue Cookies hinein, request() speichert sie danach."""
        with _openerLock:
            cookieJar = cRequestHandler.persistent_cookiejars.get(self._cookiePath)
            if cookieJar is None:
                cookieJar = LWPCookieJar(filename=self._cookiePath)
                try:
                    cookieJar.load(ignore_discard=self.__bIgnoreDiscard, ignore_expires=self.__bIgnoreExpired)
                except Exception as e:
                    self.logger.debug(e)
                cRequestHandler.persistent_cookiejars[self._cookiePath] = cookieJar
            return cookieJar

    def _getOpener(self, ip_override):
        """Opener je Domain, ssl_verify und IP - sonst bestimmt der erste Abruf die Einstellungen aller weiteren."""
        key = (urlparse(self._sUrl).netloc, bool(self._ssl_verify), ip_override)
        cookieJar = self._getCookieJar()
        with _openerLock:
            opener = cRequestHandler.persistent_openers.get(key)
            if opener is None:
                handlers = self.__getDefaultHandler(self._ssl_verify, ip_override)
                handlers += [HTTPHandler(), HTTPCookieProcessor(cookiejar=cookieJar), RedirectFilter()]
                opener = build_opener(*handlers)
                cRequestHandler.persistent_openers[key] = opener
            return opener

    def request(self):
        if _isCancelled() or self.abortRequested():
            self.logger.debug('%s', 'Abruf abgebrochen: ' + self._sUrl)
            return ''
        if self.caching and self.method == 'GET' and self.data is None:
            sContent = self.cache.get(self.getRequestUri())
            if sContent:
                self._Status = '200'
                return sContent
        else:
            self.logger.info('-> [requestHandler]: read html for %s' % self.getRequestUri())

        # nur ausführen wenn der übergabeparameter und die konfiguration passen
        if self._bypass_dns and self.bypassDNSlock:
            ### DNS lock bypass
            ip_override = self.__doh_request(self._sUrl)
            ### DNS lock bypass
        else:
            ip_override = None

        opener = self._getOpener(ip_override)
        cookieJar = self._getCookieJar()
        sUrl = self._sUrl

        # Prepare parameters for GET/POST
        if self.method == 'POST':
            if self.data is not None:
                if isinstance(self.data, dict):
                    # Use JSON or form data based on jspost flag
                    if self.jspost:
                        sParameters = json.dumps(self.data).encode()
                    else:
                        sParameters = urlencode(self.data).encode()
                elif isinstance(self.data, str):
                    sParameters = self.data.encode()
                else:
                    sParameters = self.data
            else:
                sParameters = None
        else:
            # GET hat keinen Body (urllib machte daraus sonst einen POST): Parameter an die URL
            sParameters = None
            if self._aParameters:
                sUrl += ('&' if '?' in sUrl else '?') + urlencode(self._aParameters, True)

        oRequest = Request(sUrl, sParameters if sParameters and len(sParameters) > 0 else None, method=self.method)

        for key, value in self._headerEntries.items():
            oRequest.add_header(key, value)
        
        if self.method == 'POST' and 'Content-Type' not in self._headerEntries:
            if self.jspost:
                oRequest.add_header('Content-Type', 'application/json')
            else:
                oRequest.add_header('Content-Type', 'application/x-www-form-urlencoded')
        elif self.jspost:
            oRequest.add_header('Content-Type', 'application/json')
        
        tStart = time.monotonic()
        try:
            # Zeitlimit je Abruf statt socket.setdefaulttimeout (das galt für den ganzen Kodi-Prozess)
            oResponse = opener.open(oRequest, timeout=self.requestTimeout)
        except CuiiBlocked as e:
            self.logger.error('-> [requestHandler]: %s Url: %s' % (e.reason, self._sUrl))
            return 'URL FEHLER'
        except HTTPError as e:
            if e.code >= 400:
                self._Status = str(e.code)
                try:  # Fehlerseite mit derselben Frist lesen
                    data = self.readBody(e, tStart + self.requestTotalTimeout)
                except (OSError, HTTPException, RequestAborted):
                    data = b''
                if 'DDOS-GUARD' in str(data):
                    # Nur Befund, keine Umgehung des Bot-Schutzes (wie bei Cloudflare)
                    if not self.ignoreErrors:
                        msg = 'Die angeforderte Seite (%s) ist durch DDoS-Guard geschützt.' % urlparse(self._sUrl).netloc
                        msg += '\nDer Zugriff ist deshalb blockiert.'
                        msg += '\n\nBitte versuchen Sie es später erneut oder prüfen Sie die Webseite im Browser.'
                        _dialogOk('DDoS-Guard Schutz aktiv', msg)
                    self.logger.error('-> [requestHandler]: Failed DDOS-GUARD active: ' + self._sUrl)
                    return 'DDOS GUARD SCHUTZ'
                elif 'cloudflare' in str(e.headers) and e.code in (403, 503):
                    # Nur 403/503 ist die Sperre; Seiten hinter Cloudflare tragen den Header auch bei 404
                    if not self.ignoreErrors:
                        # Angepasste, nutzerfreundliche Cloudflare Meldung
                        msg = 'Die angeforderte Seite (%s) ist durch Cloudflare geschützt.' % urlparse(self._sUrl).netloc
                        msg += '\nDer  Zugriff ist deshalb blockiert.'
                        msg += '\n\nBitte versuchen Sie es später erneut oder prüfen Sie die Webseite im Browser.'
                        _dialogOk('Cloudflare Schutz aktiv', msg)
                    self.logger.error('-> [requestHandler]: Failed Cloudflare active: ' + self._sUrl)
                    return 'CLOUDFLARE-SCHUTZ AKTIV' # Meldung geht als "e.doc" in die exception nach default.py
                else:
                    if not self.ignoreErrors:
                        _dialogOk('xStream', Kodi().getLocalizedString(30259) + ' {0} {1}'.format(self._sUrl, str(e)))
                    self.logger.error('-> [requestHandler]: HTTPError ' + str(e) + ' Url: ' + self._sUrl)
                    return 'SEITE NICHT ERREICHBAR'
            else:
                if not self.ignoreErrors:
                    _dialogOk('xStream', Kodi().getLocalizedString(30259) + ' {0} {1}'.format(self._sUrl, str(e)))
                self.logger.error('-> [requestHandler]: HTTPError ' + str(e) + ' Url: ' + self._sUrl)
                return 'SEITE NICHT ERREICHBAR'
        except URLError as e:
            if not self.ignoreErrors:
                _dialogOk('xStream', str(e.reason))
            self.logger.error('-> [requestHandler]: URLError ' + str(e.reason) + ' Url: ' + self._sUrl)
            return 'URL FEHLER'
        except HTTPException as e:
            if not self.ignoreErrors:
                _dialogOk('xStream', str(e))
            self.logger.error('-> [requestHandler]: HTTPException ' + str(e) + ' Url: ' + self._sUrl)
            return 'TIMEOUT'
        except OSError as e:
            # Server nimmt an, schickt aber keinen Antwortkopf, Verbindung weg, SSL-Fehler
            # (urllib reicht das ungekapselt durch; URLError/HTTPError sind oben schon behandelt)
            self.logger.error('-> [requestHandler]: keine Antwort nach %.1f s (%s) Url: %s'
                              % (time.monotonic() - tStart, e or type(e).__name__, self._sUrl))
            return 'TIMEOUT'

        self._sResponseHeader = oResponse.info()

        try:
            raw_content = self.readBody(oResponse, tStart + self.requestTotalTimeout)
        except RequestAborted:
            self.logger.debug('%s', 'Abruf abgebrochen beim Lesen: ' + self._sUrl)
            return ''
        except (OSError, HTTPException) as e:
            # Zeitlimit, Pause je Lesevorgang, SSL-Fehler; IncompleteRead (HTTPException) = Verbindung mitten in der Antwort weg
            self.logger.error('-> [requestHandler]: Lesen abgebrochen nach %.1f s (%s) Url: %s'
                              % (time.monotonic() - tStart, e or type(e).__name__, self._sUrl))
            return 'TIMEOUT'

        content_encoding = self._sResponseHeader.get('Content-Encoding', '').lower()
        decompressed = raw_content
        if raw_content and content_encoding in ('gzip', 'deflate'):
            try:
                wbits = zlib.MAX_WBITS | 16 if content_encoding == 'gzip' else -zlib.MAX_WBITS
                decompressed = zlib.decompress(raw_content, wbits=wbits)
            except zlib.error as e:
                # als gzip/deflate gekennzeichnet, aber kaputt oder abgeschnitten
                self.logger.error('-> [requestHandler]: Entpacken fehlgeschlagen (%s, %s) Url: %s'
                                  % (content_encoding, e, self._sUrl))
                return 'SEITE NICHT ERREICHBAR'
        sContent = decompressed.decode('utf-8', 'replace')

        try:
            with _openerLock:  # gleiche Datei aus mehreren Threads
                cookieJar.save(ignore_discard=self.__bIgnoreDiscard, ignore_expires=self.__bIgnoreExpired)
        except Exception as e:
            self.logger.error('-> [requestHandler]: Failed save cookie: %s' % e)

        self._sRealUrl = oResponse.geturl()
        self._Status = oResponse.getcode() if sUrl == self._sRealUrl else '301'

        if self.__bRemoveNewLines:
            sContent = sContent.replace('\n', '').replace('\r\t', '')
        if self.__bRemoveBreakLines:
            sContent = sContent.replace('&nbsp;', ' ')  # Leerzeichen, sonst kleben Wörter zusammen

        if self.caching and self.method == 'GET' and self.data is None:
            self.cache.set(self.getRequestUri(), sContent)

        return sContent

    def requestJson(self):
        """request() mit JSON-Auswertung. Liefert None statt Exception bei Fehler, Sperre oder kaputtem JSON."""
        sContent = self.request()
        self.lastContent = sContent
        if not sContent or sContent in REQUEST_ERRORS:
            return None
        try:
            return json.loads(sContent)
        except ValueError as e:
            self.logger.error('-> [requestHandler]: kein gueltiges JSON (%s) Url: %s' % (e, self._sUrl))
            return None

    def __setCookiePath(self):
        cookieFile = os.path.join(self._profilePath, 'cookies')
        if not os.path.exists(cookieFile):
            os.makedirs(cookieFile)
        if 'dummy' not in self._sUrl:
            cookieFile = os.path.join(cookieFile, urlparse(self._sUrl).netloc.replace('.', '_') + '.txt')
            if not os.path.exists(cookieFile):
                open(cookieFile, 'w').close()
            self._cookiePath = cookieFile

    def getCookie(self, sCookieName, sDomain=''):
        cookieJar = self._getCookieJar()  # dieselbe Sammlung wie request(), sonst veraltet
        for entry in list(cookieJar):
            if entry.name == sCookieName:
                if sDomain == '':
                    return entry
                elif entry.domain == sDomain:
                    return entry
        return False

    def setCookie(self, oCookie):
        cookieJar = self._getCookieJar()  # sonst überschreibt der nächste request() das gesetzte Cookie
        try:
            cookieJar.set_cookie(oCookie)
            with _openerLock:
                cookieJar.save(self._cookiePath, self.__bIgnoreDiscard, self.__bIgnoreExpired)
        except Exception as e:
            self.logger.error(e)

    def ignoreDiscard(self, bIgnoreDiscard):
        self.__bIgnoreDiscard = bIgnoreDiscard

    def ignoreExpired(self, bIgnoreExpired):
        self.__bIgnoreExpired = bIgnoreExpired

    def __doh_request(self, url, doh_server="https://cloudflare-dns.com/dns-query"):
        # Parse the URL
        parsed_url = urlparse(url)
        hostname = parsed_url.hostname
        key = 'doh_request' + hostname

        if self.cache:
            ip_address = self.cache.get(key)
            if ip_address:
                return ip_address
        
        params = urlencode({"name": hostname, "type": "A"})
        doh_url = f"{doh_server}?{params}"
        req = Request(doh_url)
        req.add_header("Accept", "application/dns-json")

        try:
            response = urlopen(req, timeout=5)
            response_text = response.read().decode("utf-8", "replace")
            dns_response = json.loads(response_text)
            if "Answer" not in dns_response:
                raise Exception("Invalid DNS response")
            ip_address = dns_response["Answer"][0]["data"]
            if self.cache:
                self.cache.set(key, ip_address)

            return ip_address
        except Exception as e:
            self.logger.error('-> [requestHandler]: DNS query failed: %s' % e)
            return None

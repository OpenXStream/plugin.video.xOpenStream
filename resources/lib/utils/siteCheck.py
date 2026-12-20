# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
Tages-Check der Sites: je Site prüfen, ob eine Domain antwortet, und isBroken setzen.
Antwortet = Startseite liefert Status < 400 und mindestens MIN_LENGTH Zeichen (keine Park- oder Fehlerseite).
Die Domains einer Site werden der Reihe nach probiert, die erste gute wird gespeichert.
Sites laufen parallel. Einstellungen schreibt nur der Hauptthread.
"""
import concurrent.futures
import datetime
import importlib
import pkgutil
import urllib.request

from .baseSite import BaseSite
from .cache import cCache
from .logger import Logger
from .requestHandler import cRequestHandler, setQuiet
from .settings import Settings
from .. import sites

MIN_LENGTH = 2000         # Zeichen, ab denen die Startseite als echte Antwort gilt
MAX_WORKERS = 6           # Sites, die gleichzeitig geprüft werden
NETWORK_URL = 'https://www.google.com/generate_204'
LAST_RUN_KEY = 'checkLastRun'

log = Logger(__name__)


def _stored_date(settings):
    """Gespeichertes Prüfdatum im Format JJJJ-MM-TT. Leer oder kaputt gilt als „nie gelaufen“."""
    try:
        value = (settings.getSetting(LAST_RUN_KEY, '') or '').strip()
        datetime.date.fromisoformat(value)
    except (ValueError, TypeError, AttributeError):
        return ''
    return value


def network_ok(timeout=8):
    """Grundprüfung der Verbindung. Ohne Netz wird nichts als kaputt markiert."""
    try:
        with urllib.request.urlopen(NETWORK_URL, timeout=timeout) as response:
            return response.status < 500
    except Exception:
        return False


def fetch(url):
    """Startseite ohne Cache abrufen. Liefert (Status, Text); Fehler kommen als Status 0 zurück.
    DNS-Umgehung wie bei den Sites (greift nur, wenn sie in den Einstellungen an ist)."""
    request = cRequestHandler(url, caching=False, ignoreErrors=True, bypass_dns=True)
    text = request.request() or ''
    try:
        status = int(request.getStatus() or 0)
    except (TypeError, ValueError):
        status = 0
    return status, text


def check_domain(domain, scheme='https'):
    """True, wenn <scheme>://<domain>/ mit Status < 400 und mindestens MIN_LENGTH Zeichen antwortet."""
    if not domain:
        return False
    try:
        status, text = fetch('%s://%s/' % (scheme, domain))
    except Exception as e:
        log.error('Site-Check: {} nicht abrufbar: {}', domain, e)
        return False
    ok = 0 < status < 400 and len(text) >= MIN_LENGTH
    if not ok:
        log.info('Site-Check: {} Status {}, {} Zeichen', domain, status, len(text))
    return ok


def _probe_domains(site):
    """Prüft die Domains einer Site der Reihe nach. Liefert (ok, gewinnende Domain oder None, Ausgangswert)."""
    original = site.settings.getSiteSetting('domain', '')
    setQuiet(True)  # Hintergrund-Prüfung: keine Fehlerdialoge, nur Log
    try:
        for domain in site.domainCandidates():
            scheme = site.schemeFor(domain) if hasattr(site, 'schemeFor') else getattr(site, 'CHECK_SCHEME', 'https')
            if check_domain(domain, scheme):
                return True, domain, original
        return False, None, original
    finally:
        setQuiet(False)


def _apply_domain(site, ok, domain, original):
    """Endgültige Domain setzen. Nur im Hauptthread aufrufen. Gewinnt eine Domain, wird sie gespeichert,
    sonst bleibt der Ausgangswert."""
    final = domain if (ok and domain) else original
    if ok and domain and domain != original:
        log.info('Site-Check {}: Domain {} gewählt', site.getId(), domain)
    site.settings.setSiteSetting('domain', final)


def check_site_with_domains(site):
    """Prüft alle Domains einer Site und speichert die gewinnende (sonst den Ausgangswert)."""
    ok, domain, original = _probe_domains(site)
    _apply_domain(site, ok, domain, original)
    return ok


def _is_active(site):
    try:
        return bool(site.isUserActive())
    except Exception as e:
        log.error('Site-Check {}: Status nicht lesbar: {}', site.getId(), e)
        return False


def run_checks(sites_by_id):
    """
    Prüft alle aktiven Sites parallel. Gibt {id: bool} zurück, setzt isBroken nicht.
    Die Prüfung läuft in Threads, die Einstellungen schreibt danach nur dieser Thread.
    """
    active = {sid: s for sid, s in sites_by_id.items() if _is_active(s)}
    probes = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(_probe_domains, s): sid for sid, s in active.items()}
        for future in concurrent.futures.as_completed(futures):
            sid = futures[future]
            try:
                probes[sid] = future.result()
            except Exception as e:
                log.error('Site-Check {}: unerwarteter Fehler: {}', sid, e)
                probes[sid] = (False, None, active[sid].settings.getSiteSetting('domain', ''))
    results = {}
    for sid, site in active.items():
        ok, domain, original = probes[sid]
        try:
            _apply_domain(site, ok, domain, original)
        except Exception as e:
            log.error('Site-Check {}: Domain nicht gespeichert: {}', sid, e)
        results[sid] = ok
        log.info('Site-Check {}: {}', sid, 'OK' if ok else 'kaputt')
    return results


def _load_sites():
    for _, name, _ in pkgutil.iter_modules(sites.__path__):
        importlib.import_module(sites.__name__ + '.' + name)
    return {sid: cls() for sid, cls in BaseSite.registry.items()}


def run_daily_check(force=False, today=None, network=None, sites_by_id=None, settings=None):
    """
    Startet den Check nur, wenn er heute noch nicht gelaufen ist.
    Gibt die Ergebnisse zurück oder None, wenn nichts geprüft wurde.
    Parameter für Tests; im Betrieb ohne Argumente aufrufen.
    """
    settings = settings or Settings()
    today = today or datetime.date.today().isoformat()
    if not force and _stored_date(settings) == today:
        return None
    if not (network or network_ok)():
        log.warning('Site-Check übersprungen: keine Verbindung')
        return None
    if sites_by_id is None:
        sites_by_id = _load_sites()
    cRequestHandler.sessionUA()  # User-Agent vorab setzen, damit die Threads nicht gleichzeitig schreiben
    results = run_checks(sites_by_id)
    if results and not any(results.values()):
        # Keine Domain antwortet: wahrscheinlich ist das Netz mitten im Lauf ausgefallen.
        log.warning('Site-Check: keine Site antwortet, nichts markiert')
        return None
    for sid, ok in results.items():
        try:
            sites_by_id[sid].setBroken(not ok)
        except Exception as e:
            log.error('Site-Check {}: isBroken nicht gesetzt: {}', sid, e)
    try:
        settings.setSetting(LAST_RUN_KEY, today)
    except Exception as e:
        log.error('Prüfdatum nicht gespeichert: {}', e)
    try:
        removed = cCache().clearExpired()
        log.info('Cache aufgeräumt: {} abgelaufene Dateien entfernt', removed)
    except Exception as e:
        log.error('Cache-Aufräumen fehlgeschlagen: {}', e)
    return results

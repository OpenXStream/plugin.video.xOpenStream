# -*- coding: utf-8 -*-
# resources/lib/cache.py

import xbmc
import xbmcvfs
import xbmcgui
from .addon import getAddon
import time
import ast
import hashlib
import os
import pickle
from .settings import Settings
from .logger import Logger

class CacheStrategy:

    def get(self, key, cache_time=-1):
        raise NotImplementedError

    def set(self, key, content):
        raise NotImplementedError

    def clear(self, key):
        raise NotImplementedError

    def clearAll(self):
        raise NotImplementedError


class MemoryCacheStrategy(CacheStrategy):

    def __init__(self):
        self.logger = Logger(__name__)
        self._win = xbmcgui.Window(10000)
        self.prefix = getAddon().getAddonInfo('name') + "."

    def _get_full_key(self, key):
        key_str = str(key).strip()
        if not key_str:
            key_str = "empty"
        return self.prefix + hashlib.md5(key_str.encode('utf-8')).hexdigest()

    def get(self, key, cache_time=-1):
        full_key = self._get_full_key(key)
        try:
            data_str = self._win.getProperty(full_key)
            if not data_str:
                return None

            cached_time, content = pickle.loads(bytes.fromhex(data_str.strip()))

            if cache_time < 0 or (time.time() - cached_time) < cache_time:
                self.logger.debug('return cached data for {}', key)
                return content
            else:
                self.logger.debug('clear cached data for {} because cache_time:{} > {}', key, (time.time() - cached_time), cache_time)
                self._win.clearProperty(full_key)
                return None
        except Exception as e:
            self.logger.error('read cache error {}', e)
            self._win.clearProperty(full_key)
            return None

    def set(self, key, content):
        full_key = self._get_full_key(key)
        try:
            entry = pickle.dumps((time.time(), content)).hex()
            self._win.setProperty(full_key, entry)
        except Exception as e:
            self.logger.error('write cache error {}', e)

    def clear(self, key):
        full_key = self._get_full_key(key)
        self._win.clearProperty(full_key)

    def clearAll(self):
        self._win.clearProperties()


class FileCacheStrategy(CacheStrategy):

    def __init__(self, subdir='cache', deleteOnError=True):
        self.logger = Logger(__name__)
        # Cache: unlesbare Datei weg. Dauerablage (cStore): Datei bleiben lassen, sonst wäre der ganze Bestand weg
        self.deleteOnError = deleteOnError
        addon = getAddon()
        profileDir = xbmcvfs.translatePath(addon.getAddonInfo('profile'))
        self.cache_dir = os.path.join(profileDir, subdir)
        if not xbmcvfs.exists(self.cache_dir):
            xbmcvfs.mkdirs(self.cache_dir)
        

    def _get_filename(self, key):
        key_str = str(key).strip()
        if not key_str:
            key_str = "empty"
        hash_name = hashlib.md5(key_str.encode('utf-8')).hexdigest()
        return os.path.join(self.cache_dir, hash_name + ".cache")

    def get(self, key, cache_time=-1):
        filename = self._get_filename(key)
        data_str = None
        try:
            if not xbmcvfs.exists(filename):
                self.logger.debug('no cached data for {}', key)
                return None

            with xbmcvfs.File(filename, 'r') as f:
                data_str = f.read()

            if not data_str:
                self.logger.debug('no cached data ni file for {}', key)
                return None

            cached_time, content = pickle.loads(bytes.fromhex(data_str.strip()))

            if cache_time < 0 or (time.time() - cached_time) < cache_time:
                self.logger.debug('return cached data for {}', key)
                return content
            else:
                self.logger.debug('clear cached data for {} because cache_time:{} > {}', key, (time.time() - cached_time), cache_time)
                xbmcvfs.delete(filename)
                return None
        except Exception as e:
            try:
                self.logger.error('read cache error {} on {}',e, data_str)
                if self.deleteOnError:
                    xbmcvfs.delete(filename)
            except:
                pass
        return None

    def set(self, key, content, keepEmpty=False):
        # Cache: leere Inhalte nicht speichern; Dauerablage (cStore): leer ist ein gültiger Stand
        if not keepEmpty and (not content or content == ''):
            return
        filename = self._get_filename(key)
        try:
            entry = pickle.dumps((time.time(), content)).hex()
            # Erst Temp-Datei, dann ersetzen: ein gleichzeitiger Leser (anderer Plugin-Aufruf) sieht nie eine halbe Datei
            tmp = filename + '.tmp'
            with xbmcvfs.File(tmp, 'w') as f:
                f.write(entry)
            os.replace(tmp, filename)
        except Exception as e:
            self.logger.error(f"[FileCache] Schreibfehler für Key {str(key)[:80]}...: {e}")

    def clear(self, key):
        filename = self._get_filename(key)
        try:
            if xbmcvfs.exists(filename):
                xbmcvfs.delete(filename)
        except:
            pass

    def clearExpired(self, maxAge):
        """Löscht Dateien, deren Eintrag älter als maxAge (Sekunden) ist, und unlesbare Dateien. Gibt die Anzahl zurück."""
        removed = 0
        try:
            _, files = xbmcvfs.listdir(self.cache_dir)
        except Exception as e:
            self.logger.error(f"[FileCache] Fehler bei clearExpired: {e}")
            return 0
        now = time.time()
        for file in files:
            if not file.endswith('.cache'):
                continue
            filename = os.path.join(self.cache_dir, file)
            try:
                with xbmcvfs.File(filename, 'r') as f:
                    data_str = f.read()
                cached_time, _content = pickle.loads(bytes.fromhex(data_str.strip()))
                expired = (now - cached_time) >= maxAge
            except Exception:
                expired = True  # unlesbar: weg damit
            if expired:
                try:
                    xbmcvfs.delete(filename)
                    removed += 1
                except Exception:
                    pass
        return removed

    def clearAll(self):
        try:
            _, files = xbmcvfs.listdir(self.cache_dir)
            for file in files:
                try:
                    xbmcvfs.delete(os.path.join(self.cache_dir, file))
                except:
                    pass
        except Exception as e:
            self.logger.error(f"[FileCache] Fehler bei clearAll: {e}")


# ====================== Dauerablage ======================

class cStore:
    """
    Daten, die bleiben sollen (Gesehen-Status, Zuletzt gesehen): Datei-Ablage im Profilordner 'data',
    ohne Ablaufzeit. Bewusst getrennt vom Cache: memCache (nur Speicher), cCache.disabled (Site-Check)
    und clearExpired/clearAll des Caches (Ordner 'cache') wirken hier nicht.
    """
    SUBDIR = 'data'

    def __init__(self):
        self._strategy = FileCacheStrategy(self.SUBDIR, deleteOnError=False)

    def get(self, key, default=None):
        content = self._strategy.get(key, -1)
        return default if content is None else content

    def set(self, key, content):
        self._strategy.set(key, content, keepEmpty=True)

    def clear(self, key):
        self._strategy.clear(key)


# ====================== Factory ======================

class cCache:
    disabled = False  # Site-Check schaltet den Cache ab

    def __init__(self, use_memory=None, cache_time=None):
        self.logger = Logger(__name__)
        self._is_memory_active = use_memory if use_memory is not None else (Settings().getSetting('memCache', 'false') == 'true')
        self._cache_time = int(cache_time) if cache_time is not None else int(Settings().getSetting('cacheTimeInMin', 360)) * 60
        # just for unit test
        self._cache_time = self._cache_time if self._cache_time > 60 else 60*60
        self._strategy = None
        if self._is_memory_active:
            self._strategy = MemoryCacheStrategy()
        else:
            self._strategy = FileCacheStrategy()

    def clearExpired(self):
        """Abgelaufene Einträge entfernen (Datei-Cache). Laufzeit = globale Cache-Zeit."""
        if isinstance(self._strategy, FileCacheStrategy):
            return self._strategy.clearExpired(self._cache_time)
        return 0

    def get(self, key, cacheTime = None):
        if cCache.disabled: return None
        cacheTime = cacheTime if cacheTime is not None else self._cache_time
        return self._strategy.get(key, cacheTime)

    def set(self, key, content):
        if cCache.disabled: return
        self._strategy.set(key, content)

    def clear(self, key):
        self._strategy.clear(key)

    def clearAll(self):
        self._strategy.clearAll()

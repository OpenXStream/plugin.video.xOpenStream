import xbmc
import xbmcgui
from .logger import Logger

ISA = 'inputstream.adaptive'


def apply_isa(listitem, url):
    """
    HLS über InputStream Adaptive (ISA), wenn das Addon aktiv ist; sonst bleibt es bei Kodis FFmpeg.
    Grund: FFmpeg lehnt Segmente mit fremder Endung ab (VIDARA: seg_….js, Inhalt ist MPEG-TS), ISA nicht.
    Vorbild: applyIsa in der xStream-Nightly (player.py). Gibt die Abspiel-Adresse zurück (ohne Pipe-Header,
    wenn ISA greift - die Header gehen dann als ISA-Properties an Playlists und Segmente).
    """
    sPath, _, sHeaders = url.partition('|')
    listitem.setMimeType('application/vnd.apple.mpegurl')
    listitem.setContentLookup(False)
    if not xbmc.getCondVisibility('System.AddonIsEnabled(%s)' % ISA):
        Logger(__name__).info('HLS ohne ISA (nicht aktiv), Wiedergabe über FFmpeg: {}', sPath)
        return url
    listitem.setPath(sPath)
    listitem.setProperty('inputstream', ISA)
    if sHeaders:
        # Jede ISA-Generation kennt eine andere Auswahl; derselbe Header-String in allen drei
        for key in ('manifest_headers', 'stream_headers', 'common_headers'):
            listitem.setProperty('%s.%s' % (ISA, key), sHeaders)
    Logger(__name__).info('HLS, Wiedergabe über ISA: {}', sPath)
    return sPath


class TrackedPlayer(xbmc.Player):

    def __init__(self):
       super().__init__()
       self.isPlayBackStarted = False
       self.isAVStarted = False
       self.isPlayBackStopped = False
       self.isPlayBackEnded = False
       self.isPlayBackError = False
       self.log = Logger(__name__)
       # Gesehen-Status (AUFGABEN 14cb): letzte gelesene Position/Länge (nach dem Stopp liefert Kodi nichts mehr),
       # Startposition zum Fortsetzen, Rückruf bei laufendem Bild
       self.lastTime = 0.0
       self.lastTotal = 0.0
       self.startAt = 0
       self.onStarted = None

    def onPlayBackStarted(self):
       self.log.debug('onPlayBackStarted')
       self.isPlayBackStarted = True    
       #return super().onPlayBackStarted()

    def onAVStarted(self):
       self.log.debug('onAVStarted')
       self.isAVStarted = True
       #return super().onAVStarted()

    def onPlayBackStopped(self):
       self.log.debug('onPlayBackStopped')
       self.isPlayBackStopped = True
       #return super().onPlayBackStopped()

    def onPlayBackEnded(self):
       self.log.debug('onPlayBackEnded')
       self.isPlayBackEnded = True
       #return super().onPlayBackEnded()

    def onPlayBackError(self):
       self.log.debug('onPlayBackError')
       self.isPlayBackError = True
       #return super().onPlayBackError()

    @staticmethod
    def createListItem(url, label, meta=None):
        # ListItem statt nackter URL; Metadaten (Beschreibung, Jahr, Bild) für den Player
        meta = meta or {}
        listitem = xbmcgui.ListItem(path=url, offscreen=True)
        listitem.setProperty('IsPlayable', 'true')
        # InfoTagVideo statt setInfo (seit Kodi 20 veraltet)
        tag = listitem.getVideoInfoTag()
        tag.setTitle(label)
        if meta.get('plot'):
            tag.setPlot(meta['plot'])
        if str(meta.get('year') or '').isdigit():
            tag.setYear(int(meta['year']))
        if str(meta.get('season') or '').isdigit():
            tag.setSeason(int(meta['season']))
        if str(meta.get('episode') or '').isdigit():
            tag.setEpisode(int(meta['episode']))
        if meta.get('icon'):
            listitem.setArt({'thumb': meta['icon'], 'poster': meta['icon'], 'icon': meta['icon']})

        # HLS: über ISA, wenn aktiv (setzt MimeType und ggf. Pfad ohne Pipe-Header)
        if '.m3u8' in url:
            apply_isa(listitem, url)
        elif '.mpd' in url:
            listitem.setMimeType('application/dash+xml')
            listitem.setContentLookup(False)
        
        return listitem

    def monitorPlaybackFeedback(self):
        """Wartet, bis die Wiedergabe endet. Der Player muss VOR play() angelegt sein, sonst gehen
        frühe Ereignisse (schneller Fehler) verloren. Ende auch, wenn nichts mehr läuft (isPlaying)
        oder Kodi beendet wird - sonst bliebe das Skript bis zum Kodi-Ende hängen."""
        monitor = xbmc.Monitor()
        self._wait_for(lambda: self.isPlayBackStarted or self.isPlayBackError, 10, 'isPlayBackStarted')
        self._wait_for(lambda: self.isAVStarted or self.isPlayBackError, 10, 'isAVStarted')
        handled = self._handle_av_started(False)
        while not (self.isPlayBackStopped or self.isPlayBackEnded or self.isPlayBackError) and self.isPlaying():
            # Bild kann später als nach den Wartezeiten kommen (langsamer Hoster): Start dann hier behandeln
            handled = self._handle_av_started(handled)
            self._remember_position()
            if monitor.waitForAbort(0.5):
                self.log.debug('Wiedergabe: Kodi wird beendet')
                return
        self.log.debug('Wiedergabe beendet: gestartet={} AV={} gestoppt={} Ende={} Fehler={}', self.isPlayBackStarted,
                       self.isAVStarted, self.isPlayBackStopped, self.isPlayBackEnded, self.isPlayBackError)


    def _handle_av_started(self, handled):
        """Einmal bei laufendem Bild: zur Fortsetz-Position springen und onStarted rufen. Gibt den neuen Stand zurück."""
        if handled or not self.isAVStarted or self.isPlayBackError:
            return handled
        if self.startAt > 0:
            self.log.info('Fortsetzen ab {} s', self.startAt)
            self.seekTime(float(self.startAt))
        if self.onStarted:
            try:
                self.onStarted()
            except Exception as e:  # Ablage darf die Wiedergabe nicht stören
                self.log.error('onStarted {}', e)
        return True

    def _remember_position(self):
        try:
            pos, total = float(self.getTime()), float(self.getTotalTime())
        except Exception:  # Kodi wirft, wenn gerade nichts läuft
            return
        if total > 0:
            self.lastTime, self.lastTotal = pos, total

    def _wait_for(self, condition_fn, timeout, label=''):
        monitor = xbmc.Monitor()
        while not condition_fn() and not monitor.abortRequested():
            if monitor.waitForAbort(1):
                return False
            timeout -= 1
            self.log.debug('waiting for {} {}', label, timeout)
            if timeout <= 0:
                self.log.debug('timeout on {}', label)
                return False
        return True

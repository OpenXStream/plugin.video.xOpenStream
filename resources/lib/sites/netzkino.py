# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
"""

import json
import re
from urllib.parse import quote

from ..utils.baseSite import BaseSite
from ..utils.listItemdto import ListItemDTO
from ..utils.params import Params
from ..utils.requestHandler import ResolveHoster
from ..utils.parser import Parser


MINISERIEN_QUERY = (
    '{cmsCategoryBySlug(slug:"miniserien-frontpage"){cmsMovieContentCategoriesByCategoryId(first:50, orderBy:SORT_ORDER_ASC){nodes{'
    'contentSeries{slug title longSynopsis shortSynopsis productionYear coverImage{masterUrl} widescreenImage{masterUrl}} '
    'contentMovie{title longSynopsis shortSynopsis productionYear coverImage{masterUrl} videoSource{pmdUrl}}}}}}'
)


class Netzkino(BaseSite):
    DOMAINS = ['netzkino.de']
    DOMAIN = DOMAINS[0]

    def __init__(self):
        super().__init__()
        self.DOMAIN = self.getDomain()

        self.URL_MAIN = 'https://' + self.DOMAIN + '/'
        self.URL_API = 'https://api.netzkino.de.simplecache.net/capi-2.0a/'
        self.URL_CATEGORIES = self.URL_API + 'categories/%s.json?d=www&l=de-DE'
        self.URL_INDEX = self.URL_API + 'index.json?d=www'
        self.URL_SEARCH = self.URL_API + 'search?q=%s&d=www&l=de-DE'
        # Miniserien: Liste von der Webseite, Staffeln und Folgen über GraphQL, Stream als MP4
        self.URL_GRAPHQL = 'https://data.netzkino.de/netzkino/graphql'
        self.URL_STREAM = 'https://pmd.netzkino-seite.netzkino.de/'

    # --- contract methods

    def listMenu(self, pParams):
        li = ListItemDTO()
        li.add(self.getName(), 'DI', 30500, Params().dump({'site': self.getId(), 'action': 'listNew'}))
        li.add(self.getName(), 'DI', 30502, Params().dump({'site': self.getId(), 'action': 'listMovie'}))
        li.add(self.getName(), 'DI', 30503, Params().dump({'site': self.getId(), 'action': 'listSeries'}))  # Miniserien
        li.add(self.getName(), 'DI', 30505, Params().dump({'site': self.getId(), 'action': 'listByGenre'}))
        li.add(self.getName(), 'DI', 30520, Params().dump({'site': self.getId(), 'action': 'listSearch'}))
        return li

    def listNew(self, pParams):
        # Menüpunkt „Neu“ = Bereich „Neu bei Netzkino“: direkt die Filme, keine Liste von Bereichen
        pParams.url = self.URL_CATEGORIES % 'neu-frontpage'
        return self.listEntries(pParams)

    def listMovie(self, pParams):
        # Menüpunkt „Filme“ = Bereich „Highlights“: direkt die Filme
        pParams.url = self.URL_CATEGORIES % 'highlights-frontpage'
        return self.listEntries(pParams)

    def listSearch(self, pParams):
        pParams.url = self.URL_SEARCH % Parser.quotePlus(pParams.searchTerm)
        return self.listEntries(pParams)

    def listByGenre(self, pParams):
        return self._listCategories(isHomepage=False)

    # --- internal methods

    def _categoryThumbnail(self, category):
        """Vorschaubild des ersten Beitrags. Übersichts-Kategorien liefern keine Beiträge, dann nachladen."""
        posts = category.get('posts') or []
        if not posts and category.get('slug'):
            data, _ = self.fetchJson(self.URL_CATEGORIES % category['slug'])
            posts = (data or {}).get('posts') or []
        return ((posts[0] if posts else {}) or {}).get('thumbnail') or None

    def _listCategories(self, isHomepage=False):
        """List available categories from the API"""
        self.log.debug('_listCategories isHomepage={}', isHomepage)
        li = ListItemDTO()
        
        data, _ = self.fetchJson(self.URL_INDEX)
        if not data:
            return li

        # Get categories (homepage or all)
        categories = data.get('homepage_categories', []) if isHomepage else data.get('categories', [])
        
        for category in categories:
            sName = category.get('title', '')
            sSlug = category.get('slug', '')
            
            if not sName or not sSlug:
                continue

            li.add(
                self.getName(), 'DI', sName,
                Params().dump({
                    'site': self.getId(),
                    'action': 'listEntries',
                    'url': self.URL_CATEGORIES % sSlug
                }),
                pName=sName, pPlot=category.get('description') or None,
                # Kategorien haben kein eigenes Bild: das des ersten Beitrags nehmen
                pIcon=self._categoryThumbnail(category)
            )

        return li

    def listEntries(self, pParams):
        """List all entries (movies/shows) from a category or search"""
        self.log.debug('listEntries {}', pParams)
        li = ListItemDTO()

        if not pParams.url:
            return li

        data, _ = self.fetchJson(pParams.url)
        if not data or 'posts' not in data:
            return li

        for item in data.get('posts', []):
            try:
                sName = item.get('title', '')
                sDescription = item.get('content', '')
                sThumbnail = item.get('thumbnail', '')
                
                if not sName:
                    continue

                # Extract custom fields
                custom_fields = item.get('custom_fields', {})
                sYear = self._get_custom_field(custom_fields, 'Jahr')
                sQuality = self._get_custom_field(custom_fields, 'Adaptives_Streaming', '720p')
                sDuration = self._get_custom_field(custom_fields, 'Duration')
                sFanart = self._get_custom_field(custom_fields, 'featured_img_all')

                # Build hoster URLs
                sHosters = self._build_hosters(custom_fields)

                if not sHosters:
                    continue

                li.add(
                    self.getName(), 'LI', sName,
                    Params().dump({
                        'site': self.getId(),
                        'action': 'listHosters',
                        'hosters': sHosters
                    }),
                    pYear=sYear, pIcon=sThumbnail, pPlot=sDescription,
                    pQuality=sQuality, pName=sName, pPrevious=pParams
                )

            except Exception as e:
                self.log.debug('Error parsing item: {}', str(e)[:100])
                continue

        return li

    def _get_custom_field(self, custom_fields, field_name, default=''):
        """Extract a value from custom fields dictionary"""
        if not custom_fields or field_name not in custom_fields:
            return default
        
        value = custom_fields[field_name]
        if isinstance(value, list) and len(value) > 0:
            return str(value[0])
        elif isinstance(value, str):
            return value
        
        return default

    def _build_hosters(self, custom_fields):
        """Build hoster URLs from custom fields"""
        hosters = []
        
        # Netzkino direct stream
        streaming = self._get_custom_field(custom_fields, 'Streaming')
        if streaming:
            # Pfade enthalten Leerzeichen („Great Movies/…“): kodieren, sonst lehnt Kodi die URL ab
            hosters.append('https://pmd.netzkino-seite.netzkino.de/%s.mp4' % quote(streaming, safe='/%'))
        
        # YouTube video
        youtube_id = self._get_custom_field(custom_fields, 'Youtube_Delivery_Id')
        if youtube_id:
            hosters.append('plugin://plugin.video.youtube/play/?video_id=%s' % youtube_id)
        
        return '#'.join(hosters)

    def listSeries(self, pParams):
        """Miniserien: Reihe „Mini Serien“ der Website (GraphQL, Reihenfolge der Website).
        Serien führen zu den Staffeln, Filme direkt zu den Hostern (wie eine Folge)."""
        self.log.debug('listSeries {}', pParams)
        li = ListItemDTO()
        try:
            nodes = self._graphql(MINISERIEN_QUERY)['cmsCategoryBySlug']['cmsMovieContentCategoriesByCategoryId']['nodes'] or []
        except (KeyError, TypeError):
            nodes = []
        seen = set()
        for node in nodes:
            series = node.get('contentSeries')
            movie = node.get('contentMovie')
            if series:
                sSlug = series.get('slug') or ''
                sTitle = (series.get('title') or '').strip()
                if not sSlug or not sTitle or sSlug in seen:
                    continue
                seen.add(sSlug)
                li.add(self.getName(), 'DI', sTitle,
                       Params().dump({'site': self.getId(), 'action': 'listEpisodes', 'slug': sSlug}),
                       pIcon=self._imageUrl(series, 'coverImage', 'widescreenImage'),
                       pPlot=(series.get('longSynopsis') or series.get('shortSynopsis') or None),
                       pYear=(str(series['productionYear']) if series.get('productionYear') else None),
                       pName=sTitle, pPrevious=pParams)
            elif movie:
                sTitle = (movie.get('title') or '').strip()
                sPmd = ((movie.get('videoSource') or {}).get('pmdUrl') or '').strip()
                if not sTitle or not sPmd:
                    continue  # Film ohne Stream nicht zeigen
                li.add(self.getName(), 'LI', sTitle,
                       Params().dump({'site': self.getId(), 'action': 'listHosters',
                                      'hosters': self.URL_STREAM + quote(sPmd, safe='/')}),
                       pIcon=self._imageUrl(movie, 'coverImage', 'widescreenImage'),
                       pPlot=(movie.get('longSynopsis') or movie.get('shortSynopsis') or None),
                       pYear=(str(movie['productionYear']) if movie.get('productionYear') else None),
                       pName=sTitle, pPrevious=pParams)
        return li

    def listSeasons(self, pParams):
        """Alte Favoriten (Staffel-Ebene): jetzt direkt alle Folgen."""
        return self.listEpisodes(pParams)

    def listEpisodes(self, pParams):
        """Alle Folgen aller Staffeln flach: eine GraphQL-Abfrage liefert sie schon (keine Staffel-Ebene).
        Mit season (alte Favoriten) nur diese Staffel."""
        self.log.debug('listEpisodes {}', pParams)
        li = ListItemDTO()
        sSlug = pParams.get('slug')
        iWant = int(pParams.get('season') or 0)
        for iIndex, season in enumerate(self._seasonNodes(sSlug)):
            iSeason = self._seasonNumber(season, iIndex)
            if iWant and iSeason != iWant:
                continue
            for episode, sPmd in self._episodesWithStream(season):
                iEp = int(episode.get('episodeInSeason') or 0)
                sTitle = (episode.get('title') or '').strip()
                li.add(self.getName(), 'LI', sTitle,
                       Params().dump({'site': self.getId(), 'action': 'listHosters',
                                      'hosters': self.URL_STREAM + quote(sPmd, safe='/')}),
                       pEpisode=str(iEp), pSeason=str(iSeason), pPrevious=pParams)
        return li

    # --- Miniserien: Hilfsfunktionen

    def _graphql(self, sQuery):
        # Body als JSON-Text mit eigenem Content-Type (nicht jspost): so lautet der Replay-Schlüssel
        data, _ = self.fetchJson(self.URL_GRAPHQL, caching=False, method='POST', data=json.dumps({'query': sQuery}),
                                 headers={'Content-Type': 'application/json'})
        return (data if isinstance(data, dict) else {}).get('data') or {}

    def _seasonNodes(self, sSlug):
        """Staffeln einer Serie mit Folgen und Stream-Pfad (eine Abfrage je Aufruf)."""
        sQuery = ('{allCmsSeries(condition:{slug:"%s"}){nodes{title cmsSeasonsBySeriesId{nodes{seasonInSeries title '
                  'cmsEpisodesBySeasonId{nodes{title episodeInSeason hasVideoSource videoSource{pmdUrl}}}}}}}}'
                  % (sSlug or '').replace('"', ''))
        try:
            return self._graphql(sQuery)['allCmsSeries']['nodes'][0]['cmsSeasonsBySeriesId']['nodes'] or []
        except (KeyError, IndexError, TypeError):
            return []

    @staticmethod
    def _seasonNumber(season, iIndex):
        """Staffelnummer: gemeldete Nummer, sonst aus dem Titel, sonst Position (die API liefert oft null)."""
        iSeason = season.get('seasonInSeries')
        if iSeason:
            return int(iSeason)
        m = re.search(r'(?:Staffel|Season)\s*(\d+)', season.get('title') or '')
        return int(m.group(1)) if m else iIndex + 1

    @staticmethod
    def _episodesWithStream(season):
        """(Folge, Stream-Pfad) je Folge mit Video; Folgen ohne Pfad sind nicht abspielbar."""
        out = []
        for episode in (season.get('cmsEpisodesBySeasonId') or {}).get('nodes') or []:
            sPmd = ((episode.get('videoSource') or {}).get('pmdUrl') or '').strip()
            if sPmd:
                out.append((episode, sPmd))
        return out

    @staticmethod
    def _imageUrl(item, *keys):
        for k in keys:
            v = item.get(k)
            if isinstance(v, dict) and v.get('masterUrl'):
                return v['masterUrl']
        return None

    def _hosterName(self, sUrl):
        """Hoster-Name aus der Adresse: YouTube bei plugin.video.youtube, sonst der Seitenname (Netzkino)."""
        if 'youtube' in sUrl.lower():
            return 'YouTube'
        return self.getName()

    def listHosters(self, pParams):
        """Parse hoster URLs and return playable links"""
        self.log.debug('listHosters {}', pParams)
        li = ListItemDTO()
        
        sHosters = pParams.hosters
        if not sHosters:
            return li

        for sUrl in sHosters.split('#'):
            if li.hosterLimitReached():
                break
            sUrl = sUrl.strip()
            if not sUrl:
                continue

            # Resolve URL if needed
            link = li.resolveHoster(sUrl)
            if not link:
                link = sUrl
            # Name aus der Adresse: MP4 der Seite = Netzkino, YouTube-Video = YouTube
            sName = self._hosterName(sUrl)
            li.add(
                self.getName(), 'HI', sName,
                Params().dump({'action': 'play', 'url': link}),
                pName=sName,
                pFolder=False,
                pPrevious=pParams
            )

        return li
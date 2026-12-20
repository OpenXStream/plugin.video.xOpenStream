# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
"""
import json
import re
from ..utils.baseSite import BaseSite
from ..utils.listItemdto import ListItemDTO
from ..utils.params import Params
from ..utils.requestHandler import ResolveHoster
from ..utils.parser import Parser
from ..utils.release import split_title_year, split_title_markers, parse_release, split_quality

class Movie2k(BaseSite):
    DOMAINS = ['movie4k.sx', 'movie4k.ag','movie4k.stream','movie2k.ag', 'movie2k.ch']
    DOMAIN = DOMAINS[0]

    def __init__(self):
        super().__init__()
        self.DOMAIN = self.getDomain()

        self.URL_MAIN = 'https://' + self.DOMAIN + '/'
        self.URL_NEW = self.URL_MAIN + 'data/browse/?lang=2&keyword=&year=&networks=&rating=&votes=&genre=&country=&cast=&directors=&type=movies&order_by=Neu&page=1&limit=20'
        self.URL_MOVIES = self.URL_MAIN + 'data/browse/?lang=2&keyword=&year=&networks=&rating=&votes=&genre=&country=&cast=&directors=&type=movies&order_by=Trending&page=1&limit=20'
        self.URL_SERIES = self.URL_MAIN + 'data/browse/?lang=2&keyword=&year=&networks=&rating=&votes=&genre=&country=&cast=&directors=&type=tvseries&order_by=Trending&page=1&limit=20'
        self.URL_SEARCH = self.URL_MAIN + 'data/browse/?lang=2&keyword=%s&page=1&limit=20'
        self.URL_MS = self.URL_MAIN + 'data/browse/?lang=%s&type=%s&order_by=%s&page=%s'
        self.URL_YEAR = self.URL_MAIN + 'data/browse/?lang=2&keyword=&year=%s&networks=&rating=&votes=&genre=&country=&cast=&directors=&type=movies&order_by=Trending&page=1&limit=20'
        self.URL_GENRE = self.URL_MAIN + 'data/browse/?lang=2&keyword=&year=&networks=&rating=&votes=&genre=%s&country=&cast=&directors=&type=&order_by=views&page=1&limit=20'
        self.URL_COUNTRY = self.URL_MAIN + 'data/browse/?lang=2&keyword=&year=&networks=&rating=&votes=&genre=&country=%s&cast=&directors=&type=&order_by=views&page=1&limit=20'
        self.URL_SEASONS = self.URL_MAIN + 'data/seasons/?lang=%s&original_title=%s'
        self.ORIGIN = 'https://' + self.DOMAIN + '/'
        self.REFERER = self.ORIGIN + '/'
        self.URL_THUMBNAIL = 'https://image.tmdb.org/t/p/w300%s'
        self.URL_WATCH = self.URL_MAIN + 'data/watch/?_id=%s'

    # --- contract methods

    def listMenu(self, pParams):
        li = ListItemDTO()
        li.add(self.getName(), 'DI', 30500, Params().dump({'site': self.getId(), 'action': 'listNew'}))         #new
        #li.add(self.getName(), 'DI', 30501, Params().dump({'site': self.getId(), 'action': 'listCinema'}))      #cinema
        li.add(self.getName(), 'DI', 30502, Params().dump({'site': self.getId(), 'action': 'listMovie'}))       #movies
        li.add(self.getName(), 'DI', 30503, Params().dump({'site': self.getId(), 'action': 'listSeries'}))      #series
        li.add(self.getName(), 'DI', 30504, Params().dump({'site': self.getId(), 'action': 'listByYear'}))      #year
        li.add(self.getName(), 'DI', 30505, Params().dump({'site': self.getId(), 'action': 'listByGenre'}))     #genre
        li.add(self.getName(), 'DI', 30506, Params().dump({'site': self.getId(), 'action': 'listByCountry'}))   #country
        li.add(self.getName(), 'DI', 30520, Params().dump({'site': self.getId(), 'action': 'listSearch'}))      #search
        return li

    def listNew(self, pParams):
        pass
        pParams.url = self.URL_NEW
        return self.listEntries(pParams)

    #def listCinema(self, pParams):
        #pParams.url = self.URL_CINEMA
        #return self.listEntries(pParams)
    
    def listMovie(self, pParams):
        pParams.url = self.URL_MOVIES
        return self.listEntries(pParams)

    def listSeries(self, pParams):
        pParams.url = self.URL_SERIES
        return self.listEntries(pParams)

    def listSearch(self, pParams):
        seachTerm = Parser.quotePlus(pParams.searchTerm)
        pParams.url = self.URL_SEARCH % seachTerm
        return self.listEntries(pParams)
    
    # --- additional methods

    def listByYear(self, pParams):
        sYear = pParams.searchYear or '2025'  # wie filmpro/hdfilme: ohne Eingabe nicht year=None
        searchUrl = self.URL_YEAR % sYear
        pParams.url = searchUrl
        return self.listEntries(pParams)

    def listByGenre(self, pParams):
        return self._listGenre(pParams)
    

    def listByCountry(self, pParams):
        return self._listCountries(pParams)

    # --- internal 

    def listEntries(self, pParams):
        li, data, url, request, response = self.initJson('listEntries', pParams, self.DOMAIN, self.REFERER, self.ORIGIN)
        # Ohne Treffer liefert die API "movies": 0 statt einer leeren Liste
        if not data or not isinstance(data.get('movies'), list):
            self.log.debug('listEntry no data found {}', data)
            return li

        seenCards = set()
        for movie in data['movies']:
            sTitle = self.jsonText(movie, 'title')
            idx = sTitle.find(" Staffel") - 2
            shortTitle = sTitle[:idx] if idx > 0 else sTitle
            # Jahr am Titelende („Sacrifice (2025)“) in die Meta; das Jahr der API hat Vorrang
            shortTitle, sMarkers = split_title_markers(shortTitle)
            shortTitle, sTitleYear = split_title_year(shortTitle)
            #
            sThumbnail = self._extractPoster(movie)
            if not sThumbnail:
                sThumbnail = self.getIcon()  # Platzhalter (Site-Logo), wenn die Karte kein Poster hat
            #
            sYear = self.jsonText(movie, 'year')
            sYear = sYear if sYear and len(sYear) == 4 else None
            sYear = sYear or sTitleYear or None
            sQualityRaw = self.jsonText(movie, 'quality')
            sResolution, sSource = self._quality(sQualityRaw)
            sRating = self.jsonText(movie, 'rating')
            sLang = self.jsonText(movie, 'lang')
            sRuntimeRaw = self.jsonText(movie, 'runtime')
            sRuntime = Parser.parseSingleResult(sRuntimeRaw, r'\d+') if sRuntimeRaw else None
            #
            link = self.URL_WATCH % self.jsonText(movie, '_id')
            #
            if (shortTitle, sYear, sMarkers.get('lang')) not in seenCards:  # gleiche Titel mit anderem Jahr/Sprache bleiben
                seenCards.add((shortTitle, sYear, sMarkers.get('lang')))
                li.add(self.getName(), 'LI', shortTitle, Params().dump({'site': self.getId(), 'action': 'listFilmOrSeries', 'url': link}),
                pResolution=sResolution or None, pSource=sSource or None, pYear=sYear, pIcon=sThumbnail, 
                pPlot=self._extratDescription(movie), pDuration=sRuntime, pPrevious=pParams)

        curPage = int(self.jsonText(data, 'pager.currentPage'))
        totalPages = int(self.jsonText(data, 'pager.totalPages'))
        if curPage < totalPages:
            sNextUrl = url.replace('page=' + str(curPage), 'page=' + str(curPage + 1))
            li.add(self.getName(), 'NP', 30600, Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': sNextUrl}))
        return li

    def listFilmOrSeries(self, pParams):
        self.log.debug('listFilmOrSeries {}', pParams)
        check = self.listHosters(pParams)
        if check.len() > 0:
            return check
        return self.listSeasons(pParams)
    
    ## listSeasons():
    ##https://movie2k.ch/data/seasons/?lang=2&original_title=From

    def listSeasons(self, pParams):
        li, data, url, request, response = self.initJson('listSeasons', pParams, self.DOMAIN, self.REFERER, self.ORIGIN)
        if not data:
            self.log.debug('listSeasons not found {} {}', url, data)
            return li

        rawTitle = self.jsonText(data, 'original_title')
        if not rawTitle:
            self.log.debug('listSeasons no original_title {}', url)
            return li
        originalTitle = Parser.urlEncode(rawTitle)
        sDescription = self._extratDescription(data)
        totalSeasons = self.jsonText(data, 'totalSeasons')
        lang = self.jsonText(data, 'lang')
        if totalSeasons == '1':
            return self.listEpisodes(pParams)

        pUrl2 = self.URL_SEASONS % (lang, originalTitle)
        pParams2 = Params()
        pParams2.url = pUrl2
        li, data, url, request, response = self.initJson('listSeasons subrequest', pParams2, self.DOMAIN, self.REFERER, self.ORIGIN)
        if not data:
            self.log.debug('listSeasons seasons not found {} {}', url, data)
            return li

        for s in data:
            sId = self.jsonText(s, '_id')
            no = self.jsonText(s, 's')
            title = self.jsonText(s, 'title')
            sThumbnail = self._extractPoster(s)
            year = self.jsonText(s, 'year')
            link = self.URL_WATCH % sId
            li.add(self.getName(), 'LI', title,
                Params().dump({'site': self.getId(), 'action': 'listEpisodes', 'url': link}),
                pYear=year, pIcon=sThumbnail, pSeason=no, 
                pPlot=sDescription, pPrevious=pParams)
        return li



    def listEpisodes(self, pParams):
        li, data, url, request, response = self.initJson('listEpisodes', pParams, self.DOMAIN, self.REFERER, self.ORIGIN)
        if not data or 'streams' not in data or len(data['streams']) == 0:
            self.log.debug('listEpisodes not found {} {}', url, data)
            return li
        sDescription = self._extratDescription(data)
        sThumbnail = self._extractPoster(data)
        sSeason = self.jsonText(data, 's')
        tmdbEpisodes = self._tmdbEpisodes(data)
        seen = set()
        for stream in data['streams']:
            sEpisode = self.jsonText(stream, 'e')
            if not sEpisode or sEpisode in seen:
                continue  # mehrere Streams je Folge: eine Folge
            seen.add(sEpisode)
            info = tmdbEpisodes.get(sEpisode, {})
            sName = (info.get('name') or '').strip()
            if re.match(r'^Folge \d+$', sName):
                sName = ''  # TMDb-Platzhalter für noch nicht erschienene Folgen
            sPoster = self.URL_THUMBNAIL % info['still_path'] if info.get('still_path') else sThumbnail
            li.add(self.getName(), 'LI', sName,
                   Params().dump({'site': self.getId(), 'action': 'listHosters', 'url': url, 'episode': sEpisode}),
                   pEpisode=sEpisode, pSeason=sSeason or None,
                   pPlot=info.get('overview') or sDescription, pIcon=sPoster,
                   pPrevious=pParams)
        li.sort('episode')
        self.log.debug('{}', data)
        return li

    @staticmethod
    def _tmdbEpisodes(data):
        """Folgen der Staffel aus dem TMDb-Block: {Folgennummer als Text: Eintrag}. Leer, wenn der Block fehlt."""
        try:
            items = data['tmdb']['tv']['tv_seasons_details']['episodes'] or []
        except (KeyError, TypeError):
            return {}
        out = {}
        for item in items:
            if isinstance(item, dict) and item.get('episode_number') is not None:
                out[str(int(item['episode_number']))] = item
        return out

    def listHosters(self, pParams):
        self.log.debug('listHosters {}', pParams)
        pUrl = pParams.url
        sEpisode = pParams.episode
        li, data, url, request, response = self.initJson('listHosters', pParams, self.DOMAIN, self.REFERER, self.ORIGIN, caching=False)
        if not data or 'streams' not in data:
            self.log.debug('listHosters not found {} {}', pUrl, data)
            return li

        mostRecent = sorted(data['streams'], key=lambda k: k['added'], reverse=True)
        for stream in mostRecent:
            if li.hosterLimitReached():
                break
            sStreamEpisode = self.jsonText(stream, 'e')
            if sStreamEpisode is None or str(sEpisode) == str(sStreamEpisode):
                sName = None
                sStreamUrl = self.jsonText(stream, 'stream')
                isMatch, aName = Parser.parse(sStreamUrl, '//([^/]+)/')
                if isMatch:
                    sName = aName[0][:aName[0].rindex('.')]
                    if ResolveHoster.isBlockedHoster(sName)[0]: continue
                sRelease = self.jsonText(stream, 'release')
                sResolution, sSource = self._quality(sRelease)
                # Keine Prüfung vor der Auflösung: resolveurl lädt die Hoster-Seite ohnehin, eine tote scheitert dort.
                # Nach der Auflösung prüfen: tote Links fielen sonst erst beim Abspielen auf.
                link = li.resolveHoster(sStreamUrl)
                if link and not ResolveHoster.is_404(link):
                    li.add(self.getName(), 'HI', sName or 'Hoster',
                        Params().dump({'action': 'play', 'url': link}),
                        pResolution=sResolution or None, pSource=sSource or None, pName=sName or 'Hoster', pFolder=False,
                        pPrevious=pParams)
        return li

    def _listGenre(self, pParams):
        genres = [
            "Action", "Abenteuer", "Animation", "Biographie", "Komödie", "Krimi", "Dokumentation",
            "Drama", "Familie", "Fantasy", "Geschichte", "Horror", "Musik", "Mystery", "Romantik",
            "Reality-TV", "Sci-Fi", "Sport", "Thriller", "Krieg", "Western"
        ]
        li = ListItemDTO()
        for g in genres:
            sUrl = self.URL_GENRE % Parser.urlEncode(g)
            li.add(self.getName(), 'DI', g, Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': sUrl}))
        return li
    
    def _listCountries(self, pParams):
        countries = ['China','France','India','Japan','Korea','Taiwan','Thailand','UK','USA']
        li = ListItemDTO()
        for g in countries:
            sUrl = self.URL_COUNTRY % g
            li.add(self.getName(), 'DI', g, Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': sUrl}))
        return li

    # Reine Qualitätsangabe ohne Release-Namen ("HD", "720", "CAM")
    _QUALITY_ONLY = re.compile(r'^\s*(?:4K|\d{3,4}p?|HD|SD|CAM|HDCAM|TS|WEB|WEBRip|DVD|BluRay|BRRip)\s*$', re.I)

    def _quality(self, sText):
        """(Auflösung, Quelle) aus Release-Name oder Qualitätsfeld. Ohne erkennbare Angabe leer -
        nie der Text selbst (vorher stand z. B. "Midnighters.2018…" als Quelle in der Meta)."""
        if not sText:
            return '', ''
        info = parse_release(sText)
        if info['resolution'] or info['source']:
            return info['resolution'], info['source']
        if self._QUALITY_ONLY.match(sText):
            return split_quality(sText)
        return '', ''
   
    def _extractPoster(self, item):
        sPath = (self.jsonText(item, 'poster_path_season')
                or self.jsonText(item, 'poster_path')
                or self.jsonText(item, 'backdrop_path'))
        return self.URL_THUMBNAIL % sPath if sPath else ''

    def _extratDescription(self, item, defaultValue=None):
        return (self.jsonText(item, 'storyline')
                or self.jsonText(item, 'overview')
                or self.jsonText(item, 'overview_season')
                or defaultValue)
# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
"""

from ..utils.baseSite import BaseSite
from ..utils.listItemdto import ListItemDTO
from ..utils.params import Params
from ..utils.requestHandler import ResolveHoster
from ..utils.parser import Parser

class Moflix(BaseSite):
    DOMAINS = ['moflix-stream.xyz']
    DOMAIN = DOMAINS[0]

    def __init__(self):
        super().__init__()
        self.DOMAIN = self.getDomain()

        self.URL_MAIN = 'https://' + self.DOMAIN + '/'
        self.URL_VALUE = self.URL_MAIN + 'api/v1/channel/%s?channelType=channel&restriction=&paginate=simple'
        self.URL_NEW = self.URL_VALUE % 'now-playing'
        self.URL_KINO = self.URL_VALUE % 'top-rated-movies'
        self.URL_MOVIES = self.URL_VALUE % 'movies'
        self.URL_SERIES = self.URL_VALUE % 'series'
        self.URL_SEARCH = self.URL_MAIN + 'api/v1/search/%s?query=%s&limit=8'
        self.URL_HOSTER = self.URL_MAIN + 'api/v1/titles/%s?load=images,genres,productionCountries,keywords,videos,primaryVideo,seasons,compactCredits'
        self.URL_EPISODES = self.URL_MAIN + 'api/v1/titles/%s/seasons/%s/episodes?perPage=100&query=&page=1'
        self.URL_EPISODES_HOSTER = self.URL_MAIN + 'api/v1/titles/%s/seasons/%s/episodes/%s?load=videos,compactCredits,primaryVideo'

    # --- contract methods

    def listMenu(self, pParams):
        li = ListItemDTO()
        li.add(self.getName(), 'DI', 30500, Params().dump({'site': self.getId(), 'action': 'listNew'}))         #new
        li.add(self.getName(), 'DI', 30501, Params().dump({'site': self.getId(), 'action': 'listCinema'}))      #cinema
        li.add(self.getName(), 'DI', 30502, Params().dump({'site': self.getId(), 'action': 'listMovie'}))       #movies
        li.add(self.getName(), 'DI', 30503, Params().dump({'site': self.getId(), 'action': 'listSeries'}))      #series
        #li.add(self.getName(), 'DI', 30504, Params().dump({'site': self.getId(), 'action': 'listByYear'}))      #year
        #li.add(self.getName(), 'DI', 30505, Params().dump({'site': self.getId(), 'action': 'listByGenre'}))     #genre
        #li.add(self.getName(), 'DI', 30506, Params().dump({'site': self.getId(), 'action': 'listByCountry'}))   #country
        li.add(self.getName(), 'DI', 30520, Params().dump({'site': self.getId(), 'action': 'listSearch'}))      #search
        return li

    def listNew(self, pParams):
        pParams.url = self.URL_NEW
        return self.listEntries(pParams)

    def listCinema(self, pParams):
        pParams.url = self.URL_KINO
        return self.listEntries(pParams)

    def listMovie(self, pParams):
        pParams.url = self.URL_MOVIES
        return self.listEntries(pParams)

    def listSeries(self, pParams):
        pParams.url = self.URL_SERIES
        return self.listEntries(pParams)

    def listSearch(self, pParams):
        qt = Parser.quotePlus(pParams.searchTerm)
        pParams.url = self.URL_SEARCH % (qt, qt)
        return self.listEntries(pParams)

    # --- internal

    def listEntries(self, pParams):
        self.log.debug('listEntries {}', pParams)
        pPage = int(pParams.page) if pParams.page else 1
        pUrl = pParams.url + '&page=' + str(pPage)
        li = ListItemDTO()
        jSearch, _ = self.fetchJson(pUrl, headers={'Referer': pUrl})
        if not jSearch:
            return li
        self.log.debug('listEntries data {}', jSearch)
        if 'results' in jSearch:
            aResults = jSearch['results']
        else:
            aResults = jSearch['channel']['content']['data']
        for i in aResults:
            li.addListItemDto(self._parseListEntry(i))
        # Seitenangaben stehen unter channel.content (next_page), nicht auf der obersten Ebene; die Suche hat keine
        if ((jSearch.get('channel') or {}).get('content') or {}).get('next_page'):
            pPage += 1
            li.add( self.getName(), 'NP', 30600, Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': pParams.url, 'page':pPage}) )
        return li

    def _parseListEntry(self, pElement):
            li = ListItemDTO()
            sId = str(pElement['id'])  # ID des Films / Serie für die weitere URL
            sName = str(pElement['name'])  # Name des Films / Serie
            sYear = str(pElement['year']) if 'year' in pElement else None
            sDescription = str(pElement['description'])  if 'description' in pElement and pElement['description'] != '' else None
            sThumbnail = str(pElement['poster']) if 'poster' in pElement and pElement['poster'] != '' else None
            sDuration = str(pElement['runtime']) if 'runtime' in pElement and pElement['runtime'] != None else None
            #sRating = str(pElement['rating']) if 'rating' in pElement and pElement['rating'] != None else None
            isSeries = pElement['is_series'] if 'is_series' in pElement else None
            link = self.URL_HOSTER % sId
            if isSeries:
                li.add( self.getName(), 'LI', sName,
                       Params().dump({'site': self.getId(), 'action': 'listSeasons', 'url': link, 'id': sId}),
                       pYear=sYear, pIcon=sThumbnail, pPlot=sDescription, pDuration=sDuration )
            else:
                li.add( self.getName(), 'LI', sName, Params().dump({'site': self.getId(), 'action': 'listHosters', 'url': link, 'id': sId}),
                       pYear=sYear, pIcon=sThumbnail, pPlot=sDescription, pDuration=sDuration )
            return li

    def listSeasons(self, pParams):
        li = ListItemDTO()
        pUrl = pParams.url
        iPage = int(pParams.seasonPage) if pParams.seasonPage else 1
        self.log.debug('listSeason iPage {}{}', iPage, pParams)
        jSearch, _ = self.fetchJson(pUrl + '&page=' + str(iPage), headers={'Referer': pUrl})
        self.log.debug('listSeasons {}',jSearch)
        if not jSearch:
            return  li
        sDesc = jSearch['title']['description']
        aResults = jSearch['seasons']['data']
        aResults = sorted(aResults, key=lambda k: k['number'])  # Sortiert die Staffeln nach Nummer aufsteigend
        if len(aResults) == 0:
            return li
        for i in aResults:
            sId = str(i['title_id']) # ID ändert sich !!!
            sSeasonNr = str(i['number']) # Staffel Nummer
            sPoster = str(i['poster']) if 'poster' in i else None
            #sReleaseDate = str(i['release_date']) if 'release_date' in i else None
            #sEpisodes = str(i['episodes_count']) if 'episodes_count' in i else None
            link = self.URL_EPISODES % (sId, sSeasonNr)
            li.add( self.getName(), 'LI', None, Params().dump({'site': self.getId(), 'action': 'listEpisodes', 'url': link, 'id': sId, 'SeasonIndex': sSeasonNr}),
                    pSeason=sSeasonNr, pPlot=sDesc, pIcon=sPoster, pPrevious=pParams)
        # get all season from subpages
        if aResults[0]['number'] > 1:
            iPage += 1
            recursiveParams = Params()
            recursiveParams.load(Params().dump({'site': self.getId(), 'action': 'listSeasons', 'url': pParams.url, 'seasonPage': iPage}))
            recursiveListItemDto = self.listSeasons(recursiveParams)
            li.addListItemDto(recursiveListItemDto)
            li.getListItemData().sort(key=lambda x: int(x['season']))

        return li


    def listEpisodes(self, pParams):
        li = ListItemDTO()
        sUrl = pParams.url
        self.log.debug('listEpisodes url {}',sUrl)
        jSearch, _ = self.fetchJson(sUrl, headers={'Referer': sUrl})
        self.log.debug('listEpisodes {}', jSearch)
        if not jSearch or len(jSearch['pagination']['data']) == 0:
            return li
        aResults = jSearch['pagination']['data']
        for i in aResults:
            if 'primary_video' in i and i['primary_video'] == None: continue # no video available (skip this entry)
            sName = str(i['name']) # Episoden Titel
            sEpisodeNr = str(i['episode_number']) # Episoden Nummer
            sThumbnail = str(i['poster']) # Episoden Poster
            sDescription = i['description'] if 'description' in i and i['description'] != '' else None
            link = self.URL_EPISODES_HOSTER % (pParams.id, pParams.SeasonIndex, sEpisodeNr)
            li.add( self.getName(), 'LI', sName, Params().dump({'site': self.getId(), 'action': 'listHosters', 'url': link}),
                     pIcon=sThumbnail, pPlot= sDescription, pName=sName, pEpisode= sEpisodeNr,
                     pPrevious=pParams)
        return li;

    def listHosters(self, pParams):
        pUrl = pParams.url
        li = ListItemDTO()
        jSearch, _ = self.fetchJson(pUrl, caching=False, headers={'Referer': pUrl})
        if not jSearch:
            return li
        self.log.debug('listHoster {}', jSearch)
        if 'title' in jSearch and 'videos' in jSearch['title']:
            aResults = jSearch['title']['videos']
        else:
            aResults = jSearch['episode']['videos']
        for i in aResults:
                if li.hosterLimitReached():
                    break
                sQuality = str(i['quality'])
                if 'None' in sQuality:
                    sQuality = ''
                sUrl = str(i['src'])
                if 'Mirror' in i['name']: # Wenn Mirror als sName hole realen Name aus der URL
                    sName = ResolveHoster.nameFromUrl(sUrl)
                else:
                    sName = str(i['name'].split('-')[0].strip())
                self.addHoster(li, sUrl, pParams, sName, pQuality=sQuality)
        return li

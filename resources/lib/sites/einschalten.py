# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
"""
from ..utils.baseSite import BaseSite
from ..utils.listItemdto import ListItemDTO
from ..utils.params import Params
from ..utils.release import parse_release

class Einschalten(BaseSite):
    DOMAINS = ['einschalten.in']
    DOMAIN = DOMAINS[0]

    def __init__(self):
        super().__init__()
        self.DOMAIN = self.getDomain()

        self.URL_MAIN = 'https://' + self.DOMAIN + '/'
        self.URL_NEW = self.URL_MAIN + 'api/movies?pageNumber=1&order=added'
        self.URL_MOVIES = self.URL_MAIN + 'api/movies?pageNumber=1&order=new'
        self.URL_SEARCH = self.URL_MAIN + 'api/search'
        self.URL_IMAGE = self.URL_MAIN + 'api/image/backdrop%s'
        self.URL_WATCH = self.URL_MAIN + 'api/movies/%s/watch'
        self.URL_GENRE = self.URL_MAIN + 'api/genres'
        self.URL_COLLECTION = self.URL_MAIN + 'api/collections'
        self.REFERER = self.URL_MAIN + 'movies'
        self.ORIGIN = self.REFERER
               
    # --- contract methods

    def listMenu(self, pParams):
        li = ListItemDTO()
        li.add(self.getName(), 'DI', 30500, Params().dump({'site': self.getId(), 'action': 'listNew'}))         #new
        #li.add(self.getName(), 'DI', 30501, Params().dump({'site': self.getId(), 'action': 'listCinema'}))      #cinema
        li.add(self.getName(), 'DI', 30502, Params().dump({'site': self.getId(), 'action': 'listMovie'}))       #movies
        #li.add(self.getName(), 'DI', 30503, Params().dump({'site': self.getId(), 'action': 'listSeries'}))      #series
        #li.add(self.getName(), 'DI', 30504, Params().dump({'site': self.getId(), 'action': 'listByYear'}))      #year
        li.add(self.getName(), 'DI', 30505, Params().dump({'site': self.getId(), 'action': 'listByGenre'}))     #genre
        li.add(self.getName(), 'DI', 'Collections', Params().dump({'site': self.getId(), 'action': 'listByCollection'}))     #collections
        #li.add(self.getName(), 'DI', 30506, Params().dump({'site': self.getId(), 'action': 'listByCountry'}))   #country
        li.add(self.getName(), 'DI', 30520, Params().dump({'site': self.getId(), 'action': 'listSearch'}))      #search        
        return li

    def listNew(self, pParams):
        pParams.url = self.URL_NEW
        return self.listEntries(pParams)

    #def listCinema(self, pParams):
    #    pParams.url = self.URL_CINEMA
    #    return self.listEntries(pParams)
    
    def listMovie(self, pParams):
        pParams.url = self.URL_MOVIES
        return self.listEntries(pParams)

    #def listSeries(self, pParams):
    #    pParams.url = self.URL_SERIES
    #    return self.listEntries(pParams)

    def listSearch(self, pParams):
        #seachTerm = Parser.quotePlus(pParams.searchTerm)
        pParams.url = self.URL_SEARCH
        pParams.postData = {'pageNumber':0, 'query':pParams.searchTerm}
        return self.listEntriesForSearch(pParams)
    
    # --- additional methods

    def listByGenre(self, pParams):
        pParams.url = self.URL_GENRE
        return self.listOptionValues(pParams)

    def listByCollection(self, pParams):
        pParams.url = self.URL_COLLECTION
        return self.listOptionValuesCollections(pParams)


    # --- internal 

    def listEntries(self, pParams):
        self.log.debug('listEntries {}', pParams)
        li = ListItemDTO()
        pUrl = pParams.url
        data = self._loadJson(pUrl)
        if not 'data' in data:
            self.log.debug('listEntries no Match {}', data)
            return li
        for e in data['data']:
            url = self.URL_WATCH % e['id']
            title = e['title']
            releaseDate = e['releaseDate']
            posterPath = self.URL_IMAGE % e['posterPath']
            li.add( self.getName(), 'LI', title, Params().dump({'site': self.getId(), 'action': 'listHosters', 'url': url}), 
                   pIcon=posterPath, pPlot=('Erschienen: %s' % releaseDate) if releaseDate else title,
                   pYear=releaseDate[:4] if releaseDate else None, pPrevious=pParams)
        if 'pagination' in data and 'hasMore' in data['pagination'] and data['pagination']['hasMore'] == True:
            curPage = data['pagination']['currentPage']
            self.log.debug('Pagination {} - {} - {} - {}', ('pagination' in data) , ('hasMore' in data['pagination']),data['pagination']['hasMore'], data)
            sNextUrl = pUrl.replace('pageNumber=' + str(curPage), 'pageNumber=' + str(curPage + 1))
            li.add( self.getName(), 'NP', 30600, Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': sNextUrl}) )       
        return li
    
    def listEntriesForSearch(self, pParams):
        self.log.debug('listEntriesForSearch {}', pParams)
        li = ListItemDTO()
        # Handle both initial postData dict and pagination with searchTerm
        if not pParams.get('postData') and pParams.get('searchTerm'):
            pParams.postData = {'pageNumber': pParams.get('pageNumber', 0), 'query': pParams.searchTerm}
        data = self._loadJsonDocument(pParams)
        if not 'data' in data:
            self.log.debug('listEntriesForSearch no Match {}', data)
            return li
        for e in data['data']:
            url = self.URL_WATCH % e['id']
            title = e['title']
            releaseDate = e['releaseDate']
            posterPath = self.URL_IMAGE % e['posterPath']
            li.add( self.getName(), 'LI', title, Params().dump({'site': self.getId(), 'action': 'listHosters', 'url': url}), 
                   pIcon=posterPath, pPlot=('Erschienen: %s' % releaseDate) if releaseDate else title,
                   pYear=releaseDate[:4] if releaseDate else None, pPrevious=pParams)
        if 'pagination' in data and 'hasMore' in data['pagination'] and data['pagination']['hasMore'] == True:
            curPage = data['pagination']['currentPage']
            self.log.debug('Pagination {} - {} - {} - {}', ('pagination' in data) , ('hasMore' in data['pagination']),data['pagination']['hasMore'], data)
            li.add( self.getName(), 'NP', 30600, Params().dump({'site': self.getId(), 'action': 'listEntriesForSearch', 'url': self.URL_SEARCH, 'searchTerm': pParams.searchTerm, 'pageNumber': (curPage+1)}) )       
        return li

    def listHosters(self, pParams):
        self.log.debug('listHosters {}', pParams)
        pUrl = pParams.url
        li = ListItemDTO()
        # Watch-Antwort enthält den Stream-Link (Hoster-Stufe): nicht cachen
        data = self._loadJson(pUrl, caching=False)
        if not 'streamUrl' in data:
            self.log.debug('_resolveHoster no Match {}', data)
            return li
        sUrl = data['streamUrl']
        # Release-Name (z. B. „…GERMAN.720p.WEB.H264…“) liefert Auflösung, Quelle und Sprache für den Hoster
        info = parse_release(data.get('releaseName') or '')
        self.addHoster(li, sUrl, pParams,
                       pResolution=info['resolution'] or None,
                       pSource=info['source'] or None,
                       pLang='/'.join(info['languages']) or None)
        return li

    def listOptionValues(self, pParams):
        self.log.debug('listOptionValue {}', pParams)
        li = ListItemDTO()
        pUrl = pParams.url
        data = self._loadJson(pUrl)
        if not data or len(data) == 0:
            self.log.debug('listOptionValue no Match {}', data)
            return li
        for e in data:
            id = str(e['id'])
            name = e['name']
            url = self.URL_MOVIES + "&genreId=" + id
            li.add( self.getName(), 'LI', name, 
                   Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': url}),
                   pPrevious=pParams)
        return li

    def listOptionValuesCollections(self, pParams):
        self.log.debug('listOptionValuesCollections {}', pParams)
        li = ListItemDTO()
        pUrl = pParams.url
        data = self._loadJson(pUrl)
        if not 'data' in data:
            self.log.debug('listOptionValuesCollections no Match {}', data)
            return li
        for e in data['data']:
            id = str(e['id'])
            name = e['name']
            overview = e['overview']
            posterPath = self.URL_IMAGE % e['posterPath']
            url = self.URL_MOVIES + "&collectionId=" + id
            li.add( self.getName(), 'LI', name, 
                   Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': url}),
                   pIcon=posterPath, pPlot=overview, pPrevious=pParams)
        return li
        
    ##########################################################

    def _requestJsonData(self, pUrl, pPostData=None, caching=True):
        p = Params()
        p.url = pUrl
        try:
            _, data, _, _, _ = self.initJson('requestJson', p, pDomain=self.DOMAIN, pReferer=self.REFERER,
                                             pOrigin=self.ORIGIN, caching=caching, pPostData=pPostData)
        except Exception as e:
            self.log.error('Failed loading json {} {}', pUrl, e)
            return {}
        return {} if data is None else data

    def _loadJson(self, pUrl, caching=True):
        return self._requestJsonData(pUrl, caching=caching)

    def _loadJsonDocument(self, pParams):
        return self._requestJsonData(pParams.url, pParams.postData)

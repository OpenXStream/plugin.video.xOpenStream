# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
"""

from ..utils.baseSite import BaseSite
from ..utils.listItemdto import ListItemDTO
from ..utils.params import Params
from ..utils.parser import Parser

class Topstreamfilm(BaseSite):
    # Domain and URL definitions
    DOMAINS = ['topstreamfilm.live']
    DOMAIN = DOMAINS[0]

    def __init__(self):
        super().__init__()
        self.DOMAIN = self.getDomain()

        self.URL_MAIN = 'https://' + self.DOMAIN
        self.URL_ALL = self.URL_MAIN + '/filme-online-sehen/'
        self.URL_MOVIES = self.URL_MAIN + '/beliebte-filme-online/'
        self.URL_KINO = self.URL_MAIN + '/kinofilme/'
        self.URL_SERIES = self.URL_MAIN + '/serien/'
        self.URL_SEARCH = self.URL_MAIN + '/?story=%s&do=search&subaction=search'

    # Required contract methods
    def listMenu(self, pParams):
        self.log.debug('listMenu {}', pParams)
        li = ListItemDTO()
        li.add(self.getName(), 'DI', 30500, Params().dump({'site': self.getId(), 'action': 'listNew'}))          # new
        li.add(self.getName(), 'DI', 30501, Params().dump({'site': self.getId(), 'action': 'listCinema'}))       # cinema
        li.add(self.getName(), 'DI', 30502, Params().dump({'site': self.getId(), 'action': 'listMovie'}))        # movies
        li.add(self.getName(), 'DI', 30503, Params().dump({'site': self.getId(), 'action': 'listSeries'}))       # series
        li.add(self.getName(), 'DI', 30504, Params().dump({'site': self.getId(), 'action': 'listByYear'}))       # year
        li.add(self.getName(), 'DI', 30505, Params().dump({'site': self.getId(), 'action': 'listByGenre'}))      # genre
        li.add(self.getName(), 'DI', 30506, Params().dump({'site': self.getId(), 'action': 'listByCountry'}))    # country
        li.add(self.getName(), 'DI', 30520, Params().dump({'site': self.getId(), 'action': 'listSearch'}))      # search
        return li

    def listNew(self, pParams):
        self.log.debug('listNew {}', pParams)
        pParams.url = self.URL_MOVIES
        return self.listEntries(pParams)

    def listCinema(self, pParams):
        self.log.debug('listCinema {}', pParams)
        pParams.url = self.URL_KINO
        return self.listEntries(pParams)

    def listMovie(self, pParams):
        self.log.debug('listMovie {}', pParams)
        pParams.url = self.URL_MOVIES
        return self.listEntries(pParams)

    def listSeries(self, pParams):
        self.log.debug('listSeries {}', pParams)
        pParams.url = self.URL_SERIES
        return self.listEntries(pParams)

    def listSearch(self, pParams):
        self.log.debug('listSearch {}', pParams)
        pParams.url = self.URL_SEARCH % Parser.quotePlus(pParams.searchTerm)
        return self.listEntries(pParams)

    # Additional list methods
    def listByYear(self, pParams):
        self.log.debug('listByYear {}', pParams)
        search_url = self.URL_MAIN + '/xfsearch/' + pParams.searchYear
        pParams.url = search_url
        return self.listEntries(pParams)

    def listByGenre(self, pParams):
        self.log.debug('listByGenre {}', pParams)
        return self.listOptionValues('KATEGORIEN')

    def listByCountry(self, pParams):
        self.log.debug('listByCountry {}', pParams)
        return self.listOptionValues('LAND')

    # Core data extraction
    def listEntries(self, pParams):
        li, soup, url, request, response = self.initSoap('listEntries', pParams)

        for oItem in soup.select('li.TPostMv'):
            oLink  = oItem.select_one('a[href]')
            oTitle = oItem.select_one('h3.Title')
            if not (oLink and oTitle):
                self.log.debug('listEntries - skipping item, missing link or title in: {}', oItem)
                continue
            sUrl       = self.soapAttr(oItem, 'a[href]', 'href')
            sName      = oTitle.get_text(strip=True).strip()
            if sName.endswith('Der Film'):
                sName = sName[:-11]
            sThumbnail = self.soapAttr(oItem, 'img[data-src]', 'data-src')
            sYear      = self.soapText(oItem, 'span.Year')
            sDuration  = self.soapText(oItem, 'span.Time')
            sQuality   = self.soapText(oItem, 'span.Qlty')
            sDesc      = self.soapText(oItem, 'div.Description p')
            sUrl       = self.toAbsUrl(sUrl)
            sThumbnail = self.toAbsUrl(sThumbnail)
            li.add(self.getName(), 'LI', sName,
                Params().dump({'site': self.getId(), 'action': 'listFilmOrSeries', 'url': sUrl}),
                pYear=sYear, pDuration=sDuration, pQuality=sQuality,
                pPlot=sDesc, pIcon=sThumbnail, pPrevious=pParams)

        if li.len() == 0:
            self.log.debug('listEntries - no results for: {}', url)
            return li

        oNext = next((a for a in soup.select('a[href]')
                    if a.get_text(strip=True) in ('Next', '>') and a['href'] != '#'), None)
        if oNext:
            sNextUrl = oNext['href']
            sNextUrl = self.toAbsUrl(sNextUrl)
            li.add(self.getName(), 'NP', 30600,
                Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': sNextUrl}))
        return li

    def listFilmOrSeries(self, pParams):
        self.log.debug('listFilmOrSeries {}', pParams)
        check = self.listMovieHosters(pParams)
        if check and check.len() > 0:
            return check
        return self.listSeasons(pParams)

    def listSeasons(self, pParams):
        # Ein zweiter Weg über meinecloud.click (utils/sitetools.py) ist entfernt: die Quelle liefert seit 05.12.2026 nur 404
        self.log.debug('listSeasons {}', pParams)
        sUrl = pParams.url
        sHtml, _ = self.fetch(sUrl, bypass_dns=True)
        pattern = '<div class="tt_season">(.*)</ul>'
        isMatch, aResult = Parser.parse(sHtml, pattern)
        li = ListItemDTO()
        if not isMatch:
            self.log.debug('listSeasons - no data in {}', sUrl)
            return li
        isMatch, aResult = Parser.parse(sHtml, r'"#season-(\d+)')
        if isMatch:
            for sSeason in aResult:
                li.add(self.getName(), 'LI', None,
                       Params().dump({'site': self.getId(), 'action': 'listEpisodes1', 'url': sUrl, 'season': sSeason}),
                        pSeason=sSeason, pPrevious=pParams)
        return li

    def listEpisodes1(self, pParams):
        self.log.debug('listEpisodes {}', pParams)
        li = ListItemDTO()
        sUrl = pParams.url
        sHtml, _ = self.fetch(sUrl)
        pattern ='id="season-%s(.*?)</ul>' % pParams.season
        isMatch, sContainer = Parser.parseSingleResult(sHtml, pattern)
        if not isMatch:
            self.log.debug('listEpisodes1 - no data in {}', sUrl)
            return li
        isMatch, aResult = Parser.parse(sContainer, r'data-title="Episode\s(\d+)')
        if not isMatch:
            self.log.debug('listEpisodes1 - no data sContainer {}', sContainer)
            return li

        for sEpisodeNo in aResult:
            li.add(self.getName(), 'LI', None,
                   Params().dump({'site': self.getId(), 'action': 'listEpisodeHosters1', 'url': sUrl, 'season': pParams.season,'episode': sEpisodeNo}),
                   pSeason=pParams.season, pEpisode=sEpisodeNo, pPrevious=pParams)

        isMatchNext, sNext = Parser.parseSingleResult(sHtml, r'href="([^"]+)">›</a>')
        if isMatchNext:
            li.add(self.getName(), 'NP', 30600, Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': sNext}))
        return li

    def listMovieHosters(self, pParams):
        sUrl = pParams.url
        li = ListItemDTO()
        sHtml, _ = self.fetch(sUrl, caching=False)
        pattern = r'<iframe.*?src="([^"]+)'
        isMatch, hUrl = Parser.parseSingleResult(sHtml, pattern)
        if isMatch:
            container, _ = self.fetch(hUrl, caching=False)
            isMatch, aResult = Parser.parse(container, r'data-link="([^"]+)')
            if isMatch:
                for sHostUrl in aResult:
                    if li.hosterLimitReached():
                        break
                    if 'youtube' in sHostUrl:
                        continue
                    self.addHoster(li, sHostUrl, pParams, pQuality='720')
        return li

    def listEpisodeHosters1(self, pParams):
        self.log.debug('listEpisodeHosters1 {}', pParams)
        sUrl = pParams.url
        sSeason = pParams.season
        sEpisode = pParams.episode
        li = ListItemDTO()
        sHtmlContent, _ = self.fetch(sUrl, caching=False)
        pattern = 'id="season-%s">(.*?)</ul>' % sSeason
        isMatch, sHtmlContainer = Parser.parseSingleResult(sHtmlContent, pattern)
        if not isMatch:
            self.log.debug('listEpisodeHosters1 no data for season {}', sSeason)
            return li
        pattern = '>%s</a>(.*?)</li>' % sEpisode
        isMatch, sHtmlLink = Parser.parseSingleResult(sHtmlContainer, pattern)
        if not isMatch:
            self.log.debug('listEpisodeHosters1 no data for episode {}', sEpisode)
            return li
        isMatch, aResult = Parser.parse(sHtmlLink, 'data-link="([^"]+)')
        if isMatch:
            for sUrl in aResult:
                if li.hosterLimitReached():
                    break
                if 'youtube' in sUrl:
                    continue
                self.addHoster(li, sUrl, pParams)
        return li

    def listOptionValues(self, sOptionGroup, sUrl=None):
        self.log.debug('listOptionValues {}', sOptionGroup)
        p = Params()
        p.url = sUrl if sUrl else self.URL_MAIN
        li, soup, url, request, response = self.initSoap('listOptionValues', p)

        oMenu = next((oLi for oLi in soup.select('li.menu-item-has-children')
                    if self.soapText(oLi, 'a') == sOptionGroup), None)
        if not oMenu:
            self.log.debug('listOptionValues - no match for option group: {}', sOptionGroup)
            return li

        for oLink in oMenu.select('ul.sub-menu li a[href]'):
            sName = self.soapText(oLink)
            sLink = self.toAbsUrl(self.soapAttr(oLink, sAttr='href'))
            if sName and sLink:
                li.add(self.getName(), 'LI', sName,
                    Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': sLink}),
                    pName=sName, pPrevious=p)
        return li
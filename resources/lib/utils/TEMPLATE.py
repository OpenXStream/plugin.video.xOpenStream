# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
Vorlage für eine neue Site: nach sites/<name>.py kopieren, Klasse, DOMAINS und Selektoren anpassen.
Abrufe nur über die BaseSite-Helfer (initSoap, fetch, fetchJson, initJson, redirectTarget), nie cRequestHandler direkt.
"""

# ..utils.* statt .*: funktioniert in utils/ und nach dem Kopieren nach sites/
from ..utils.baseSite import BaseSite
from ..utils.listItemdto import ListItemDTO
from ..utils.params import Params
from ..utils.parser import Parser
from ..utils.release import split_title_year


class TEMPLATE(BaseSite):
    DOMAINS = ['www.url.com']
    DOMAIN = DOMAINS[0]

    def __init__(self):
        super().__init__()
        self.DOMAIN = self.getDomain()
        self.URL_MAIN = 'https://' + self.DOMAIN + '/'
        self.URL_NEW = self.URL_MAIN + 'new/'
        self.URL_CINEMA = self.URL_MAIN + 'cine/'
        self.URL_MOVIES = self.URL_MAIN + 'movies/'
        self.URL_SERIES = self.URL_MAIN + 'series/'
        self.URL_SEARCH = self.URL_MAIN + 'index.php?do=search&subaction=search&story=%s'

    # --- contract methods

    def listMenu(self, pParams):
        li = ListItemDTO()
        li.add(self.getName(), 'DI', 30500, Params().dump({'site': self.getId(), 'action': 'listNew'}))         #new
        li.add(self.getName(), 'DI', 30501, Params().dump({'site': self.getId(), 'action': 'listCinema'}))      #cinema
        li.add(self.getName(), 'DI', 30502, Params().dump({'site': self.getId(), 'action': 'listMovie'}))       #movies
        li.add(self.getName(), 'DI', 30503, Params().dump({'site': self.getId(), 'action': 'listSeries'}))      #series
        li.add(self.getName(), 'DI', 30504, Params().dump({'site': self.getId(), 'action': 'listByYear'}))      #year
        li.add(self.getName(), 'DI', 30505, Params().dump({'site': self.getId(), 'action': 'listByGenre'}))     #genre
        li.add(self.getName(), 'DI', 30506, Params().dump({'site': self.getId(), 'action': 'listByCountry'}))   #country
        li.add(self.getName(), 'DI', 30520, Params().dump({'site': self.getId(), 'action': 'listSearch'}))      #search
        return li

    def listNew(self, pParams):
        pParams.url = self.URL_NEW
        return self.listEntries(pParams)

    def listCinema(self, pParams):
        pParams.url = self.URL_CINEMA
        return self.listEntries(pParams)

    def listMovie(self, pParams):
        pParams.url = self.URL_MOVIES
        return self.listEntries(pParams)

    def listSeries(self, pParams):
        pParams.url = self.URL_SERIES
        return self.listEntries(pParams)

    def listSearch(self, pParams):
        pParams.url = self.URL_SEARCH % Parser.quotePlus(pParams.searchTerm)
        return self.listEntries(pParams)

    # --- additional methods

    def listByYear(self, pParams):
        pParams.url = self.URL_MAIN + 'xfsearch/' + pParams.searchYear
        return self.listEntries(pParams)

    def listByGenre(self, pParams):
        return self.listOptionValues('Genre', pParams)

    def listByCountry(self, pParams):
        return self.listOptionValues('Land', pParams)

    # --- internal

    def listEntries(self, pParams):
        li, soup, url, _, _ = self.initSoap('listEntries', pParams)
        for oCard in soup.select('div.box-product'):
            sUrl = self.toAbsUrl(self.soapAttr(oCard, 'h3 a[href]', 'href'))
            sRawName = self.soapText(oCard, 'h3 a')
            if not (sUrl and sRawName):
                continue
            sName, sYear = split_title_year(sRawName)
            li.add(self.getName(), 'LI', sName,
                   Params().dump({'site': self.getId(), 'action': 'listFilmOrSeries', 'url': sUrl}),
                   pIcon=self.toAbsUrl(self.soapAttr(oCard, 'img[data-src]', 'data-src')),
                   pQuality=self.soapText(oCard, '.quality-product'),
                   pPlot=self.soapText(oCard, 'p.text-capitalize'),
                   pYear=sYear or None, pName=sName, pPrevious=pParams)
        if li.len() == 0:
            self.log.debug('listEntries - no match for: {}', url)
            return li
        sNextUrl = self.soapAttr(soup, 'a.next[href]', 'href')
        if sNextUrl and sNextUrl != '#':
            li.add(self.getName(), 'NP', 30600,
                   Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': self.toAbsUrl(sNextUrl)}))
        return li

    def listFilmOrSeries(self, pParams):
        self.log.debug('listFilmOrSeries {}', pParams)
        check = self.listHosters(pParams)
        if check.len() > 0:
            return check
        return self.listSeasons(pParams)

    def listSeasons(self, pParams):
        li, soup, url, _, _ = self.initSoap('listSeasons', pParams)
        for oLink in soup.select('div.seasons a[href]'):
            sSeason = self.soapText(oLink)
            sUrl = self.toAbsUrl(self.soapAttr(oLink, sAttr='href'))
            if sSeason and sUrl:
                li.add(self.getName(), 'LI', None,  # Label „Staffel 1“ baut ListItemDTO.add
                       Params().dump({'site': self.getId(), 'action': 'listEpisodes', 'url': sUrl}),
                       pSeason=sSeason, pPrevious=pParams)
        return li

    def listEpisodes(self, pParams):
        li, soup, url, _, _ = self.initSoap('listEpisodes', pParams)
        for oLink in soup.select('ul.episodes a[href]'):
            sEpisode = self.soapText(oLink)
            sUrl = self.toAbsUrl(self.soapAttr(oLink, sAttr='href'))
            if sEpisode and sUrl:
                li.add(self.getName(), 'LI', None,  # Label „S01E05 - Titel“: Folgentitel als Name übergeben
                       Params().dump({'site': self.getId(), 'action': 'listHosters', 'url': sUrl}),
                       pEpisode=sEpisode, pPrevious=pParams)
        return li

    def listHosters(self, pParams):
        # Hoster-Seiten nicht cachen (Links laufen ab); addHoster prüft Sperre, Limit und löst auf
        li, soup, url, _, _ = self.initSoap('listHosters', pParams, caching=False)
        for oLink in soup.select('[data-link]'):
            sUrl = self.toAbsUrl(oLink.get('data-link'))
            if li.hosterLimitReached():
                break
            if sUrl and 'youtube' not in sUrl:
                self.addHoster(li, sUrl, pParams)
        return li

    def listOptionValues(self, sOptionGroup, pParams):
        p = Params()
        p.url = self.URL_MAIN
        li, soup, url, _, _ = self.initSoap('listOptionValues', p)
        oMenu = soup.select_one('[title="%s"] + ul' % sOptionGroup)
        if not oMenu:
            self.log.debug('listOptionValues - no match for: {}', sOptionGroup)
            return li
        for oLink in oMenu.select('a[href]'):
            sName = self.soapText(oLink)
            sUrl = self.toAbsUrl(self.soapAttr(oLink, sAttr='href'))
            if sName and sUrl:
                li.add(self.getName(), 'LI', sName,
                       Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': sUrl}),
                       pName=sName, pPrevious=pParams)
        return li

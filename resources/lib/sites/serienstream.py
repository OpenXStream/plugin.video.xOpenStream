# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
"""

from ..utils.baseSite import BaseSite
from ..utils.release import split_title_year
from ..utils.listItemdto import ListItemDTO
from ..utils.params import Params
from ..utils.parser import Parser
from ..utils.requestHandler import ResolveHoster
import re
from html import unescape as html_unescape

class Serienstream(BaseSite):
    DOMAINS = ['186.2.175.5']
    DOMAIN = DOMAINS[0]
    # Ausnahme: viele Einträge ohne Hoster (Folgen ohne "Wo anschauen") - mehrere Serien probieren
    PROBE_LIMIT = 8
    CHECK_SCHEME = 'http'

    def __init__(self):
        super().__init__()
        self.DOMAIN = self.getDomain()

        self.URL_MAIN = 'http://' + self.DOMAIN
        self.URL_NEW = self.URL_MAIN
        self.URL_SERIES = self.URL_MAIN + '/beliebte-serien'
        self.URL_SEARCH = self.URL_MAIN + '/suche?term=%s'
        self.URL_GENRE = self.URL_MAIN + '/beliebte-serien'
        self.URL_AZ = self.URL_MAIN + '/serien'

    # --- contract methods

    def listMenu(self, pParams):
        li = ListItemDTO()
        li.add(self.getName(), 'DI', 30500, Params().dump({'site': self.getId(), 'action': 'listNew'}))         #new
        li.add(self.getName(), 'DI', 30503, Params().dump({'site': self.getId(), 'action': 'listSeries'}))      #series
        li.add(self.getName(), 'DI', 30505, Params().dump({'site': self.getId(), 'action': 'listByGenre'}))     #genre
        li.add(self.getName(), 'DI', 'AZ', Params().dump({'site': self.getId(), 'action': 'listByAZ'}))     #AZ
        li.add(self.getName(), 'DI', 30520, Params().dump({'site': self.getId(), 'action': 'listSearch'}))      #search
        return li

    def listNew(self, pParams):
        pParams.url = self.URL_NEW
        return self.parseContinueCard(pParams)

    def listSeries(self, pParams):
        pParams.url = self.URL_SERIES
        return self.parseCard(pParams)

    def listSearch(self, pParams):
        pParams.url = self.URL_SEARCH % Parser.quotePlus(pParams.searchTerm)
        return self.parseSearch(pParams)
    
    # --- additional methods

    def listByGenre(self, pParams):
        pParams.url = self.URL_GENRE
        return self.listCategories(pParams)
    
    def listByAZ(self, pParams):
        pParams.url = self.URL_AZ
        return self.listAZ(pParams)

    # --- internal

    def login(self, pParams):
        sEmail = self.settings.getSetting('plugin.serienstream.email')  # nur serienstream, daher voller Schlüssel
        sPassword = self.settings.getSetting('plugin.serienstream.password')
        if not sEmail or not sPassword:
            self.log.info('login - kein Konto in den Einstellungen')
            return False
        _, soup, url, _, _ = self.initSoap('login', pParams, pUrl=self.URL_MAIN + '/login', caching=False)
        sToken = self.soapAttr(soup, 'input[name="_token"]', sAttr='value')
        if not sToken:
            self.log.debug('login - no token found for: {}', url)
            return False
        self.fetch(url, method='POST', data={
            '_token':   sToken,
            'email':    sEmail,
            'password': sPassword,
        })
        return True

    def parseSearch(self, pParams):
        """Ergebnisseite /suche?term=: Abschnitt "Serien" als Cover-Karten (Episoden-Treffer werden ignoriert)."""
        li, soup, url, request, response = self.initSoap('parseSearch', pParams)

        aSeen = set()  # dieselbe Serie steht in den Reitern "Alle" und "Serien"
        for oA in soup.select('div.results-group a.show-cover[href*="/serie/"]'):
            oImg  = oA.select_one('img')
            sName = oImg.get('alt', '').strip() if oImg else ''
            sUrl  = oA.get('href')
            if not sName or not sUrl or sUrl in aSeen:
                continue
            aSeen.add(sUrl)
            # Lazy Loading: echtes Bild in data-src, src ist dann ein data:-Platzhalter
            sThumbnail = oImg.get('data-src') or oImg.get('src')
            if sThumbnail and sThumbnail.startswith('data:'):
                sThumbnail = None
            sTitle, sYear = split_title_year(sName)
            li.add(self.getName(), 'LI', sTitle,
                Params().dump({'site': self.getId(), 'action': 'listSeason', 'url': self.toAbsUrl(sUrl)}),
                pIcon=self.toAbsUrl(sThumbnail) if sThumbnail else None, pYear=sYear or None, pName=sTitle,
                pPrevious=pParams)
        if not li.getListItemData():
            self.log.debug('parseSearch - no match for: {}', url)
        return li

    def listAZ(self, pParams):
        li, soup, url, request, response = self.initSoap('listAZ', pParams)

        oNav = soup.select_one('nav.alphabet-bar')
        if not oNav:
            self.log.debug('listAZ - no match for: {}', url)
            return li

        for oA in oNav.select('a'):
            sLabel = self.soapText(oA)
            sUrl   = self.soapAttr(oA, sAttr='href')
            if sLabel and sUrl and 'katalog' in sUrl:
                sUrl = self.toAbsUrl(sUrl)
                li.add(self.getName(), 'LI', sLabel,
                    Params().dump({'site': self.getId(), 'action': 'parseCard', 'url': sUrl}),
                    pPrevious=pParams)
        return li

    def listCategories(self, pParams):
        li, soup, url, request, response = self.initSoap('listCategories', pParams)

        oContainer = soup.select_one('div.popular-page')
        if not oContainer:
            self.log.debug('listCategories - no match for: {}', url)
            return li

        for oDiv in oContainer.select('div.d-flex'):
            sName = self.soapText(oDiv, 'h3')
            sUrl  = self.soapAttr(oDiv, 'a[href*="/genre/"]', sAttr='href')
            if sName and sUrl:
                sUrl = self.toAbsUrl(sUrl)
                li.add(self.getName(), 'LI', sName,
                    Params().dump({'site': self.getId(), 'action': 'parseCard', 'url': sUrl}),
                    pPrevious=pParams)
        return li

    def parseCard(self, pParams):
        li, soup, url, request, response = self.initSoap('parseCard', pParams)

        for oCard in soup.select('a.show-card[href]'):
            sUrl = self.soapAttr(oCard, sAttr='href')
            sName = self.soapAttr(oCard, 'img', sAttr='alt')
            if not (sName and sUrl):
                continue
            sUrl       = self.toAbsUrl(sUrl)
            sThumbnail = self.soapAttr(oCard, 'img[data-src]', sAttr='data-src')
            if not sThumbnail:
                sThumbnail = self.soapAttr(oCard, 'img[src]', sAttr='src')
            sThumbnail = self.toAbsUrl(sThumbnail)
            sTitle, sYear = split_title_year(sName)
            li.add(self.getName(), 'LI', sTitle,
                Params().dump({'site': self.getId(), 'action': 'listSeason', 'url': sUrl}),
                pIcon=sThumbnail, pYear=sYear or None, pName=sTitle, pPrevious=pParams)

        # Seitenleiste (Katalog A–Z, Genre …): "Weiter" trägt rel="next", auf der letzten Seite fehlt der Link
        sNextUrl = self.soapAttr(soup, 'ul.pagination a[rel="next"][href]', sAttr='href')
        if sNextUrl and li.len() > 0:
            li.add(self.getName(), 'NP', 30600,
                Params().dump({'site': self.getId(), 'action': 'parseCard', 'url': self.toAbsUrl(sNextUrl)}))
        return li


    def parseContinueCard(self, pParams):
        li, soup, url, request, response = self.initSoap('parseContinueCard', pParams)

        oContainer = next((s for s in soup.select('section.continue-widget')
                        if (self.soapText(s, 'h4') or '').startswith('Neu auf')), None)
        if not oContainer:
            self.log.debug('parseContinueCard - no match for: {}', url)
            return li

        for oArticle in oContainer.select('article.continue-card'):
            sUrl  = self.soapAttr(oArticle, 'a[href]', sAttr='href')
            sName = self.soapText(oArticle, 'h3.continue-title a')
            if not (sName and sUrl):
                continue
            sThumbnail = None
            oSource = oArticle.select_one('source[type="image/webp"]')
            if oSource:
                for sPart in oSource.get('srcset', '').split(','):
                    if '1024w' in sPart:
                        sThumbnail = sPart.strip().split()[0]
                        break
            sUrl       = self.toAbsUrl(sUrl)
            sThumbnail = self.toAbsUrl(sThumbnail)
            sTitle, sYear = split_title_year(sName)
            li.add(self.getName(), 'LI', sTitle,
                Params().dump({'site': self.getId(), 'action': 'listSeason', 'url': sUrl}),
                pIcon=sThumbnail, pYear=sYear or None, pName=sTitle, pPrevious=pParams)
        return li

    def extractDescriptionAndBackdrop(self, oSoup):
        sPlot      = self.soapText(oSoup, 'span.description-text')
        if sPlot:
            sPlot = html_unescape(html_unescape(sPlot))  # die Seite liefert Entities doppelt kodiert (&amp;quot;)
        sThumbnail = self.soapAttr(oSoup, 'img[alt="Backdrop"][data-src]', sAttr='data-src')
        sThumbnail = self.toAbsUrl(sThumbnail)
        self.log.debug('WHY sPlot:{} sThumbnail:{} SOUP: {}', sPlot, sThumbnail, oSoup)
        return sPlot, sThumbnail

    def listSeason(self, pParams):
        li, soup, url, request, response = self.initSoap('listSeason', pParams)
        sPlot, sThumbnail = self.extractDescriptionAndBackdrop(soup)

        oNav = soup.select_one('nav#season-nav')
        if not oNav:
            self.log.debug('listSeason - no match for: {}', url)
            return li

        for oA in oNav.select('a[data-season-pill]'):
            sSeason = self.soapAttr(oA, sAttr='data-season-pill')
            sUrl    = self.soapAttr(oA, sAttr='href')
            if not (sSeason and sUrl):
                continue
            sUrl = self.toAbsUrl(sUrl)
            li.add(self.getName(), 'LI', None,
                Params().dump({'site': self.getId(), 'action': 'listEpisodes', 'url': sUrl}),
                pSeason=sSeason, pPlot=sPlot, pIcon=sThumbnail, pPrevious=pParams)
        return li

    def listEpisodes(self, pParams):
        li, soup, url, request, response = self.initSoap('listEpisodes', pParams)
        sPlot, sThumbnail = self.extractDescriptionAndBackdrop(soup)

        oTable = soup.select_one('table.episode-table')
        if not oTable:
            self.log.debug('listEpisodes - no match for: {}', url)
            return li

        for oRow in oTable.select('tr.episode-row[onclick]'):
            sOnclick  = oRow.get('onclick', '')
            sUrl      = sOnclick.split("'")[1] if "'" in sOnclick else None
            sEpisode  = self.soapText(oRow, 'th.episode-number-cell')
            sDE       = self.soapText(oRow, 'strong.episode-title-ger')
            # ohne deutschen Titel (95 von 299 Zeilen in den Aufnahmen) den englischen nehmen
            sEN       = self.soapText(oRow, 'span.episode-title-eng')
            sLabel    = sDE or sEN
            if not ((sLabel or sEpisode) and sUrl):
                continue
            # Ohne Eintrag in "Wo anschauen" gibt es keine Hoster: Folge nicht anbieten
            if not oRow.select_one('td.episode-watch-cell img.watch-link'):
                self.log.debug('listEpisodes skip without watch link: {} {}', sEpisode, sLabel)
                continue
            sUrl = self.toAbsUrl(sUrl)
            li.add(self.getName(), 'LI', sLabel,
                Params().dump({'site': self.getId(), 'action': 'showHoster', 'url': sUrl}),
                pEpisode=sEpisode, pPlot=sPlot, pIcon=sThumbnail, pPrevious=pParams)
        return li

    def showHoster(self, pParams):
        li, soup, url, request, response = self.initSoap('showHoster', pParams, caching=False)

        if not response:
            self.log.debug('showHoster - empty response: {}', url)
            return li

        if 'alt="Profile picture"' not in response:
            self.log.debug('showHoster - not logged in: {}', url)
            if not self.login(pParams):
                return li
            li, soup, url, request, response = self.initSoap('showHoster', pParams, caching=False)
            if not response:
                self.log.debug('showHoster - empty response after login: {}', url)
                return li

        oHosterContainer = soup.select_one('div#episode-links')
        if not oHosterContainer:
            self.log.debug('showHoster - no match for: {}', url)
            return li

        for oButton in oHosterContainer.select('button.link-box[data-play-url][data-provider-name]'):
            if li.hosterLimitReached():
                break
            sName        = self.soapAttr(oButton, sAttr='data-provider-name')
            sLang        = self.soapAttr(oButton, sAttr='data-language-label')
            sRedirectUrl = self.soapAttr(oButton, sAttr='data-play-url')
            if not (sName and sRedirectUrl) or ResolveHoster.isBlockedHoster(sName)[0]:
                continue
            sResolvedUrl = self.redirectTarget(self.toAbsUrl(sRedirectUrl), url)
            if not sResolvedUrl:
                continue
            try:
                link = li.resolveHoster(sResolvedUrl)
            except Exception as e:
                self.log.error('showHoster - resolver failed for {}: {}', sResolvedUrl, e)
                continue
            if link:
                # Sprache als Feld (pLang), kein Markup im Namen
                li.add(self.getName(), 'HI', sName,
                    Params().dump({'action': 'play', 'url': link}),
                    pName=sName, pFolder=False, pLang=sLang or None, pPrevious=pParams)
        return li

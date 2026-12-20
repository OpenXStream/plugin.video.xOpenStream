# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
Aniworld (Stand 01.12.2026): Startseite, Serienliste, A–Z-Katalog, Genres, Suche, Staffeln, Folgen, Hoster.
"""

from ..utils.baseSite import BaseSite
from ..utils.listItemdto import ListItemDTO
from ..utils.params import Params
from ..utils.requestHandler import ResolveHoster
from ..utils.parser import Parser
import re


class Aniworld(BaseSite):
    DOMAINS = ['aniworld.to', 'aniworld.cc', '186.2.175.111']  # IP über http (schemeFor)
    DOMAIN = DOMAINS[0]

    def __init__(self):
        super().__init__()
        self.DOMAIN = self.getDomain()

        self.URL_MAIN = self.schemeFor(self.DOMAIN) + '://' + self.DOMAIN + '/'
        self.URL_NEW = self.URL_MAIN
        self.URL_SERIES = self.URL_MAIN + 'beliebte-animes'
        self.URL_CATALOG = self.URL_MAIN + 'animes'           # A–Z-Leiste
        self.URL_GENRE_CHIPS = self.URL_MAIN + 'suche'         # Genre-Chips (a.search-chip) auf der Suchseite
        self.URL_SEARCH = self.URL_MAIN + 'suche?term=%s'

    # --- contract methods

    def listMenu(self, pParams):
        li = ListItemDTO()
        li.add(self.getName(), 'DI', 30500, Params().dump({'site': self.getId(), 'action': 'listNew'}))         #new
        li.add(self.getName(), 'DI', 30503, Params().dump({'site': self.getId(), 'action': 'listSeries'}))      #series
        li.add(self.getName(), 'DI', 30505, Params().dump({'site': self.getId(), 'action': 'listByGenre'}))     #genre
        li.add(self.getName(), 'DI', 'AZ', Params().dump({'site': self.getId(), 'action': 'listByAZ'}))        #AZ
        li.add(self.getName(), 'DI', 30520, Params().dump({'site': self.getId(), 'action': 'listSearch'}))      #search
        return li

    def listNew(self, pParams):
        pParams.url = self.URL_NEW
        return self.parseCoverListItem(pParams)

    def listSeries(self, pParams):
        pParams.url = self.URL_SERIES
        return self.parseSeriesCards(pParams)

    def listSearch(self, pParams):
        pParams.url = self.URL_SEARCH % Parser.quotePlus(pParams.searchTerm)
        return self.parseSearchResults(pParams)

    # --- additional methods

    def listByGenre(self, pParams):
        pParams.url = self.URL_GENRE_CHIPS
        return self.parseGenreChips(pParams)

    def listByAZ(self, pParams):
        pParams.url = self.URL_CATALOG
        return self.parseAZ(pParams)

    # --- internal

    def _pageDescription(self, soup):
        """Handlung aus dem Meta-Tag description. Der SEO-Satz „Schaue … an. Alle Episoden online im Stream.“ fällt weg."""
        oMeta = soup.find('meta', attrs={'name': 'description'})
        sText = (oMeta.get('content') or '').strip() if oMeta else ''
        sText = re.sub(r'^Schaue .*? an\.\s*Alle Episoden online im Stream\.\s*', '', sText, flags=re.S)
        return sText or None

    def _seriesEntry(self, li, pParams, sName, sUrl, sThumbnail, sGenre=None):
        li.add(self.getName(), 'LI', sName,
            Params().dump({'site': self.getId(), 'action': 'listSeason', 'url': sUrl}),
            pIcon=sThumbnail, pPrevious=pParams)  # keine Genre-Angabe als Beschreibung: Name, bis eine echte Handlung da ist

    def parseCoverListItem(self, pParams):
        li, soup, url, request, response = self.initSoap('parseCoverListItem', pParams)

        # Startseite: Abschnitt „Neu auf AniWorld“, Karten als li.v2-shelf__item
        oSection = next((x for x in soup.select('section')
                         if x.find('h2', string=lambda t: t and 'Neu auf AniWorld' in t)), None)
        if not oSection:
            self.log.debug('parseCoverListItem - no match for: {}', url)
            return li

        for oItem in oSection.select('li.v2-shelf__item'):
            sName      = self.soapText(oItem, '.v2-poster__title')
            sUrl       = self.toAbsUrl(self.soapAttr(oItem, 'a.v2-poster[href]', sAttr='href'))
            sThumbnail = self.toAbsUrl(self.soapAttr(oItem, 'img[src]', sAttr='src'))
            sGenre     = self.soapText(oItem, '.v2-poster__sub')
            if sName and sUrl:
                self._seriesEntry(li, pParams, sName, sUrl, sThumbnail, sGenre)
        return li

    def parseSeriesCards(self, pParams):
        """Kartenraster (show-card): Name steht im Bild-alt. Dient Serienliste und A–Z."""
        li, soup, url, request, response = self.initSoap('parseSeriesCards', pParams)

        seen = set()
        for oCard in soup.select('a.show-card[href]'):
            sUrl = self.toAbsUrl(self.soapAttr(oCard, sAttr='href'))
            oImg = oCard.select_one('img[alt]')
            sName = (self.soapAttr(oImg, sAttr='alt') if oImg else '') or ''
            sThumbnail = self.toAbsUrl(self.soapAttr(oCard, 'img[src]', sAttr='src'))
            if not sName or not sUrl or sUrl in seen:
                continue
            seen.add(sUrl)
            self._seriesEntry(li, pParams, sName, sUrl, sThumbnail)

        # Seitenleiste: aktuelle Seite plus eins, dann der Link mit dieser Seitenzahl
        oCur = soup.select_one('.pager-btn.is-current')
        if oCur and oCur.get_text(strip=True).isdigit():
            sNextNr = str(int(oCur.get_text(strip=True)) + 1)
            oNext = next((a for a in soup.select('a.pager-btn[href]') if a.get_text(strip=True) == sNextNr), None)
            if oNext:
                sNextUrl = self.toAbsUrl(self.soapAttr(oNext, sAttr='href'))
                li.add(self.getName(), 'NP', 30600,
                    Params().dump({'site': self.getId(), 'action': 'parseSeriesCards', 'url': sNextUrl}))
        return li

    def parseSearchResults(self, pParams):
        li, soup, url, request, response = self.initSoap('parseSearchResults', pParams)

        seen = set()
        for oItem in soup.select('div.search-shelf__item'):
            oLink = oItem.select_one('a[href^="/anime/"]')
            if not oLink:
                continue
            sUrl = self.toAbsUrl(self.soapAttr(oLink, sAttr='href'))
            # nur Serien-Adressen (/anime/<name>), keine Staffel- oder Folgenlinks
            if sUrl in seen or '/staffel-' in sUrl or '/episode-' in sUrl:
                continue
            seen.add(sUrl)
            oImg = oItem.select_one('img[alt]')
            sName = (self.soapAttr(oImg, sAttr='alt') if oImg else '') or ''
            sThumbnail = self.toAbsUrl(self.soapAttr(oItem, 'img[src]', sAttr='src'))
            if sName:
                self._seriesEntry(li, pParams, sName, sUrl, sThumbnail)
        return li

    def parseAZ(self, pParams):
        li, soup, url, request, response = self.initSoap('parseAZ', pParams)

        seen = set()
        for oLink in soup.select('a.alphabet-link[href^="/katalog/"]'):
            sName = self.soapText(oLink)
            sUrl  = self.toAbsUrl(self.soapAttr(oLink, sAttr='href'))
            if sName and sUrl and sUrl not in seen:
                seen.add(sUrl)
                li.add(self.getName(), 'LI', sName,
                    Params().dump({'site': self.getId(), 'action': 'parseSeriesCards', 'url': sUrl}),
                    pIcon=self.getIcon(), pPrevious=pParams)
        return li

    def parseGenreChips(self, pParams):
        """Genres aus den Chips der Suchseite (/genre/<slug>). Jede Genre-Seite hat Karten und Seitenleiste."""
        li, soup, url, request, response = self.initSoap('parseGenreChips', pParams)

        seen = set()
        for oChip in soup.select('a.search-chip[href^="/genre/"]'):
            sName = self.soapText(oChip)
            sUrl  = self.toAbsUrl(self.soapAttr(oChip, sAttr='href'))
            if sName and sUrl and sUrl not in seen:
                seen.add(sUrl)
                li.add(self.getName(), 'LI', sName,
                    Params().dump({'site': self.getId(), 'action': 'parseSeriesCards', 'url': sUrl}),
                    pIcon=self.getIcon(), pPrevious=pParams)
        return li

    def listSeason(self, pParams):
        li, soup, url, request, response = self.initSoap('listSeason', pParams)

        oNav = soup.select_one('#season-nav')
        if not oNav:
            self.log.debug('listSeason - no nav for: {}', url)
            return li

        sDesc = self._pageDescription(soup)
        sThumbnail = self.toAbsUrl(self.soapAttr(soup, 'div.series-hero__poster img[data-src]', sAttr='data-src'))

        for oLink in oNav.select('a[data-season-pill][href]'):
            sNr = (self.soapText(oLink) or '').strip()
            sUrl = self.toAbsUrl(self.soapAttr(oLink, sAttr='href'))
            if sNr and sUrl:
                li.add(self.getName(), 'LI', None,
                    Params().dump({'site': self.getId(), 'action': 'showEpisodes', 'url': sUrl}),
                    pPlot=sDesc, pSeason=sNr, pIcon=sThumbnail, pPrevious=pParams)
        return li

    def _episodeTitles(self, soup):
        """Folgennummer -> Titel aus der Episodentabelle. Deutsch zuerst, sonst englisch (leer = kein Titel).
        Die Navigation oben hat nur Nummern, die Namen stehen nur in den Zeilen."""
        titles = {}
        for oRow in soup.select('tr.episode-row'):
            oNr = oRow.select_one('th.episode-number-cell')
            sNr = (self.soapText(oNr) or '').strip() if oNr else ''
            sTitle = ''
            for sSel in ('.episode-title-ger', '.episode-title-eng'):  # leeres deutsches Element fällt auf englisch zurück
                sTitle = (self.soapText(oRow, sSel) or '').strip()
                if sTitle:
                    break
            if sNr and sTitle:
                titles[sNr] = sTitle
        return titles

    def showEpisodes(self, pParams):
        li, soup, url, request, response = self.initSoap('showEpisodes', pParams)

        sThumbnail = self.toAbsUrl(self.soapAttr(soup, 'div.series-hero__poster img[data-src]', sAttr='data-src'))
        m = re.search(r'/staffel-(\d+)', url or '')
        sSeasonNr = m.group(1) if m else None

        titles = self._episodeTitles(soup)
        seen = set()
        for oLink in soup.select('ul.list-items-nav a.alphabet-link[href*="/episode-"]'):
            sEpisodeNr = (self.soapText(oLink) or '').strip()
            sUrl = self.toAbsUrl(self.soapAttr(oLink, sAttr='href'))
            if not sEpisodeNr or not sUrl or sUrl in seen:
                continue
            seen.add(sUrl)
            # Label „S01E05 - Titel“ baut ListItemDTO.add aus Staffel, Folge und Titel
            sTitle = titles.get(sEpisodeNr)
            li.add(self.getName(), 'LI', sTitle,
                Params().dump({'site': self.getId(), 'action': 'showHoster', 'url': sUrl}),
                pEpisode=sEpisodeNr, pSeason=sSeasonNr, pIcon=sThumbnail,
                pPrevious=pParams)
        return li

    def showHoster(self, pParams):
        li, soup, url, request, response = self.initSoap('showHoster', pParams, caching=False)

        oActive = soup.select_one('div#episode-links button.hb-lang.active')
        sLang = self._languageLabel(oActive.get('title') if oActive else '')

        oHosterContainer = soup.select_one('div#episode-links')
        if not oHosterContainer:
            self.log.debug('showHoster - no match for: {}', url)
            return li

        for oButton in oHosterContainer.select('button.link-box[data-play-url][data-provider-name]'):
            if li.hosterLimitReached():
                break
            sName        = self.soapAttr(oButton, sAttr='data-provider-name')
            sRedirectUrl = self.toAbsUrl(self.soapAttr(oButton, sAttr='data-play-url'))
            if not (sName and sRedirectUrl) or ResolveHoster.isBlockedHoster(sName)[0]:
                continue
            sResolvedUrl = self.redirectTarget(sRedirectUrl, url)
            if not sResolvedUrl:
                continue
            link = li.resolveHoster(sResolvedUrl)
            if link:
                li.add(self.getName(), 'HI', sName,
                    Params().dump({'action': 'play', 'url': link}),
                    pName=sName, pFolder=False, pPrevious=pParams, pLang=sLang)
        return li

    @staticmethod
    def _languageLabel(sTitle):
        """'Audio Japanisch · Untertitel Deutsch' -> 'OmU'; 'Audio Deutsch' -> 'Deutsch'."""
        sTitle = sTitle or ''
        if 'Audio Deutsch' in sTitle:
            return 'Deutsch'
        if 'Untertitel Deutsch' in sTitle:
            return 'OmU'
        return sTitle or None

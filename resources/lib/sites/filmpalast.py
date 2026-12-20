# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
"""
import re

from ..utils.baseSite import BaseSite
from ..utils.listItemdto import ListItemDTO
from ..utils.params import Params
from ..utils.requestHandler import ResolveHoster
from ..utils.parser import Parser
from ..utils.release import split_title_year, split_title_markers
from ..utils.release import parse_release, listing_episode


# Treffer je Suchseite (live 06.12.2026); eine Seite mit weniger Treffern ist die letzte
SEARCH_PAGE_SIZE = 32

class Filmpalast(BaseSite):
    DOMAINS = ['filmpalast.to']
    DOMAIN = DOMAINS[0]

    @staticmethod
    def _detail_description(soup):
        """Handlung der Folge/des Films (itemprop=description) von der Detailseite, sonst None."""
        el = soup.select_one('[itemprop="description"]')
        if not el:
            return None
        text = re.sub(r'\s+', ' ', el.get_text(' ', strip=True)).strip()
        return text[:500] if text else None

    @staticmethod
    def _detail_poster(soup):
        """Poster der Folge/des Films von der Detailseite (div.detail), sonst None."""
        for img in soup.select('div.detail img'):
            src = img.get('src') or img.get('data-src') or ''
            if '/files/movies/' in src:
                return src if src.startswith('http') else 'https://filmpalast.to' + src
        return None

    def __init__(self):
        super().__init__()
        self.DOMAIN = self.getDomain()

        self.URL_MAIN = 'https://' + self.DOMAIN
        self.URL_NEW = self.URL_MAIN
        self.URL_MOVIES = self.URL_MAIN + '/movies/%s'
        self.URL_SERIES = self.URL_MAIN + '/serien/view'
        self.URL_SEARCH = self.URL_MAIN + '/search/title/%s'

    # --- contract methods

    def listMenu(self, pParams):
        li = ListItemDTO()
        li.add(self.getName(), 'DI', 30500, Params().dump({'site': self.getId(), 'action': 'listNew'}))
        li.add(self.getName(), 'DI', 30502, Params().dump({'site': self.getId(), 'action': 'listMovie'}))
        li.add(self.getName(), 'DI', 30503, Params().dump({'site': self.getId(), 'action': 'listSeries'}))
        li.add(self.getName(), 'DI', 30505, Params().dump({'site': self.getId(), 'action': 'listByGenre'}))
        li.add(self.getName(), 'DI', 'Film A-Z', Params().dump({'site': self.getId(), 'action': 'listFilmsAZ'}))
        li.add(self.getName(), 'DI', 'Series A-Z', Params().dump({'site': self.getId(), 'action': 'listSeriesAZ'}))
        li.add(self.getName(), 'DI', 30520, Params().dump({'site': self.getId(), 'action': 'listSearch'}))
        return li

    def listNew(self, pParams):
        pParams.url = self.URL_NEW
        return self.listEntries(pParams)

    def listCinema(self, pParams):
        return self.listNew(pParams)

    def listMovie(self, pParams):
        pParams.url = self.URL_MOVIES % 'new'
        return self.listEntries(pParams)

    def listSeries(self, pParams):
        pParams.url = self.URL_SERIES
        return self.listEntries(pParams)

    def listSearch(self, pParams):
        pParams.url = self.URL_SEARCH % Parser.quotePlus(pParams.searchTerm)
        return self.listEntries(pParams)

    # --- additional methods

    def listByGenre(self, pParams):
        return self.listOptionValues('genre')

    def listFilmsAZ(self, pParams):
        return self.listOptionValues('movietitle')

    def listSeriesAZ(self, pParams):
        return self.listOptionValues('movietitle', self.URL_SERIES)

    # --- internal

    def listEntries(self, pParams):
        self.log.debug('listEntries {}', pParams)
        li, soup, url, request, response = self.initSoap('listEntries', pParams)

        def normalize_url(sValue):
            if not sValue:
                return None
            sValue = sValue.strip()
            sValue = self.toAbsUrl(sValue)
            sValue = sValue.replace('https://https://', 'https://')
            sValue = sValue.replace('http://https://', 'https://')
            sValue = sValue.replace('https://http://', 'http://')
            sValue = sValue.replace('https://filmpalast.to//filmpalast.to/', 'https://filmpalast.to/')
            sValue = sValue.replace('https://filmpalast.to/filmpalast.to/', 'https://filmpalast.to/')
            sValue = sValue.replace('https://filmpalast.to//stream/', 'https://filmpalast.to/stream/')
            sValue = sValue.replace('https://filmpalast.to//movies/', 'https://filmpalast.to/movies/')
            sValue = sValue.replace('https://filmpalast.to//search/', 'https://filmpalast.to/search/')
            sValue = sValue.replace('https://filmpalast.to//page/', 'https://filmpalast.to/page/')
            return sValue

        seenCards = set()  # (Titel, Jahr): gleiche Titel mit anderem Jahr bleiben
        for oArticle in soup.select('article'):
            oLink = oArticle.select_one('a[href][title]') or oArticle.select_one('a[href]')
            if not oLink:
                continue
            sUrl = self.soapAttr(oLink, sAttr='href')
            sName = self.soapText(oLink) or self.soapText(oArticle, 'h2') or self.soapText(oArticle, 'h3')
            # Karte einer Folge („Shogun S01E10“) oder Staffel („… Ringe der Macht S03“): hinter der Karte stehen
            # alle Staffeln, also bleibt nur der Serienname
            if sName:
                sName = re.sub(r'\s+S\d{1,2}E\d{1,3}\b.*$', '', sName).strip() or sName
                sName = re.sub(r'\s+S\d{1,2}\s*$', '', sName).strip() or sName
            # Marker (*ENGLISH*) und Jahr am Titelende in die Meta, nicht in den Titel
            sName, sMarkers = split_title_markers(sName)
            sName, sTitleYear = split_title_year(sName)
            if not sUrl or not sName:
                continue
            sUrl = normalize_url(self.toAbsUrl(sUrl))
            if not sUrl:
                continue

            sThumbnail = None
            # Poster zuerst (img.cover-opacity). Das erste Bild im Artikel ist oft ein Stern (themes/...)
            oThumb = oArticle.select_one('img.cover-opacity[src]') or next(
                (x for x in oArticle.select('img[src]') if 'themes/' not in x.get('src', '')), None)
            if oThumb:
                sThumbnail = self.soapAttr(oThumb, sAttr='src')
            if sThumbnail:
                sThumbnail = normalize_url(self.toAbsUrl(sThumbnail))

            sDesc = self.soapText(oArticle, 'small') or self.soapText(oArticle, 'div') or sName
            sDesc = re.sub(r'\s+', ' ', sDesc).strip() if sDesc else sName
            # Metazeile (Views/Votes/Imdb, Stimmen) ist keine Beschreibung: Titel nehmen
            if not sDesc or re.search(r'Views:|Votes:|Imdb:|Stimmen', sDesc):
                sDesc = sName
            shortName = re.sub(r'\s*S\d+E\d+.*$', '', sName).strip()
            if not shortName:
                shortName = sName
            if (shortName, sTitleYear, sMarkers.get('lang')) not in seenCards:
                seenCards.add((shortName, sTitleYear, sMarkers.get('lang')))
                li.add(
                    self.getName(), 'LI', shortName,
                    Params().dump({'site': self.getId(), 'action': 'listFilmOrSeries', 'url': sUrl}),
                    pIcon=sThumbnail, pPlot=sDesc, pYear=sTitleYear or None,
                    pLang=sMarkers.get('lang'), pSource=sMarkers.get('source'), pResolution=sMarkers.get('resolution'),
                    pName=sName, pPrevious=pParams,
                )

        nextUrls = []
        for oNext in soup.select('a[href*="/page/"]'):
            sNextUrl = self.soapAttr(oNext, sAttr='href')
            if not sNextUrl:
                continue
            sNextUrl = normalize_url(self.toAbsUrl(sNextUrl))
            if sNextUrl and sNextUrl != url:
                nextUrls.append(sNextUrl)

        if not nextUrls:
            mSearch = re.match(r'(.*/search/.+?)(?:/(\d+))?/?$', url or '')
            if mSearch:
                # Suche/Genre/A-Z ohne Blätter-Links: Seiten heißen …/<begriff>/2, /3; weiter nur nach voller Seite
                if len(soup.select('article')) >= SEARCH_PAGE_SIZE:
                    nextUrls.append('%s/%d' % (mSearch.group(1), int(mSearch.group(2) or 1) + 1))
            elif '/movies/' in url and '/page/' not in url:
                nextUrls.append(url.rstrip('/') + '/page/2')
            elif url.endswith('/filmpalast.to'):
                nextUrls.append('https://filmpalast.to/page/2')

        for sNextUrl in nextUrls[:1]:
            li.add(self.getName(), 'NP', 30600, Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': sNextUrl}))
        return li

    def listFilmOrSeries(self, pParams):
        check = self.listEpisodes(pParams)
        if check and check.len() > 0:
            return check
        return self.listHosters(pParams)

    def listSeasons(self, pParams):
        """Alte Favoriten (Staffel-Ebene): jetzt direkt alle Folgen."""
        return self.listEpisodes(pParams)

    @staticmethod
    def _seasonOf(oSeason):
        """Staffelnummer eines div.staffelWrapperLoop: Klasse loop_N, sonst Zahl in der id."""
        for value in oSeason.get('class', []):
            match = re.search(r'loop_(\d+)', value)
            if match:
                return match.group(1)
        match = re.search(r'\d+', oSeason.get('id', '') or '')
        return match.group(0) if match else None

    def listEpisodes(self, pParams):
        """Alle Folgen aller Staffeln flach: die Seite enthält sie schon (ein Abruf, keine Staffel-Ebene).
        Mit season (alte Favoriten) nur diese Staffel. Ohne Staffel-Blöcke (Film) leer."""
        self.log.debug('listEpisodes {}', pParams)
        pUrl = pParams.url
        li, soup, _, _, _ = self.initSoap('listEpisodes', pParams, pUrl=pUrl, bypass_dns=True)

        sDesc = None
        oMeta = soup.select_one('meta[name="description"]')
        if oMeta:
            # SEO-Präfix ("… HD stream online anschauen - ") vor der echten Handlung entfernen
            sDesc = re.sub(r'^.*?(?:anschauen|ansehen)\s*-\s*', '', oMeta.get('content') or '', flags=re.I).strip() or None

        sIcon = None
        oOgImage = soup.select_one('meta[property="og:image"]')
        if oOgImage:
            sIcon = self.toAbsUrl(oOgImage.get('content'))
            if sIcon and 'no-cover' in sIcon:
                sIcon = None

        blocks = [(self._seasonOf(o), o) for o in soup.select('div.staffelWrapperLoop')]
        blocks = [(season, o) for season, o in blocks if season]
        if pParams.season:
            blocks = [(season, o) for season, o in blocks if season == str(pParams.season)] or [(pParams.season, soup)]

        entries = []
        for sBlockSeason, oBlock in blocks:
            for oLink in oBlock.select('a.getStaffelStream[href]'):
                sUrl = self.toAbsUrl(self.soapAttr(oLink, sAttr='href'))
                sName = self.soapText(oLink)
                if not (sUrl and sName):
                    continue
                # Noch nicht erschienene Folgen ("BALD") nicht aufnehmen. Vor listing_episode prüfen,
                # denn der Zusatz steht hinter dem Folgennamen.
                if re.search(r'\bBALD\b', sName):
                    self.log.debug('listEpisodes skip unreleased (BALD): {}', sName)
                    continue
                # Label „S01E01 - Anjin“ baut ListItemDTO.add aus den Feldern
                sSeason, sEpisode, sTitle = listing_episode(sName)
                entries.append((sSeason or sBlockSeason, sEpisode, sTitle, sUrl))

        def order(e):
            return tuple(int(x) if x and str(x).isdigit() else 0 for x in e[:2])
        for sSeason, sEpisode, sTitle, sUrl in sorted(entries, key=order):
            li.add(
                self.getName(), 'LI', sTitle,
                Params().dump({'site': self.getId(), 'action': 'listHosters', 'url': sUrl}),
                pIcon=sIcon, pPlot=sDesc, pPrevious=pParams, pSeason=sSeason, pEpisode=sEpisode
            )
        return li

    def listHosters(self, pParams):
        pUrl = self.toAbsUrl(pParams.url)
        li, soup, _, _, sHtmlContent = self.initSoap('listHosters', pParams, pUrl=pUrl, caching=False, bypass_dns=True)

        # Wie in der Nightly-Version (sites/filmpalast.py showHosters): Jeder Hoster steht als
        # Block "hostName">NAME ... dann die URL. Der Name hat meist ein " HD" am Ende.
        # Release-Name der Seite (class="rb") liefert Sprache, Auflösung, Quelle
        releaseMatch = re.search(r'class="rb">([^<]+)', sHtmlContent or '')
        info = parse_release(releaseMatch.group(1).strip()) if releaseMatch else parse_release('')
        lang = '/'.join(info['languages']) if info['languages'] else None
        # Auflösung und Quelle nur, wenn die Seite sie nennt (Schema wie release.py: "1080p", "WEB")
        resolution = info['resolution'] or None
        source = info['source'] or None

        seen = set()
        for sName, sUrl in re.findall(r'hostName">([^<]+).*?(http[^"]+)', sHtmlContent or ''):
            if li.hosterLimitReached():
                break
            sName = sName.split(' HD')[0].strip()
            sUrl = sUrl.strip()
            if not sName or not sUrl or sUrl in seen or 'filmpalast.to' in sUrl:
                continue
            seen.add(sUrl)
            if ResolveHoster.isBlockedHoster(sUrl)[0]:
                continue
            if sName in ('Filemoon', 'Swiftload', 'Vidhide'):
                # Diese Hoster brauchen die Hauptdomain als Referer
                sUrl = sUrl + '$$' + self.URL_MAIN.rstrip('/') + '/'
            link = li.resolveHoster(sUrl)
            if link:
                # Titel nur der Hoster-Name wie bei allen Sites; Sprache, Auflösung, Quelle stehen in der Meta
                li.add(
                    self.getName(), 'HI', sName,
                    Params().dump({'action': 'play', 'url': link}),
                    pResolution=resolution,
                    pSource=source,
                    pLang=lang,
                    pIcon=self._detail_poster(soup), pPlot=self._detail_description(soup),
                    pName=sName,
                    pFolder=False,
                    pPrevious=pParams,
                )
        return li

    def listOptionValues(self, sOptionGroup, sUrl=None):
        sUrl = sUrl if sUrl else self.URL_MAIN
        li = ListItemDTO()
        pParams = Params()
        pParams.url = sUrl
        li, soup, url, request, response = self.initSoap('listOptionValues', pParams)
        oSection = soup.select_one(f'section[id="{sOptionGroup}"]')
        if not oSection:
            oSection = soup.select_one(f'div[id="{sOptionGroup}"]')
        if not oSection:
            return li

        for oLink in oSection.select('a[href]'):
            sName = self.soapText(oLink)
            sLink = self.toAbsUrl(self.soapAttr(oLink, sAttr='href'))
            if not (sName and sLink):
                continue
            li.add(self.getName(), 'LI', sName, 
                   Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': sLink}),
                   pPrevious=pParams)
        return li

    def _parsePage(self, sHtmlContent):
        return False, []

    def _getNextPageUrl(self, sHtmlContent):
        return None
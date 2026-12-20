# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
"""

from ..utils.baseSite import BaseSite, next_payload
from ..utils.listItemdto import ListItemDTO
from ..utils.params import Params
from ..utils.requestHandler import ResolveHoster
from ..utils.parser import Parser
from ..utils.devideosrc import Devideosrc, add_sources
from html import unescape as html_unescape
import re


class StreamCloud(BaseSite):
    DOMAINS = ['streamcloud.date']
    DOMAIN = DOMAINS[0]

    def __init__(self):
        super().__init__()
        self.DOMAIN = self.getDomain()

        self.URL_MAIN = 'https://' + self.DOMAIN + '/'
        self.URL_NEW = self.URL_MAIN + 'filme/'
        self.URL_CINEMA = self.URL_MAIN + 'kinofilme/'
        self.URL_MOVIES = self.URL_MAIN + 'filme/'
        self.URL_SERIES = self.URL_MAIN + 'serien/'
        self.URL_SEARCH = self.URL_MAIN + 'suche?q=%s'
        self.URL_FAVOURITE_MOVIE_PAGE = self.URL_MAIN + 'beliebte-filme/'
        self.URL_MAINPAGE = self.URL_MAIN + 'streamcloud/'

    # --- contract methods

    def listMenu(self, pParams):
        li = ListItemDTO()
        li.add(self.getName(), 'DI', 30500, Params().dump({'site': self.getId(), 'action': 'listNew'}))
        li.add(self.getName(), 'DI', 30501, Params().dump({'site': self.getId(), 'action': 'listCinema'}))
        li.add(self.getName(), 'DI', 30502, Params().dump({'site': self.getId(), 'action': 'listMovie'}))
        li.add(self.getName(), 'DI', 30503, Params().dump({'site': self.getId(), 'action': 'listSeries'}))
        li.add(self.getName(), 'DI', 30504, Params().dump({'site': self.getId(), 'action': 'listByYear'}))
        li.add(self.getName(), 'DI', 30505, Params().dump({'site': self.getId(), 'action': 'listByGenre'}))
        li.add(self.getName(), 'DI', 30506, Params().dump({'site': self.getId(), 'action': 'listByCountry'}))
        li.add(self.getName(), 'DI', 30520, Params().dump({'site': self.getId(), 'action': 'listSearch'}))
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
        # Die Seite sucht nach einzelnen Wörtern (bis 60 Treffer, wenige passend): nur passende behalten
        return self.keepMatching(self.listEntries(pParams), pParams.searchTerm)

    # --- additional methods

    def listByYear(self, pParams):
        """Jahr, das der Nutzer eingegeben hat (pParams.searchYear): nur die Titel dieses Jahres."""
        sYear = pParams.searchYear or ''
        pParams.url = self.URL_MAIN + 'discover?von=%s&bis=%s&sort=neu' % (sYear, sYear)
        return self.listEntries(pParams)

    def listByGenre(self, pParams):
        return self._filterEntries('g', lambda v: self.URL_MAIN + 'discover?g=%s&sort=neu' % v, pParams)

    def listByCountry(self, pParams):
        return self._filterEntries('l', lambda v: self.URL_MAIN + 'discover?l=%s&sort=neu' % v, pParams)

    def _filterEntries(self, sSelect, buildUrl, pParams):
        """Optionen eines Filters der Entdecken-Seite. Je Eintrag die gefilterte Liste (neueste zuerst)."""
        li = ListItemDTO()
        html, _ = self.fetch(self.URL_MAIN + 'discover')
        m = re.search(r'<select[^>]*name="%s"[^>]*>(.*?)</select>' % sSelect, html, re.S)
        if not m:
            self.log.debug('Filter {} nicht gefunden', sSelect)
            return li
        for sValue, sName in re.findall(r'<option[^>]*value="([^"]*)"[^>]*>([^<]*)</option>', m.group(1)):
            sValue, sName = sValue.strip(), html_unescape(sName).strip()
            if not sValue or not sName:
                continue  # „Alle Genres“/„Alle Länder“/„egal“ ohne Wert
            li.add(self.getName(), 'LI', sName,
                Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': buildUrl(sValue)}),
                pIcon=self.getIcon(),
                pName=sName, pPrevious=pParams)
        return li

    # --- internal


    def listEntries(self, pParams):
        self.log.debug('listEntries {}', pParams)
        li, soup, url, request, response = self.initSoap('listEntries', pParams)
        if not soup:
            return li

        for oPost in soup.select('.grid a.cv[href]'):
            sUrl = self.soapAttr(oPost, sAttr='href')
            sName = oPost.get('title') or self.soapText(oPost, '.cv-t')
            if not sUrl:
                continue
            sUrl = self.toAbsUrl(sUrl)
            sName = ' '.join((sName or '').split())
            if not sName or not sUrl:
                continue

            oThumb = oPost.select_one('img[src]')
            sThumbnail = self.soapAttr(oThumb, sAttr='src') if oThumb else None
            if sThumbnail:
                sThumbnail = self.toAbsUrl(sThumbnail)
            if not sThumbnail:
                sThumbnail = self.getIcon()

            # Metazeile ("2026 · ★ 3,7") ist keine Beschreibung: nur das Jahr übernehmen
            sMeta = ' '.join((self.soapText(oPost, '.cv-m') or '').split())
            mYear = re.search(r'\b(19|20)\d{2}\b', sMeta)
            sYear = mYear.group(0) if mYear else None

            if not li.contains('label', sName):
                li.add(self.getName(), 'LI', sName,
                    Params().dump({'site': self.getId(), 'action': 'listFilmOrSeries', 'url': sUrl}),
                    pYear=sYear, pIcon=sThumbnail, pName=sName, pPrevious=pParams)

        for oNext in soup.select('a[href*="/page/"]'):
            href = self.soapAttr(oNext, sAttr='href')
            text = (self.soapText(oNext) or '').strip()
            if not href:
                continue
            if text.lower() == 'next >' or text.isdigit() or 'next' in text.lower():
                sNextUrl = self.toAbsUrl(href)
                if sNextUrl and sNextUrl != url:
                    li.add(self.getName(), 'NP', 30600,
                        Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': sNextUrl}))
                    break
        return li

    def listFilmOrSeries(self, pParams):
        """Serie erkennen (Datenpaket mit Staffeln) und Staffeln zeigen. Sonst wie bisher: Hoster des Films."""
        self.log.debug('listFilmOrSeries {}', pParams)
        data = next_payload(self.fetch(pParams.url)[0])
        if '"stagioni"' in data:
            return self._seriesSeasons(data, pParams)
        hosters = self.listHosters(pParams)
        if hosters and hosters.len() > 0:
            return hosters
        return self.listEpisodes(pParams)

    def _seriesSeasons(self, data, pParams):
        li = ListItemDTO()
        imdb = re.search(r'"imdb":"(tt\d+)"', data)
        media = re.search(r'"mediaId":(\d+)', data)
        if not imdb or not media:
            return li
        seasons = sorted({int(s) for s in re.findall(r'"season_number":(\d+),"name":"Staffel', data)})
        for iSeason in seasons:
            li.add(self.getName(), 'DI', None,
                   Params().dump({'site': self.getId(), 'action': 'listSeasonEpisodes', 'mediaId': media.group(1),
                                  'imdb': imdb.group(1), 'season': str(iSeason)}),
                   pSeason=str(iSeason), pPrevious=pParams)
        return li

    def listSeasonEpisodes(self, pParams):
        """Folgen einer Staffel über die Seiten-API. Die Beschreibung kommt aus „overview“."""
        self.log.debug('listSeasonEpisodes {}', pParams)
        li = ListItemDTO()
        api = '%s/api/folgen?m=%s&s=%s' % (self.URL_MAIN.rstrip('/'), pParams.get('mediaId'), pParams.get('season'))
        data, _ = self.fetchJson(api, caching=False)
        if not isinstance(data, dict):
            self.log.error('Folgen nicht lesbar: {}', api)
            return li
        episodes = data.get('episodi', [])
        for ep in episodes:
            iEpisode = int(ep.get('episode_number') or 0)
            if not iEpisode or not ep.get('stream_available'):
                continue  # noch nicht erschienen
            sTitle = (ep.get('name') or '').strip()
            li.add(self.getName(), 'LI', sTitle,
                   Params().dump({'site': self.getId(), 'action': 'listSeriesHosters', 'imdb': pParams.get('imdb'),
                                  'season': pParams.get('season'), 'episode': str(iEpisode)}),
                   pPlot=(ep.get('overview') or None), pEpisode=str(iEpisode),
                   pSeason=pParams.get('season'), pPrevious=pParams)
        return li

    def listSeriesHosters(self, pParams):
        """Hoster einer Folge: der devideosrc-Player der Folge (IMDb-ID, Staffel, Folge)."""
        self.log.debug('listSeriesHosters {}', pParams)
        li = ListItemDTO()
        Devideosrc(pParams.get('imdb'), 'tv').add_sources(li, pParams, self.getName(),
                                                          season=pParams.get('season'), episode=pParams.get('episode'))
        return li

    def listEpisodes(self, pParams):
        li = ListItemDTO()
        _, soup, _, _, _ = self.initSoap('listEpisodes', pParams)
        if not soup:
            return li

        for oLink in soup.select('a[href*="supervideo"], a[href*="streamtape"], a[href*="dood"], a[href*="youtube"], a[href*="vimeo"]'):
            href = self.toAbsUrl(self.soapAttr(oLink, sAttr='href'))
            text = self.soapText(oLink) or 'Episode'
            if not href:
                continue
            li.add(self.getName(), 'LI', text,
                Params().dump({'site': self.getId(), 'action': 'listEpisodeHosters', 'url': href}),
                pName=text, pPrevious=pParams)
        return li

    def listEpisodeHosters(self, pParams):
        pUrl = pParams.url
        li = ListItemDTO()
        if not pUrl:
            return li
        pUrl = self.toAbsUrl(pUrl)
        sName = ResolveHoster.nameFromUrl(pUrl)
        if ResolveHoster.isBlockedHoster(sName)[0]:
            return li
        link = li.resolveHoster(pUrl)
        if link:
            li.add(self.getName(), 'HI', sName,
                Params().dump({'action': 'play', 'url': link}),
                pName=sName, pFolder=False, pPrevious=pParams)
        return li

    def listHosters(self, pParams):
        self.log.debug('listHosters {}', pParams)
        li = ListItemDTO()
        _, soup, _, _, _ = self.initSoap('listHosters', pParams, caching=False)
        if not soup:
            return li

        seen = set()

        for oEmbed in soup.select('iframe[src]'):
            if li.hosterLimitReached():
                break
            embed_url = self.soapAttr(oEmbed, sAttr='src')
            if not embed_url or 'devideosrc.co' not in embed_url:
                continue

            embed_url = self.toAbsUrl(embed_url)

            add_sources(li, embed_url, pParams, self.getName(), seen)

        return li

    def listOptionValues(self, sOptionGroup):
        return self.listByGenre(Params())

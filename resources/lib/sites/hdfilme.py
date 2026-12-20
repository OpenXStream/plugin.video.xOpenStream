# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
"""
import re

from ..utils.baseSite import BaseSite
from ..utils.listItemdto import ListItemDTO
from ..utils.params import Params
from ..utils.parser import Parser
from ..utils.release import split_title_markers
from ..utils.devideosrc import Devideosrc, add_sources, add_mirrors


class HdFilme(BaseSite):
    # Alle früheren Domains (hdfilme.cards, hd-filme.skin, hd-filme.asia) leiten hierher um (07.12.2026)
    DOMAINS = ['hdfilme-tv.co']
    DOMAIN = DOMAINS[0]

    def __init__(self):
        super().__init__()
        self.DOMAIN = self.getDomain()

        self.URL_MAIN = 'https://' + self.DOMAIN + '/'
        self.URL_NEW = self.URL_MAIN + 'kinofilme-online/'
        self.URL_KINO = self.URL_MAIN + 'aktuelle-kinofilme-im-kino/'
        self.URL_MOVIES = self.URL_MAIN + 'kinofilme-online'
        self.URL_SERIES = self.URL_MAIN + 'serienstream-deutsch/'
        self.URL_SEARCH = self.URL_MAIN + '?story=%s&do=search&subaction=search'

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
        pParams.url = self.URL_KINO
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
        sYear = pParams.searchYear or '2025'
        searchUrl = self.URL_MAIN + 'xfsearch/' + sYear + '/'
        pParams.url = searchUrl
        return self.listEntries(pParams)

    def listByGenre(self, pParams):
        return self.listOptionValues('KATEGORIE')

    def listByCountry(self, pParams):
        return self.listOptionValues('LAND')

    # --- internal

    def listEntries(self, pParams):
        self.log.debug('listEntries {}', pParams)
        li, soup, url, request, response = self.initSoap('listEntries', pParams)

        seenCards = set()  # (Titel, Qualität): dieselbe Karte nicht doppelt, verschiedene Qualitäten bleiben
        for oCard in soup.select('div.box-product'):
            oLink = oCard.select_one('a.movie-poster-link[href], .movie-title a[href], a[href]')
            if not oLink:
                continue

            sUrl = self.toAbsUrl(self.soapAttr(oLink, sAttr='href'))
            sName = (self.soapText(oLink) or self.soapAttr(oLink, sAttr='title') or self.soapText(oCard, '.movie-title')
                     or self.soapText(oCard, 'h3'))
            if not sUrl or not sName:
                continue
            sName = re.sub(r'\s+', ' ', sName).strip()
            sName = re.sub(r'\s+poster.*$', '', sName, flags=re.I).strip()
            # Marker am Titelende (*English*, [HD]) in die Meta, nicht in den Titel
            sName, sMarkers = split_title_markers(sName)
            if not sName:
                continue

            sThumbnail = None
            oThumb = oCard.select_one('img.lazyload[data-src], img[data-src], img[src]')
            if oThumb:
                sThumbnail = self.soapAttr(oThumb, sAttr='data-src') or self.soapAttr(oThumb, sAttr='src')
                sThumbnail = self.toAbsUrl(sThumbnail)

            sQuality = self.soapText(oCard, '.movie-quality')
            sYear = None
            for sel in ['.movie-meta span', '.movie-meta', '.movie-caption .movie-meta']:
                sMeta = self.soapText(oCard, sel)
                if sMeta:
                    m = re.search(r'(\d{4})', sMeta)
                    if m:
                        sYear = m.group(1)
                        break

            # Staffel-Karte „Titel - Staffel n“: hinter der Seite stehen alle Staffeln (devideosrc, type=tv),
            # daher je Serie ein Eintrag; die Folgen kommen flach aus der Plattform (listHosters)
            mSeason = re.match(r'^(.*?)\s*-\s*Staffel\s*(\d+)\b', sName, re.I)
            if mSeason and mSeason.group(1).strip():
                sName = mSeason.group(1).strip()
                if li.contains('label', sName):
                    continue

            sPlot = sName  # keine bessere Beschreibung auf der Liste: Name, die Qualität steht im Feld
            if (sName, sQuality, sMarkers.get('lang')) not in seenCards:
                seenCards.add((sName, sQuality, sMarkers.get('lang')))
                # Qualität gehört nicht in den Titel: sie steht in der Meta (Auflösung/Quelle) und auf der Hoster-Seite
                li.add(
                    self.getName(), 'LI', sName,
                    Params().dump({'site': self.getId(), 'action': 'listFilmOrSeries', 'url': sUrl}),
                    pQuality=sQuality, pResolution=sMarkers.get('resolution'), pSource=sMarkers.get('source'),
                    pLang=sMarkers.get('lang'), pYear=sYear, pIcon=sThumbnail,
                    pPlot=sPlot, pName=sName, pPrevious=pParams
                )

        nextUrls = []
        for oNext in soup.select('a[href*="/page/"]'):
            sNextUrl = self.toAbsUrl(self.soapAttr(oNext, sAttr='href'))
            if sNextUrl and sNextUrl != url and 'page/' in sNextUrl:
                nextUrls.append(sNextUrl)

        for sNextUrl in nextUrls[:1]:
            li.add(self.getName(), 'NP', 30600, Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': sNextUrl}))

        return li

    def listFilmOrSeries(self, pParams):
        # Film: Hoster; Serie: listHosters erkennt den Serien-Player und liefert die Folgenliste
        return self.listHosters(pParams)

    @staticmethod
    def _serialImdb(sScript):
        """IMDb-ID aus dem Player-Skript einer Serienseite, '' wenn keine.
        Formen: var rawImdb = String('tt…' || '').trim()  (Stand 04.12.2026), var imdb = 'tt…', fertige Adresse."""
        m = re.search(r"var\s+(?:rawImdb|imdb)\s*=\s*(?:String\()?\s*['\"]\s*(tt\d+)", sScript or '', re.I) \
            or re.search(r"devideosrc\.co/serial/(tt\d+)", sScript or '', re.I)
        return m.group(1) if m else ''

    def _platformEpisodes(self, imdb, pParams):
        """Alle Folgen einer devideosrc-Serie flach (nur Folgen mit Hostern), sortiert nach Staffel und Folge."""
        li = ListItemDTO()
        for (iSeason, iEpisode), oEp in sorted(Devideosrc(imdb, 'tv').series().items()):
            if not oEp['sources']:
                continue
            # Platzhalter „Episode N“ der Plattform zählt nicht als Titel
            sTitle = oEp['title'] if not re.match(r'^Episode\s+\d+$', oEp['title'] or '', re.I) else ''
            li.add(self.getName(), 'LI', sTitle,
                   Params().dump({'site': self.getId(), 'action': 'listEpisodeHosters', 'imdb': imdb,
                                  'season': str(iSeason), 'episode': str(iEpisode)}),
                   pSeason=str(iSeason), pEpisode=str(iEpisode),
                   pPlot=oEp['description'] or None, pPrevious=pParams)
        return li

    def listEpisodeHosters(self, pParams):
        li = ListItemDTO()
        if pParams.get('imdb'):
            Devideosrc(pParams.get('imdb'), 'tv').add_sources(li, pParams, self.getName(),
                                                              season=pParams.get('season'), episode=pParams.get('episode'))
        return li

    def listHosters(self, pParams):
        self.log.debug('listHosters {}', pParams)
        li, soup, url, request, response = self.initSoap('listHosters', pParams, caching=False)

        # Serie: das Skript der Seite baut den Player devideosrc.co/serial/<imdb>. Die Folgen samt Hostern
        # liefert die Plattform in einem Aufruf; hier entsteht daraus die flache Folgenliste.
        script = soup.find('script', string=lambda v: v and 'devideosrc.co/serial/' in v)
        imdb = self._serialImdb(script.string) if script and script.string else ''
        if imdb:
            return self._platformEpisodes(imdb, pParams)

        seen = set()

        def add_hoster(sUrl, sName='Hoster'):
            if li.hosterLimitReached():
                return
            if not sUrl:
                return
            sUrl = sUrl.strip()
            if not sUrl or sUrl in seen:
                return
            sUrl = self.toAbsUrl(sUrl)
            seen.add(sUrl)
            self.addHoster(li, sUrl, pParams, sName)

        add_mirrors(li, soup, pParams, self.getName(), seen)

        for oEmbed in soup.select('iframe[src]'):
            embed_url = self.soapAttr(oEmbed, sAttr='src')
            if not embed_url or 'devideosrc.co' not in embed_url:
                continue
            embed_url = self.toAbsUrl(embed_url)

            add_sources(li, embed_url, pParams, self.getName(), seen)

        for oLink in soup.select('a[href*="playervpn"], a[href*="engine/"], a[href*="/e/"]'):
            sUrl = self.soapAttr(oLink, sAttr='href')
            sName = self.soapText(oLink) or oLink.get('id') or 'Hoster'
            add_hoster(sUrl, sName)

        if li.len() == 0:
            script_text = response or ''
            for oScript in soup.select('script'):
                sText = oScript.get_text(' ', strip=True) or ''
                script_text += '\n' + sText

            for sMatch in re.findall(r'data-link=["\']([^"\']+)["\']', script_text, re.I):
                add_hoster(sMatch, 'Hoster')

            for oScript in soup.select('script'):
                sText = oScript.get_text(' ', strip=True) or ''
                script_text += '\n' + sText

            for sMatch in re.findall(r'href=["\']([^"\']+playervpn[^"\']*)["\']', script_text, re.I):
                add_hoster(sMatch, 'Hoster')

        return li

    def listOptionValues(self, sOptionGroup):
        self.log.debug('listOptionValues {}', sOptionGroup)
        li = ListItemDTO()
        pParams = Params(); pParams.url = self.URL_MAIN
        li, soup, url, request, response = self.initSoap('listOptionValues', pParams)

        target = (sOptionGroup or '').upper()

        if target == 'LAND':
            seen = set()
            country_entries = []
            for oA in soup.select('a[href]'):
                sUrl = self.soapAttr(oA, sAttr='href')
                sName = self.soapText(oA)
                if not sUrl or not sName:
                    continue
                if '/xfsearch/' not in sUrl.lower():
                    continue
                if re.search(r'\b(19|20)\d{2}\b', sName):
                    continue  # Jahre („2025“, „FILME 2025“) stehen im selben Pfad wie die Länder
                sUrl = self.toAbsUrl(sUrl)
                if sUrl in seen:
                    continue
                seen.add(sUrl)
                country_entries.append((sName, sUrl))

            if len(country_entries) > 0:
                # Prioritize Deutschland if available
                for sName, sUrl in country_entries:
                    if 'deutschland' in sName.lower():
                        li.add(self.getName(), 'LI', sName,
                               Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': sUrl}),
                               pName=sName)
                        country_entries.remove((sName, sUrl))
                        break

                # Add remaining countries
                for sName, sUrl in country_entries:
                    li.add(self.getName(), 'LI', sName,
                           Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': sUrl}),
                           pName=sName)

            if li.len() > 0:
                return li

        for oLi in soup.select('li'):
            oGroupLink = oLi.select_one('a[href="#"]')
            if not oGroupLink:
                continue
            if (self.soapText(oGroupLink) or '').upper() != target:
                continue
            for oA in oLi.select('ul a[href]'):
                sName = self.soapText(oA)
                sUrl = self.soapAttr(oA, sAttr='href')
                if not sName or not sUrl or sUrl == '#':
                    continue
                sUrl = self.toAbsUrl(sUrl)
                li.add(self.getName(), 'LI', sName, Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': sUrl}))
            if li.len() > 0:
                return li
        return li
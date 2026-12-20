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
from ..utils.release import split_title_year


_PLAYER_CALL = re.compile(r'(\w+)\.show\((\d+),\s*\[')
# Name ist nur die Kennung („Folge 3“, „S01E03“): kein Folgentitel
_GENERIC_EPISODE = re.compile(r'^\s*((folge|episode|staffel|season)\s*\d+\s*)+$|^\s*S\d+\s*E\d+\s*$', re.IGNORECASE)


class KinoGer(BaseSite):
    DOMAINS = ['kinoger.com', 'kinoger.to']
    DOMAIN = DOMAINS[0]

    @staticmethod
    def _players(html):
        """Player der Seite als [(Skriptobjekt, [Block je Staffel, [Links]])]. Film: ein Block mit einem Link.
        Jeder Player kommt einmal vor (die Seite ruft ihn je Staffel nicht erneut auf)."""
        html = html or ''
        out, names = [], set()
        for m in _PLAYER_CALL.finditer(html):
            if m.group(1) in names:
                continue
            start = m.end() - 1  # Position der äußeren „[“
            depth, j = 0, start
            while j < len(html):
                c = html[j]
                if c == '[':
                    depth += 1
                elif c == ']':
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            blocks = []
            for inner in re.findall(r'\[([^\[\]]*)\]', html[start:j + 1]):
                urls = re.findall(r"'\s*(https?://[^'\s]+)\s*'", inner)  # die Seite setzt Leerzeichen vor manche Links
                if urls:
                    blocks.append(urls)
            if blocks:
                names.add(m.group(1))
                out.append((m.group(1), blocks))
        return out

    @staticmethod
    def _episodeNumbers(*texts):
        """(Staffel, Folge) aus Texten wie „S01E03“, „Staffel 2 Folge 3“, „/staffel-2/episode-3“; fehlt etwas: None."""
        texts = [t or '' for t in texts]
        for t in texts:
            m = re.search(r'\bS(\d+)\s*E(\d+)', t, re.IGNORECASE)
            if m:
                return str(int(m.group(1))), str(int(m.group(2)))
        season = episode = None
        for t in texts:
            m = season is None and re.search(r'(?:staffel|season)[\s_/-]*(\d+)', t, re.IGNORECASE)
            if m:
                season = str(int(m.group(1)))
            m = episode is None and re.search(r'(?:folge|episode)[\s_/-]*(\d+)', t, re.IGNORECASE)
            if m:
                episode = str(int(m.group(1)))
        return season, episode

    @staticmethod
    def _is_series(players):
        """Serie: mehr als ein Block je Player oder mehrere Folgen in einem Block."""
        return any(len(blocks) > 1 or any(len(urls) > 1 for urls in blocks) for _, blocks in players)

    def __init__(self):
        super().__init__()
        self.DOMAIN = self.getDomain()

        self.URL_MAIN = 'https://' + self.DOMAIN + '/'
        self.URL_SERIES = self.URL_MAIN + 'stream/serie/'

    # --- contract methods

    def listMenu(self, pParams):
        li = ListItemDTO()
        li.add(self.getName(), 'DI', 30500, Params().dump({'site': self.getId(), 'action': 'listNew'}))
        li.add(self.getName(), 'DI', 30503, Params().dump({'site': self.getId(), 'action': 'listSeries'}))
        li.add(self.getName(), 'DI', 30505, Params().dump({'site': self.getId(), 'action': 'listByGenre'}))
        li.add(self.getName(), 'DI', 30520, Params().dump({'site': self.getId(), 'action': 'listSearch'}))
        return li

    def listNew(self, pParams):
        pParams.url = self.URL_MAIN
        return self.listEntries(pParams)

    def listSeries(self, pParams):
        pParams.url = self.URL_SERIES
        return self.listEntries(pParams)

    def listSearch(self, pParams):
        self.log.debug('listSearch {}', pParams)
        # Die GET-Suche mit ?story= wird von der Seite per Cloudflare blockiert, das Formular per POST nicht.
        form = {'do': 'search', 'subaction': 'search', 'story': pParams.searchTerm, 'titleonly': '3', 'submit': 'submit'}
        pParams.url = self.URL_MAIN
        return self.listEntries(pParams, pForm=form)

    # --- additional methods

    def listByGenre(self, pParams):
        return self.listOptionValues('Genre')

    # --- internal

    def listEntries(self, pParams, pForm=None):
        self.log.debug('listEntries {}', pParams)
        if pForm is None:
            li, soup, url, request, response = self.initSoap('listEntries', pParams)
        else:
            li, soup, url, request, response = self.initSoap('listEntries', pParams, caching=False,
                                                             method='POST', data=pForm)

        # Nur die Beitragskarten (div.short). Seitenleiste, Karussell, Button-Links („Play“, „Kommentare“)
        # und Anker (#) gehören nicht in die Liste.
        # Treffer stehen im Titel der Karte (div.title); Kategorien (li.category) und Seitenleiste nicht
        aLinks = soup.select('div.title a[href*="/stream/"]') or soup.select('div.short a[href*="/stream/"]')
        seenCards = set()
        for oLink in aLinks:
            if '#' in (oLink.get('href') or ''):
                continue
            if oLink.find_parent(class_=re.compile(r'sidebar|owl-carousel|buttons')):
                continue
            parent = oLink.parent
            parent_classes = ' '.join(parent.get('class', [])).lower() if parent else ''
            if parent and ('hidden-xs' in parent_classes or 'owl-carousel-post' in parent_classes):
                continue

            sUrl = self.toAbsUrl(self.soapAttr(oLink, sAttr='href'))
            sName = oLink.get('title') or self.soapText(oLink)
            if not sName:
                continue
            sName = re.sub(r'\s+', ' ', sName).strip()
            sName = re.sub(r'\s+(Film|Serie)$', '', sName)  # Typ-Zusatz der Karte weglassen
            # Jahr steht am Titelende in Klammern („Whalefall (2026)“): in die Meta, nicht in den Titel
            sName, sTitleYear = split_title_year(sName)
            if not sUrl or not sName:
                continue

            # Bild, Qualität und Beschreibung stehen im Inhaltsblock der Karte, nicht im Titel-Link
            oCard = oLink.find_parent('div', class_='short')
            oContent = oCard.select_one('div.content_text') if oCard else None
            sQuality = None
            if oContent:
                # Filme: <div right><b>WEBRip</b></div>, Serien: <b><div right>S01-04E01-08</div></b>
                oQuality = oContent.select_one('div[style*="text-align:right"]')
                if oQuality:
                    sQuality = self.soapText(oQuality)
                    oQuality.decompose()
                    # Serienkarten zeigen dort den Folgenstand („S01-03E01-“), keine Qualität
                    if not sQuality or re.match(r'S\d', sQuality):
                        sQuality = None

            sThumbnail = None
            oThumb = (oContent or oLink).select_one('img.lazyload[data-src], img[data-src], img[src]')
            if oThumb:
                sThumbnail = self.soapAttr(oThumb, sAttr='data-src') or self.soapAttr(oThumb, sAttr='src')
                sThumbnail = self.toAbsUrl(sThumbnail)

            if not sThumbnail:
                sThumbnail = self.getIcon()

            sYear = None
            oYear = oLink.select_one('.year, .Year, span.year, time, .date, .meta')
            if oYear:
                m = re.search(r'(\d{4})', self.soapText(oYear) or '')
                if m:
                    sYear = m.group(1)

            sYear = sYear or sTitleYear or None

            if oContent:
                # Beschreibung bis „Imdb:“, danach folgen Spielzeit, Genre, Darsteller
                sPlot = oContent.get_text(' ', strip=True).split('Imdb:')[0]
            else:
                sPlot = self.soapText(oLink, '.summary, .description, .post-content, p')
            if sPlot:
                sPlot = re.sub(r'\s+', ' ', sPlot).strip() or None

            if (sName, sYear) not in seenCards:
                seenCards.add((sName, sYear))
                li.add(
                    self.getName(), 'LI', sName,
                    Params().dump({'site': self.getId(), 'action': 'listFilmOrSeries', 'url': sUrl}),
                    pYear=sYear, pIcon=sThumbnail, pPlot=sPlot, pQuality=sQuality,
                    pName=sName, pPrevious=pParams
                )

        seen = set()
        for oA in soup.select('a[href]'):
            sUrl = self.toAbsUrl(self.soapAttr(oA, sAttr='href'))
            if not sUrl or sUrl in seen:
                continue
            seen.add(sUrl)
            if not any(marker in sUrl.lower() for marker in ['/page/', '?page=', 'next', 'vorw']):
                continue
            if sUrl != url:
                li.add(self.getName(), 'NP', 30600, Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': sUrl}))
                break

        return li

    def listFilmOrSeries(self, pParams):
        html, _ = self.fetch(pParams.url)
        players = self._players(html)
        if players:
            if not self._is_series(players):
                li = ListItemDTO()
                self._playerHosters(li, players, pParams, lambda blocks: blocks[0][0])
                if li.len() > 0:
                    return li
            # Serie: alle Folgen aller Staffeln flach, die Player-Blöcke der Seite enthalten sie schon
            return self._allEpisodes(pParams, players)
        # Rückfall: bisheriger Ablauf (Hoster zuerst, dann Folgen)
        hosters = self.listHosters(pParams)
        if hosters and hosters.len() > 0:
            return hosters
        return self.listEpisodes(pParams)

    def _playerHosters(self, li, players, pParams, pick):
        """Je Player den Link von pick(blocks) als Hoster. Name aus der Adresse, Sperre nach URL."""
        for _, blocks in players:
            url = pick(blocks)
            if url:
                self.addHoster(li, url, pParams, ResolveHoster.nameFromUrl(url) or 'Hoster', blockBy='url')

    def _allEpisodes(self, pParams, players):
        li = ListItemDTO()
        for season in range(1, max(len(blocks) for _, blocks in players) + 1):
            li.addListItemDto(self._episodeList(pParams, players, season))
        return li

    def _episodeList(self, pParams, players, season):
        li = ListItemDTO()
        count = max((len(blocks[season - 1]) for _, blocks in players if len(blocks) >= season), default=0)
        for e in range(1, count + 1):
            li.add(self.getName(), 'LI', None,
                   Params().dump({'site': self.getId(), 'action': 'listEpisodeHosters', 'url': pParams.url,
                                  'season': str(season), 'episode': str(e)}),
                   pSeason=str(season), pEpisode=str(e), pPrevious=pParams)
        return li

    def listEpisodes(self, pParams):
        self.log.debug('listEpisodes {}', pParams)
        if pParams.get('season'):
            return self._episodeList(pParams, self._players(self.fetch(pParams.url)[0]), int(pParams.get('season')))
        li = ListItemDTO()
        li, soup, url, request, response = self.initSoap('listEpisodes', pParams)

        # direct episode links if the page exposes them
        seen = set()
        for oA in soup.select('a[href]'):
            href = self.toAbsUrl(self.soapAttr(oA, sAttr='href'))
            sName = self.soapText(oA)
            if not (href and sName):
                continue
            if any(token in href.lower() for token in ['/episode/', '/staffel/', 'episode', 'staffel']):
                if sName in seen:
                    continue
                seen.add(sName)
                # Staffel/Folge aus Name oder Adresse: sonst würde der Name („Folge 3“) zum Titel und der
                # Serientitel ginge verloren (Gesehen-Status, AUFGABEN 14cb)
                sSeason, sEpisode = self._episodeNumbers(sName, href)
                # Nur Kennung als Name: Label „S01E03“ aus Staffel/Folge, kein Folgentitel „Folge 3“
                sTitle = None if sEpisode and _GENERIC_EPISODE.match(sName) else sName
                li.add(self.getName(), 'LI', sTitle,
                       Params().dump({'site': self.getId(), 'action': 'listEpisodeHosters', 'url': href, 'episode': sName}),
                       pIcon=self.getIcon(), pName=sTitle,
                       pSeason=sSeason, pEpisode=sEpisode, pPrevious=pParams)

        if li.len() > 0:
            return li

        # fallback: parse javascript player data blocks
        for oScript in soup.select('script'):
            sScript = oScript.get_text(' ', strip=True) or ''
            if 'show(' not in sScript and '[[' not in sScript:
                continue
            blocks = re.findall(r'\[\s*(\[[^\]]+\])\s*\]', sScript)
            # Das Muster trifft nur Player mit genau einem Block ([[Links]]), also eine Staffel: Staffel 1.
            # Mehrere Blöcke sind verschiedene Player mit denselben Folgen, deshalb je Folge nur einer.
            for block in blocks:
                urls = re.findall(r'https?://[^\s\'"\]\[]+', block)
                for idx, sUrl in enumerate(urls):
                    sEpisode = str(idx + 1)
                    if not li.contains('episode', sEpisode):
                        li.add(self.getName(), 'LI', None,
                               Params().dump({'site': self.getId(), 'action': 'listEpisodeHosters', 'url': sUrl, 'episode': sEpisode}),
                               pIcon=self.getIcon(), pSeason='1', pEpisode=sEpisode,
                               pPrevious=pParams)
        return li

    def listEpisodeHosters(self, pParams):
        self.log.debug('listEpisodeHosters {}', pParams)
        if pParams.get('season') and pParams.get('episode'):
            season, episode = int(pParams.get('season')), int(pParams.get('episode'))
            players = self._players(self.fetch(pParams.url)[0])
            li = ListItemDTO()
            self._playerHosters(li, players, pParams,
                                lambda blocks: blocks[season - 1][episode - 1] if len(blocks) >= season and len(blocks[season - 1]) >= episode else None)
            return li
        li = ListItemDTO()
        pUrl = pParams.url
        li, soup, url, request, response = self.initSoap('listEpisodeHosters', pParams, caching=False)
        return self._collectHosters(li, soup, pParams)

    def listHosters(self, pParams):
        self.log.debug('listHosters {}', pParams)
        li = ListItemDTO()
        _, soup, _, _, _ = self.initSoap('listHosters', pParams, caching=False)
        return self._collectHosters(li, soup, pParams)

    def _collectHosters(self, li, soup, pParams=None):
        seen = set()

        def add_hoster(sUrl, sName='Hoster'):
            if not sUrl:
                return
            sUrl = sUrl.strip()
            if not sUrl or sUrl in seen:
                return
            sUrl = self.toAbsUrl(sUrl)
            seen.add(sUrl)
            if sName == 'Hoster':
                # Kein eigener Name auf der Seite: Hostname aus der URL nehmen (z. B. "Fsst")
                sName = ResolveHoster.nameFromUrl(sUrl) or 'Hoster'
            self.addHoster(li, sUrl, pParams, sName, blockBy='url')

        for oA in soup.select('a[href]'):
            href = self.soapAttr(oA, sAttr='href')
            if not href:
                continue
            href = href.strip()
            if 'youtube' in href.lower() or 'kinoger' in href.lower() or href.startswith('#'):
                continue
            sName = self.soapText(oA) or oA.get('title') or oA.get('id') or 'Hoster'
            add_hoster(href, sName)

        if li.len() == 0:
            for oScript in soup.select('script'):
                sScript = oScript.get_text(' ', strip=True) or ''
                if 'http' not in sScript:
                    continue
                for sUrl in re.findall(r'https?://[^\s\'"<>]+', sScript):
                    host = sUrl.split('/')[2].lower() if '://' in sUrl else sUrl.lower()
                    if 'youtube' in host or 'kinoger' in host:
                        continue
                    add_hoster(sUrl, 'Hoster')

        return li

    def listOptionValues(self, sOptionGroup):
        li = ListItemDTO()
        pParams = Params()
        pParams.url = self.URL_MAIN
        _, soup, _, _, _ = self.initSoap('listOptionValues', pParams)

        target = (sOptionGroup or '').lower()
        if not target:
            return li

        seen = set()

        # Current KinoGer pages expose categories as direct /main/<category>/ links.
        for oA in soup.select('a[href]'):
            sName = self.soapText(oA)
            sUrl = self.soapAttr(oA, sAttr='href')
            if not sName or not sUrl:
                continue

            sUrl = self.toAbsUrl(sUrl)
            if not sUrl:
                continue

            if '/main/' not in sUrl.lower():
                continue

            sName = re.sub(r'\s+', ' ', sName).strip()
            if not sName or sUrl in seen:
                continue

            seen.add(sUrl)
            li.add(
                self.getName(), 'LI', sName,
                Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': sUrl}),
                pName=sName, pPrevious=pParams
            )

        return li
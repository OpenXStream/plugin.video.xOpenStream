# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
"""
import re


from ..utils.baseSite import BaseSite, next_payload
from ..utils.listItemdto import ListItemDTO
from ..utils.params import Params
from ..utils.devideosrc import Devideosrc, add_sources


from ..utils.parser import Parser


class FilmPro(BaseSite):
    DOMAINS = ['filmpalast.mobi', 'filmpalast.one']
    DOMAIN = DOMAINS[0]

    @staticmethod
    def _clean_card_title(text):
        """Titel aus Karten-Text: ohne Serien-Tag "Serie", Bewertung ("★8,5") und angehängtes Jahr."""
        if not text:
            return ''
        t = re.sub(r'^Serie', '', text.strip()).strip()
        t = re.sub(r'^[^\w]*\d+,\d+', '', t).strip()
        t = re.sub(r'(?<=\D)(19|20)\d{2}$', '', t).strip()
        return t

    def __init__(self):
        super().__init__()
        self.DOMAIN = self.getDomain()

        self.URL_MAIN = 'https://' + self.DOMAIN + '/'
        self.URL_NEW = self.URL_MAIN
        self.URL_KINO = self.URL_MAIN + 'kinofilme/'
        self.URL_MOVIES = self.URL_MAIN + 'filme/'
        self.URL_SERIES = self.URL_MAIN + 'serien/'
        self.URL_SEARCH = self.URL_MAIN + '?story=%s&do=search&subaction=search'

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
        # Die Seite sucht nach einzelnen Wörtern (bis 60 Treffer, wenige passend): nur passende behalten
        return self.keepMatching(self.listEntries(pParams), pParams.searchTerm)

    # --- additional methods

    def listByYear(self, pParams):
        sYear = pParams.searchYear or '2025'
        searchUrl = self.URL_MAIN + 'xfsearch/' + sYear
        pParams.url = searchUrl
        return self.listEntries(pParams)

    def listByGenre(self, pParams):
        return self.listOptionValues('GENRE')

    def listByCountry(self, pParams):
        return self.listOptionValues('LAND')

    # --- internal

    def listEntries(self, pParams):
        self.log.debug('listEntries {}', pParams)
        li, soup, url, request, response = self.initSoap('listEntries', pParams)

        # Neue Seite: Karten als <a class="cv"> im div.grid; alte Seite: <article>
        cards = soup.select('article') or soup.select('div.grid > a.cv[href]')
        for oArticle in cards:
            oLink = oArticle if oArticle.name == 'a' else oArticle.select_one('a[href]')
            if not oLink:
                continue

            sUrl = self.toAbsUrl(self.soapAttr(oLink, sAttr='href'))
            if not sUrl:
                continue

            # Karten haben ein sauberes title-Attribut; der Text enthält Serien-Tag, Bewertung und Jahr
            raw = (oLink.get('title') if oArticle.name == 'a' else None) or self.soapText(oLink, 'h3') or self.soapText(oLink) or self.soapText(oArticle, '.Title') or self.soapText(oArticle, 'h3') or oLink.get('title')
            sName = self._clean_card_title(raw)
            if not sName:
                continue
            sName = re.sub(r'\s*[-–]\s*Der Film\s*$', '', sName, flags=re.I).strip()
            if not sName:
                continue

            sThumbnail = None
            oThumb = oArticle.select_one('img.lazyload[data-src]') or oArticle.select_one('img[data-src]') or oArticle.select_one('img[src]')
            if oThumb:
                sThumbnail = self.soapAttr(oThumb, sAttr='data-src') or self.soapAttr(oThumb, sAttr='src')
                sThumbnail = self.toAbsUrl(sThumbnail)

            sYear = None
            # Neue Karten: Jahr in der Metazeile .cv-m („2025“ oder „Serie“), alte Seite: .Year
            for sSel in ['.cv-m', '.Year', 'span.Year', '.year', 'span.year']:
                sValue = self.soapText(oArticle, sSel)
                if sValue:
                    match = re.search(r'\b((?:19|20)\d{2})\b', sValue)
                    if match:
                        sYear = match.group(1)
                        break

            sPlot = None
            for sSel in ['.Description p', '.Description', 'p']:
                oDesc = oArticle.select_one(sSel)
                if oDesc:
                    sPlot = self.soapText(oDesc)
                    if sPlot:
                        break
            if sPlot:
                sPlot = re.sub(r'\s+', ' ', sPlot).strip()
            if not sPlot:
                sPlot = sName

            if not li.contains('label', sName):
                li.add(
                    self.getName(), 'LI', sName,
                    Params().dump({'site': self.getId(), 'action': 'listFilmOrSeries', 'url': sUrl}),
                    pYear=sYear, pIcon=sThumbnail, pPlot=sPlot,
                    pName=sName, pPrevious=pParams
                )

        nextUrls = []
        for oNext in soup.select('a[href*="/page/"]'):
            sNextUrl = self.toAbsUrl(self.soapAttr(oNext, sAttr='href'))
            if sNextUrl and sNextUrl != url:
                nextUrls.append(sNextUrl)

        # Die Seite liefert keine Links mehr auf Folgeseiten: die nächste Seite aus der URL bauen
        # (/page/N/ -> /page/N+1/). Nur wenn die aktuelle Seite Einträge hat und keine Suche ist.
        if not nextUrls and cards and '?' not in (url or ''):
            base = (url or '').rstrip('/')
            match = re.search(r'/page/(\d+)$', base)
            if match:
                current = int(match.group(1))
                base = base[:match.start()]
            else:
                current = 1
            nextUrls.append('%s/page/%d/' % (base, current + 1))

        for sNextUrl in nextUrls[:1]:
            li.add(self.getName(), 'NP', 30600, Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': sNextUrl}))

        return li

    def listFilmOrSeries(self, pParams):
        check = self.listEpisodes(pParams)
        if check and check.len() > 0:
            return check
        return self.listHosters(pParams)

    def listEpisodes(self, pParams):
        """
        Serie: Staffeln aus dem Next.js-Payload (stagioni). Folgen je Staffel über die Seiten-API
        /api/folgen?m=<mediaId>&s=<staffel> (wie die Seite selbst beim Staffelwechsel).
        Jede Folge verweist auf devideosrc (IMDb-ID + Staffel + Folge); dort holen wir die Hoster.
        """
        li = ListItemDTO()
        html, _ = self.fetch(pParams.url)
        data = next_payload(html)
        imdb = re.search(r'"imdb":"(tt\d+)"', data)
        media = re.search(r'"mediaId":(\d+)', data)
        if not imdb or not media:
            return li
        seasons = sorted({int(s) for s in re.findall(r'"season_number":(\d+),"name":"Staffel', data)}) or [1]

        seen = set()
        for season in seasons:
            api = '%s/api/folgen?m=%s&s=%d' % (self.URL_MAIN.rstrip('/'), media.group(1), season)
            data, _ = self.fetchJson(api)
            episodes = data.get('episodi', []) if isinstance(data, dict) else []
            for ep in episodes:
                s_no = int(ep.get('season_number') or season)
                e_no = int(ep.get('episode_number') or 0)
                name = (ep.get('name') or '').strip()
                # Noch nicht erschienene Folgen (Sendetermin in der Zukunft, „bald“): stream_available 0
                if not e_no or (s_no, e_no) in seen or not ep.get('stream_available', 1):
                    continue
                seen.add((s_no, e_no))
                li.add(self.getName(), 'LI', name,
                       Params().dump({'site': self.getId(), 'action': 'listEpisodeHosters', 'imdb': imdb.group(1),
                                      'season': str(s_no), 'episode': str(e_no)}),
                       pEpisode=str(e_no), pSeason=str(s_no), pName=name,
                       pIcon=ep.get('foto') or None, pPlot=ep.get('overview') or None, pPrevious=pParams)
        return li

    def listEpisodeHosters(self, pParams):
        li = ListItemDTO()
        if pParams.get('imdb'):
            Devideosrc(pParams.get('imdb'), 'tv').add_sources(li, pParams, self.getName(),
                                                              season=pParams.get('season'), episode=pParams.get('episode'))
        else:
            add_sources(li, pParams.url, pParams, self.getName())  # alte Favoriten: Folgen-Adresse der Plattform
        return li

    def listHosters(self, pParams):
        pUrl = pParams.url
        li = ListItemDTO()
        li, soup, url, request, response = self.initSoap('listHosters', pParams, caching=False)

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

        asked = set()

        def add_devideosrc(embedUrl):
            # devideosrc liefert die echten Hoster (Name + URL) über seine API; iframe und Skript nennen
            # oft dieselbe ID (das iframe mit Backslash am Ende), die Plattform nur einmal fragen
            oSrc = Devideosrc.from_url(embedUrl)
            if oSrc and (oSrc.kind, oSrc.imdb) not in asked:
                asked.add((oSrc.kind, oSrc.imdb))
                oSrc.add_sources(li, pParams, self.getName(), seen)

        for oFrame in soup.select('iframe[src]'):
            sUrl = self.soapAttr(oFrame, sAttr='src')
            if not sUrl or 'youtube' in sUrl.lower():
                continue
            if 'devideosrc' in sUrl.lower():
                add_devideosrc(sUrl)
            else:
                add_hoster(sUrl, 'Hoster')

        for oScript in soup.select('script'):
            sScript = oScript.get_text(' ', strip=True) or ''
            if 'devideosrc' not in sScript.lower():
                continue
            match = re.search(r"var\s+imdb\s*=\s*['\"](tt[\w-]+)['\"]", sScript, re.I)
            if match:
                imdb = match.group(1)
                add_devideosrc(f'https://devideosrc.co/movie/{imdb}')
            else:
                match = re.search(r"['\"](https?://devideosrc\.co(?:/[^'\"]+)?)['\"]", sScript, re.I)
                if match:
                    add_devideosrc(match.group(1))

        if li.len() == 0:
            for oLink in soup.select('a[href*="/e/"] , a[href*="embed"], a[href*="stream"], a[href*="video"]'):
                sUrl = self.soapAttr(oLink, sAttr='href')
                if not sUrl:
                    continue
                sName = (self.soapText(oLink) or 'Hoster').strip() or 'Hoster'
                add_hoster(sUrl, sName)

        return li

    def listOptionValues(self, sOptionGroup):
        li = ListItemDTO()
        pParams = Params(); pParams.url = self.URL_MAIN
        li, soup, url, request, response = self.initSoap('listOptionValues', pParams)

        target = (sOptionGroup or '').upper()
        if not target:
            return li

        # Seit der Umstellung der Seite: Genres unter /genre/, Länder unter /land/
        prefix = {'GENRE': '/genre/', 'LAND': '/land/'}.get(target)
        if not prefix:
            return li

        seen = set()
        for oA in soup.select('a[href^="%s"]' % prefix):
            sName = self.soapText(oA)
            sUrl = self.toAbsUrl(self.soapAttr(oA, sAttr='href'))
            if not sName or not sUrl or sUrl in seen:
                continue
            seen.add(sUrl)
            li.add(self.getName(), 'LI', sName,
                   Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': sUrl}),
                   pPrevious=pParams)

        return li

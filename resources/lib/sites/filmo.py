# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
filmo.to: reine Filmseite (Laravel, serverseitig gerenderter Katalog).

Der Hosterlink steht nicht im HTML. Je Sprachzeile gibt es Chips mit einem verschluesselten Payload
(data-p). Der echte Link entsteht in drei Schritten:
  1. Detailseite -> CSRF-Token (<meta name="csrf-token">) plus Session-Cookie
  2. POST /n mit p=<data-p>, Header X-CSRF-TOKEN -> {"x": "<Einmal-Token>"}
  3. GET /n/<Token> -> Weiterleitung auf den Hoster (oder Zwischenseite mit dem externen Link)
Der Ablauf laeuft beim Auflisten der Hoster, begrenzt durch maxHosters (siehe ListItemDTO.hosterLimit).
Die Sprache kommt aus der Flagge (fi-de, fi-gb), nicht aus dem Text. Die Qualität steht als
Metadaten-Tag am Chip (z. B. „720p“) und wird im Schema aus release.py übernommen: Zahl plus „p“.
"""

import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from bs4 import BeautifulSoup

from ..utils.baseSite import BaseSite
from ..utils.listItemdto import ListItemDTO
from ..utils.params import Params
from ..utils.parser import Parser
from ..utils.requestHandler import ResolveHoster

LANG_FLAGS = {'de': '(DE)', 'gb': '(EN)', 'us': '(EN)', 'jp': '(JPN)'}
LETTERS = ['0-9'] + [chr(c) for c in range(ord('a'), ord('z') + 1)]


class Filmo(BaseSite):
    DOMAINS = ['filmo.to']
    DOMAIN = DOMAINS[0]

    def __init__(self):
        super().__init__()
        self.DOMAIN = self.getDomain()
        self.URL_MAIN = 'https://' + self.DOMAIN + '/'
        self.URL_NEW = self.URL_MAIN
        self.URL_MOVIES = self.URL_MAIN + 'movies'
        self.URL_GENRES = self.URL_MAIN + 'genres'
        self.URL_COLLECTIONS = self.URL_MAIN + 'collections'
        self.URL_LETTERS = self.URL_MAIN + 'letters'
        self.URL_SEARCH = self.URL_MAIN + 'search?q=%s'
        self.URL_MINT = self.URL_MAIN + 'n'

    # --- contract methods

    def listMenu(self, pParams):
        li = ListItemDTO()
        li.add(self.getName(), 'DI', 30500, Params().dump({'site': self.getId(), 'action': 'listNew'}))          #new
        li.add(self.getName(), 'DI', 30502, Params().dump({'site': self.getId(), 'action': 'listMovie'}))        #movies
        li.add(self.getName(), 'DI', 30505, Params().dump({'site': self.getId(), 'action': 'listByGenre'}))      #genre
        li.add(self.getName(), 'DI', 30543, Params().dump({'site': self.getId(), 'action': 'listByCollection'})) #collections
        li.add(self.getName(), 'DI', 'AZ', Params().dump({'site': self.getId(), 'action': 'listByAZ'}))         #AZ
        li.add(self.getName(), 'DI', 30520, Params().dump({'site': self.getId(), 'action': 'listSearch'}))       #search
        return li

    def listNew(self, pParams):
        pParams.url = self.URL_NEW
        return self.listEntries(pParams)

    def listMovie(self, pParams):
        pParams.url = self.URL_MOVIES
        return self.listEntries(pParams)

    def listSearch(self, pParams):
        pParams.url = self.URL_SEARCH % Parser.quotePlus(pParams.searchTerm)
        return self.listEntries(pParams)

    # --- additional methods

    def listByGenre(self, pParams):
        li = ListItemDTO()
        self.log.debug('listByGenre {}', pParams)
        for sSlug, sName in self.parseGenres(self.fetch(self.URL_GENRES)[0]):
            li.add(self.getName(), 'DI', sName,
                Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': '%s/%s' % (self.URL_GENRES, sSlug)}),
                pPrevious=pParams)
        return li

    def listByCollection(self, pParams):
        li = ListItemDTO()
        pParams.url = pParams.url or self.URL_COLLECTIONS
        if '/collections' not in pParams.url:
            pParams.url = self.URL_COLLECTIONS
        self.log.debug('listByCollection {}', pParams)
        sHtml, _ = self.fetch(pParams.url)
        for sSlug, sName in self.parseCollections(sHtml):
            li.add(self.getName(), 'DI', sName,
                Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': '%s/%s' % (self.URL_COLLECTIONS, sSlug)}),
                pPrevious=pParams)
        sNext = self.parseNextPage(sHtml, pParams.url)
        if sNext:
            li.add(self.getName(), 'NP', 30600,
                Params().dump({'site': self.getId(), 'action': 'listByCollection', 'url': sNext}))
        return li

    def listByAZ(self, pParams):
        li = ListItemDTO()
        self.log.debug('listByAZ {}', pParams)
        for sLetter in LETTERS:
            li.add(self.getName(), 'DI', sLetter.upper(),
                Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': '%s/%s' % (self.URL_LETTERS, sLetter)}),
                pPrevious=pParams)
        return li

    def listEntries(self, pParams):
        li = ListItemDTO()
        self.log.debug('listEntries {}', pParams)
        sUrl = pParams.url
        sHtml, _ = self.fetch(sUrl)
        for sSlug, sThumb, sRawName in self.parseCards(sHtml):
            # Qualität und Sprache stehen im Titel („Clayface *CAM*“, „… [GerSub]“): in die Meta, nicht in den Titel
            sName, sSource, sLang = Filmo.splitTitle(sRawName)
            # Kein Detailabruf je Karte: das Kartenbild wird übernommen, auch wenn es nur ein Breitbild ist
            li.add(self.getName(), 'LI', sName,
                Params().dump({'site': self.getId(), 'action': 'listHosters', 'url': '%s/%s' % (self.URL_MOVIES, sSlug)}),
                pIcon=sThumb or None, pSource=sSource or None, pLang=sLang or None, pPrevious=pParams)
        sNext = self.parseNextPage(sHtml, sUrl)
        if sNext:
            li.add(self.getName(), 'NP', 30600,
                Params().dump({'site': self.getId(), 'action': 'listEntries', 'url': sNext}))
        return li

    def listHosters(self, pParams):
        """Hoster der Detailseite: je Chip Token holen und Link auflösen, bis maxHosters erreicht ist."""
        li = ListItemDTO()
        self.log.debug('listHosters {}', pParams)
        sDetail = pParams.url
        sHtml, _ = self.fetch(sDetail, caching=False)
        sCsrf = self.csrfToken(sHtml)
        if not sCsrf:
            self.log.error('kein CSRF-Token auf {}', sDetail)
            return li
        for hoster in self.parseHosterRows(sHtml):
            if li.hosterLimitReached():
                break
            if ResolveHoster.isBlockedHoster(hoster['name'])[0]:
                continue
            sStreamUrl = self.mintStreamUrl(hoster['payload'], sCsrf, sDetail)
            if not sStreamUrl:
                continue
            self.addHoster(li, sStreamUrl, pParams, hoster['name'],
                           pQuality=hoster['quality'] or None, pLang=hoster['lang'] or None)
        return li

    # --- parser (reine Funktionen auf HTML, ohne Netzzugriff; von den Offline-Tests genutzt)

    @staticmethod
    def cleanThumb(sUrl):
        """Query aus der Bild-URL entfernen: das Fragezeichen zerreisst sonst die plugin://-Adresse."""
        return sUrl.split('?')[0] if sUrl else sUrl

    @staticmethod
    def _slug(href, part):
        """Slug aus einer Adresse wie https://filmo.to/movies/<slug>, sonst ''."""
        path = urlparse(href or '').path.rstrip('/')
        prefix = '/%s/' % part
        i = path.find(prefix)
        sSlug = path[i + len(prefix):] if i >= 0 else ''
        return sSlug if sSlug and '/' not in sSlug and sSlug == sSlug.lower() else ''

    @staticmethod
    def _nameFromSlug(sSlug):
        return sSlug.replace('-', ' ').title()

    @staticmethod
    def _resolution(sTag):
        """'720p' oder '720' -> '720p' (Schema wie release.py), sonst ''."""
        sNum = sTag[:-1] if sTag[-1:].lower() == 'p' else sTag
        return sNum + 'p' if sNum.isdigit() and 3 <= len(sNum) <= 4 else ''

    @staticmethod
    def _pageOf(sUrl):
        for sKey, sValue in parse_qsl(urlparse(sUrl or '').query):
            if sKey == 'page' and sValue.isdigit():
                return int(sValue)
        return None

    @staticmethod
    def splitTitle(sName):
        """Titel ohne Vermerke: ('Clayface *CAM*') -> ('Clayface', 'CAM', ''); ('… [GerSub]') -> (…, '', 'GerSub')."""
        sName = sName or ''
        sSource, sLang = '', ''
        m = re.search(r'\s*\*([^*]+)\*\s*$', sName)
        if m:
            sSource = m.group(1).strip()
            sName = sName[:m.start()]
        m = re.search(r'\s*\[GerSub\]\s*$', sName, re.I)
        if m:
            sLang = 'GerSub'
            sName = sName[:m.start()]
        return sName.strip(), sSource, sLang

    @staticmethod
    def parseCards(sHtml):
        """Filmkarten einer Seite als [(slug, thumb, name)]. Doppelte Slugs (Hero-Slider) werden entfernt."""
        aCards, iPos = [], {}
        for oLink in BeautifulSoup(sHtml or '', 'html.parser').select('a[href*="/movies/"]'):
            sSlug = Filmo._slug(oLink.get('href'), 'movies')
            if not sSlug:
                continue
            sName = ''
            for sSelector in ('.spotlight-card__title', '.grid-card__title'):
                oTitle = oLink.select_one(sSelector)
                if oTitle and oTitle.get_text(strip=True):
                    sName = oTitle.get_text(strip=True)
                    break
            oImg = oLink.find('img')
            if not sName and oImg and oImg.get('alt'):
                sName = oImg['alt'].strip()
            sThumb = Filmo.cleanThumb(oImg.get('src')) if oImg and oImg.get('src') else ''
            if not sThumb:
                # Hero-Slider: das Bild liegt im Slide, nicht im Link. Die kleine Variante (720) reicht als Vorschau.
                oSlide = oLink.find_parent(class_='swiper-slide')
                oSlideImg = oSlide.find('img') if oSlide else None
                if oSlideImg and oSlideImg.get('src'):
                    sThumb = re.sub(r'/hero-sx\d+/', '/hero-sx720/', Filmo.cleanThumb(oSlideImg['src']))
            if sSlug in iPos:
                # Hero-Slider ohne Bild: das Bild der späteren Karte mit demselben Slug übernehmen
                i = iPos[sSlug]
                if not aCards[i][1] and sThumb:
                    aCards[i] = (sSlug, sThumb, aCards[i][2])
                continue
            iPos[sSlug] = len(aCards)
            aCards.append((sSlug, sThumb, sName or Filmo._nameFromSlug(sSlug)))
        return aCards

    @staticmethod
    def parseGenres(sHtml):
        """Genres als [(slug, name)] ohne Doppelte."""
        seen, out = set(), []
        for oLink in BeautifulSoup(sHtml or '', 'html.parser').select('a[href*="/genres/"]'):
            sSlug = Filmo._slug(oLink.get('href'), 'genres')
            oSpan = oLink.find('span')
            if not sSlug or sSlug in seen or oSpan is None:
                continue
            sName = oSpan.get_text(strip=True)
            if not 2 <= len(sName) <= 40:
                continue
            seen.add(sSlug)
            out.append((sSlug, sName))
        return out

    @staticmethod
    def parseCollections(sHtml):
        """Sammlungen als [(slug, name)]. Der Name steht in der Karte, nicht am Link."""
        seen, out = set(), []
        for oCard in BeautifulSoup(sHtml or '', 'html.parser').select('a.collection-index-card[href]'):
            sSlug = Filmo._slug(oCard.get('href'), 'collections')
            if not sSlug or sSlug in seen:
                continue
            seen.add(sSlug)
            oTitle = oCard.select_one('.collection-index-card__title')
            sName = oTitle.get_text(strip=True) if oTitle else ''
            out.append((sSlug, sName or Filmo._nameFromSlug(sSlug)))
        return out

    @staticmethod
    def parseNextPage(sHtml, sUrl):
        """URL der naechsten Seite oder None. Die hoechste Seitenzahl der Leiste ist das Listenende."""
        aPages = [p for p in (Filmo._pageOf(o.get('href'))
                              for o in BeautifulSoup(sHtml or '', 'html.parser').select('a[href]')) if p]
        if not aPages:
            return None
        iCurrent = Filmo._pageOf(sUrl) or 1
        if iCurrent >= max(aPages):
            return None
        oUrl = urlparse(sUrl)
        aQuery = [(k, v) for k, v in parse_qsl(oUrl.query) if k != 'page'] + [('page', str(iCurrent + 1))]
        return urlunparse(oUrl._replace(query=urlencode(aQuery)))

    @staticmethod
    def csrfToken(sHtml):
        oMeta = BeautifulSoup(sHtml or '', 'html.parser').find('meta', attrs={'name': 'csrf-token'})
        return oMeta.get('content') if oMeta and oMeta.get('content') else None

    @staticmethod
    def parseHosterRows(sHtml):
        """Chips aller Sprachzeilen als [{'payload', 'name', 'lang', 'quality', 'sources'}]."""
        out = []
        for oRow in BeautifulSoup(sHtml or '', 'html.parser').select('div.provider-row'):
            sFlag = ''
            for oEl in oRow.select('[class]'):
                for sClass in oEl.get('class', []):
                    if sClass.startswith('fi-') and not sFlag:
                        sFlag = sClass[3:].lower()
            oLangEl = oRow.select_one('[class*="provider-row__lang"]')
            sLangText = oLangEl.get_text(strip=True) if oLangEl else ''
            sLang = LANG_FLAGS.get(sFlag, '')
            if not sLang and sLangText:
                sLang = '(%s)' % sLangText
            for oChip in oRow.select('[data-p]'):
                oName = oChip.select_one('[class*="provider-chip__name"]')
                sName = oName.get_text(strip=True) if oName else ''
                if not sName:
                    continue
                sQuality, aSource = '', []
                for oTag in oChip.select('[class*="metadata-tag"]'):
                    sTag = oTag.get_text(strip=True)
                    if not sTag:
                        continue
                    if not sQuality and Filmo._resolution(sTag):
                        sQuality = Filmo._resolution(sTag)
                    else:
                        aSource.append(sTag)
                out.append({'payload': oChip['data-p'], 'name': sName, 'lang': sLang,
                            'quality': sQuality, 'sources': ' '.join(aSource)})
        return out

    @staticmethod
    def externalLink(sHtml, sDomain):
        """Erster Link auf eine andere Domain als sDomain (Zwischenseite mit dem Hoster)."""
        for oLink in BeautifulSoup(sHtml or '', 'html.parser').select('a[href]'):
            sHref = oLink.get('href', '')
            oUrl = urlparse(sHref)
            sHost = oUrl.netloc[4:] if oUrl.netloc.startswith('www.') else oUrl.netloc
            if oUrl.scheme in ('http', 'https') and sHost and sHost != sDomain:
                return sHref
        return None

    # --- internal

    def mintStreamUrl(self, sPayload, sCsrf, sReferer):
        """Payload gegen die echte Hoster-Adresse tauschen (Schritte 2 und 3)."""
        # ignoreErrors: ein toter Hoster-Link (404) ist kein Fehler für den Nutzer, die übrigen Hoster zählen
        data, oMint = self.fetchJson(self.URL_MINT, caching=False, method='POST', data={'p': sPayload}, ignoreErrors=True,
                                     headers={'X-CSRF-TOKEN': sCsrf, 'X-Requested-With': 'XMLHttpRequest',
                                              'Referer': sReferer, 'Accept': 'application/json, text/plain, */*'})
        if not isinstance(data, dict):
            self.log.error('unerwartete Antwort von {}: {}', self.URL_MINT, str(oMint.lastContent)[:120])
            return None
        sMintToken = data.get('x', '')
        if not sMintToken:
            return None
        sFinalHtml, oFinal = self.fetch('%s/%s' % (self.URL_MINT, sMintToken), caching=False, ignoreErrors=True,
                                        headers={'Referer': sReferer})
        sStreamUrl = oFinal.getRealUrl()
        if self.DOMAIN in sStreamUrl:
            # Zwischenseite (z. B. Byse): der externe Link steht im HTML
            return self.externalLink(sFinalHtml, self.DOMAIN)
        return sStreamUrl

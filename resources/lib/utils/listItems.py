# -*- coding: utf-8 -*-
"""
Kodi Interface

SPDX-License-Identifier: MIT
"""
import os
import sys
import time
import xbmcplugin
import xbmcgui
import xbmc
import datetime
from .addon import getAddon
from .logger import Logger
from .settings import Settings
from .kodi import Kodi
from .listItemdto import meta_from_payload


class ListItems(object):

    def __init__(self, pContentType = 'videos', pCacheToDisc = False ):
        self.log = Logger(self.__class__.__name__)
        self.settings = Settings(site=self.__class__.__name__)
        self.contentType = pContentType
        self.cacheToDisc = pCacheToDisc
        self.listItems = []
        self.t = getAddon().getLocalizedString
        # Einmal je Liste statt je Eintrag (Kodi() und Addon-Pfad wurden vorher pro Eintrag abgefragt)
        self._kodiVersion = Kodi().getKodiVersion()
        self._addonPath = Kodi().getAddonPath()
        # Gesehen-Status (AUFGABEN 14cb): Ablage einmal je Liste, erst beim ersten Eintrag mit Meta
        self._watched = None

    def load(self, listItemDTO):
        for entry in listItemDTO.listItems:
            pTitle = self.t(entry.label) if isinstance(entry.label, int) else entry.label
            pUrl =  entry.url
            pIcon = entry.icon
            pPlayable = entry.playable
            pFolder = entry.folder
            pPlot = entry.plot
            # Jahr, Staffel, Folge aus der Meta: dort stehen auch die geerbten Werte (Hoster einer Folge)
            meta = meta_from_payload(entry.meta)
            self.add(pTitle, pUrl, pIcon = pIcon, pPlot = pPlot, pPlayable = pPlayable, pFolder = pFolder,
                     pHideFavourite = bool(entry.hideFavourite), pContextMenu = entry.contextMenu,
                     pType = entry.type, pMeta = entry.meta, pRecent = bool(entry.recent),
                     pYear = meta.get('year'), pSeason = meta.get('season'), pEpisode = meta.get('episode'))

    def add(self, pTitle, pUrl, pSortTitle = None, pPlot = None, pDuration = None, pAired = None, pYear = None, pIcon = None, pContextMenu = None, pPlayable = 'False', pFolder = True, pHideFavourite = False, pType = None, pMeta = None, pRecent = False, pSeason = None, pEpisode = None):
        # Kodi verlangt Text für die Beschreibung; Zahlen werden sonst als TypeError gemeldet
        pPlot = str(pPlot) if pPlot not in (None, '') else ''
        rec, pContextMenu = self._watchState(pType, pMeta, pRecent, pContextMenu)
        # Nur gültige Zahlen setzen (Sites liefern Text, z. B. '2024', '3')
        numbers = {k: int(v) for k, v in (('year', pYear), ('season', pSeason), ('episode', pEpisode))
                   if str(v or '').strip().isdigit()}
        # Stand nicht im Label (Nutzer). Ordner (Film, Folge): siehe _folderWatchState.
        listItem = xbmcgui.ListItem(label=pTitle, path=pUrl, offscreen=True)
        listItem.setProperty('IsPlayable', pPlayable)
        if pHideFavourite:
            # Kodi blendet „Zu Favoriten hinzufügen“ bei dieser Property aus (ContextMenus.cpp, HIDE_ADD_REMOVE_FAVOURITE)
            listItem.setProperty('hide_add_remove_favourite', 'true')
        if self._kodiVersion < 20:
            info_labels = {
                'title': pTitle,
                'sorttitle': pSortTitle if pSortTitle else pTitle.lower(),
                'tvshowtitle': pTitle,
                'plot': pPlot if pPlot else '',
                # neutral „video“: der Skin zeigt sonst Ordner-Symbole, wo wir keinen Typ setzen (AUFGABEN 14ak)
                'mediatype': 'video'
            }
            info_labels.update(numbers)
            if rec and rec.get('playcount'):
                info_labels['playcount'] = int(rec['playcount'])
            listItem.setInfo(type='video', infoLabels=info_labels)
            if rec and rec.get('resume'):
                listItem.setProperty('ResumeTime', str(rec['resume']))
                listItem.setProperty('TotalTime', str(rec.get('total') or 0))
        else:
            tag = listItem.getVideoInfoTag()
            tag.setTitle(pTitle)
            tag.setOriginalTitle(pTitle)
            tag.setSortTitle(pSortTitle if pSortTitle else pTitle.lower())
            tag.setTvShowTitle(pTitle)
            tag.setPlot(pPlot if pPlot else '')
            tag.setMediaType('video')  # siehe oben: Einträge ohne dbtype bekommen sonst das Ordner-Symbol
            if 'year' in numbers:
                tag.setYear(numbers['year'])
            if 'season' in numbers:
                tag.setSeason(numbers['season'])
            if 'episode' in numbers:
                tag.setEpisode(numbers['episode'])
            if rec and rec.get('playcount'):
                tag.setPlaycount(int(rec['playcount']))
            if rec and rec.get('resume'):
                tag.setResumePoint(float(rec['resume']), float(rec.get('total') or 0))
        if rec and pFolder:
            self._folderWatchState(listItem, pTitle, rec)
        """
        if pPlayable == 'True':
            if int(xbmc.getInfoLabel("System.BuildVersion").split(".")[0]) < 20:
                info_labels = {
                    'title': pTitle,
                    'sorttitle': pSortTitle if pSortTitle else pTitle.lower(),
                    'tvshowtitle': pTitle,
                    'plot': pPlot if pPlot else ''
                }
                if pDuration:
                    info_labels['duration'] = '{:02d}:{:02d}:00'.format(*divmod(pDuration, 60))
                if pAired:
                    if type(pAired) in (type(''), type(u'')):
                        ndate = pAired
                    else:
                        ndate = (self.tzBase + datetime.timedelta(seconds=(pAired))).isoformat()
                    airedstring = ndate.replace('T', ' ')
                    info_labels['date'] = airedstring[:10]
                    info_labels['aired'] = airedstring[:10]
                    info_labels['dateadded'] = airedstring
                    info_labels['plot'] = self.addon.localizeString(30101).format(airedstring) + info_labels['plot']
                listItem.setInfo(type='video', infoLabels=info_labels)
            else:
                tag = listItem.getVideoInfoTag()
                tag.setTitle(pTitle)
                tag.setOriginalTitle(pTitle)
                tag.setSortTitle(pSortTitle if pSortTitle else pTitle.lower())
                tag.setTvShowTitle(pTitle)
                tag.setPlot(pPlot if pPlot else '')
                if pDuration:
                    tag.setDuration(pDuration)
                if pAired:
                    if type(pAired) in (type(''), type(u'')):
                        ndate = pAired
                    else:
                        ndate = (self.tzBase + datetime.timedelta(seconds=(pAired))).isoformat()
                    airedstring = ndate.replace('T', ' ')
                    tag.setDateAdded(airedstring) # (YYYY-MM-DD HH:MM:SS)
                    tag.setFirstAired(airedstring[:10])
                    tag.setLastPlayed(airedstring) #(YYYY-MM-DD HH:MM:SS)
                    tag.setPremiered(airedstring[:10])
                    tag.setYear(int(airedstring[:4]))
                    listItem.setDateTime(ndate) #YYYY-MM-DDThh:mm[TZD]
                    tag.setPlot(self.addon.localizeString(30101).format(airedstring) + (pPlot if pPlot else ''))
        listItem.setProperty('IsPlayable', pPlayable)
        """
        if pIcon:
            if pIcon and not pIcon.startswith(("http://", "https://", "special://")):
                folder = 'menu' if pIcon.startswith('menu_') else 'sites'  # Menü-Icons liegen unter art/menu
                pIcon = os.path.join(self._addonPath, "resources", "art", folder, pIcon)
            
            listItem.setArt({
                'thumb': pIcon,
                'icon': pIcon, 
                'banner': pIcon, 
                'fanart': pIcon,
                'clearart': pIcon,
                'clearlogo': pIcon 
            })
        #[('title1','action1'),('title2','action2'),...]
        if pContextMenu:
            listItem.addContextMenuItems(pContextMenu)
        self.listItems.append((pUrl, listItem, pFolder))

    def _watchState(self, pType, pMeta, pRecent, pContextMenu):
        """Datensatz aus der Gesehen-Ablage und Kontextmenü (gesehen/ungesehen, in „Zuletzt gesehen“ auch
        entfernen/leeren). Nur Film/Serie/Folge (LI) und Hoster (HI) mit Schlüssel."""
        if not pMeta or pType not in ('LI', 'HI'):
            return None, pContextMenu
        from . import watched
        if self._watched is None:
            self._watched = watched.Watched() if watched.enabled() else False
        if not self._watched:
            return None, pContextMenu
        from .listItemdto import meta_from_payload
        meta = meta_from_payload(pMeta)
        if not watched.key_from_meta(meta):
            return None, pContextMenu
        rec = self._watched.get(meta)
        items = watched.context_menu(pMeta, bool(rec and rec.get('playcount')), pRecent)
        return rec, list(pContextMenu or []) + items

    def _folderWatchState(self, listItem, pTitle, rec):
        """Fortsetzen-Symbol an Ordnern (Film, Folge). Kodi liest bei Ordnern für ListItem.IsResumable nicht den
        InfoTag, sondern nur die Episoden-Zähler (CFileItem::IsResumable); Häkchen (Overlay aus playcount) und
        PercentPlayed kommen dagegen aus dem InfoTag. Zähler hier umgedeutet: 1 Eintrag, angefangen."""
        playcount = int(rec.get('playcount') or 0)
        resume = float(rec.get('resume') or 0)
        if resume > 0 and not playcount:
            listItem.setProperty('totalepisodes', '1')
            listItem.setProperty('watchedepisodes', '0')
            listItem.setProperty('inprogressepisodes', '1')
        # info statt debug: der Pi hat kein Debug-Log
        self.log.info('Gesehen-Status Ordner: {} playcount={} resume={}/{}', pTitle, playcount, resume, rec.get('total'))

    def render(self):
        kodiHandle = int(sys.argv[1])
        xbmcplugin.setContent(kodiHandle, self.contentType)
        xbmcplugin.addDirectoryItems(
            handle=kodiHandle,
            items=self.listItems,
            totalItems=len(self.listItems)
        )
        xbmcplugin.endOfDirectory(kodiHandle, cacheToDisc=self.cacheToDisc)



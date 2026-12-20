# -*- coding: utf-8 -*-
"""
SPDX-License-Identifier: MIT
Menü-Icons: jedem Menüeintrag einer Site das Icon nach seiner Aktion geben (Neu, Kino, Filme, Serien, Suche).
Die Dateien liegen in resources/art/menu, Präfix menu_ (siehe ListItems.add).
"""
from .params import Params

ICON_BY_ACTION = {
    'listNew': 'menu_neu.png',
    'listCinema': 'menu_kino.png',
    'listMovie': 'menu_film.png',
    'listSeries': 'menu_serien.png',
    'listSearch': 'menu_suche.png',
    'listByYear': 'menu_jahr.png',
    'listByGenre': 'menu_genre.png',
    'listByCountry': 'menu_land.png',
    'listByAZ': 'menu_az.png',
    'listByCollection': 'menu_menu.png',  # filmo: Kollektionen
    'listFilmsAZ': 'menu_az.png',    # filmpalast: Film A-Z
    'listSeriesAZ': 'menu_az.png',   # filmpalast: Serien A-Z
}


def iconForUrl(url):
    if not url:
        return None
    p = Params()
    p.load(url)
    return ICON_BY_ACTION.get(p.get('action'))


def applyMenuIcons(pListItemsDto):
    """Setzt das Icon je Eintrag, wenn noch keines gesetzt ist."""
    for entry in pListItemsDto.listItems:
        if not entry.icon:
            icon = iconForUrl(entry.url)
            if icon:
                entry.icon = icon

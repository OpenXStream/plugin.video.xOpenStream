# -*- coding: utf-8 -*-
"""
Release-Namen auswerten (z. B. "Shogun.2024.S01E01.Anjin.GERMAN.AAC.1080p.WEB.x265-w00t").

Liefert Titel, Staffel/Folge, Sprache, Auflösung, Quelle, Codec, Audio und Gruppe.
Fehlt ein Teil, bleibt das Feld leer (nichts raten).

SPDX-License-Identifier: MIT
"""
import re

_SXXEXX = re.compile(r'^S(\d{1,2})E(\d{1,3})$', re.I)
_YEAR = re.compile(r'^(19|20)\d{2}$')
_RES = re.compile(r'^(2160|1440|1080|720|576|480)p$', re.I)
_LANG = {'GERMAN': 'GERMAN', 'DEU': 'GERMAN', 'ENGLISH': 'ENGLISH', 'MULTI': 'MULTI',
         'SUBBED': 'SUBBED', 'DUBBED': 'DUBBED'}
_SOURCE = {'WEB': 'WEB', 'WEBRIP': 'WEBRip', 'WEB-DL': 'WEB-DL', 'WEBDL': 'WEB-DL',
           'BLURAY': 'BluRay', 'BDRIP': 'BDRip', 'HDTV': 'HDTV', 'DVDRIP': 'DVDRip', 'DVD': 'DVD'}
_CODEC = {'X265': 'x265', 'X264': 'x264', 'HEVC': 'HEVC', 'AVC': 'AVC', 'H264': 'x264', 'H265': 'x265'}
_AUDIO = {'AAC': 'AAC', 'AC3': 'AC3', 'DD5': 'DD5.1', 'DTS': 'DTS', 'EAC3': 'EAC3', 'DDP5': 'DD+5.1'}


def parse_release(name):
    """Zerlegt einen Release-Namen. Gibt ein dict zurück; unbekannte Felder sind leer."""
    result = {'title': '', 'year': '', 'season': '', 'episode': '', 'episode_title': '',
              'languages': [], 'resolution': '', 'source': '', 'codec': '', 'audio': '', 'group': ''}
    if not name:
        return result
    text = name.strip()

    # Unsichtbare Zeichen (Zero-Width-Space am Namensende) entfernen
    text = text.replace('​', '').strip()

    # Gruppe: alles nach dem letzten Bindestrich im Teil nach dem Codec (z. B. "x265-w00t")
    if '-' in text:
        head, group = text.rsplit('-', 1)
        if group and '.' not in group and ' ' not in group:
            result['group'] = group
            text = head

    tokens = [t for t in re.split(r'[.\s_]+', text) if t]
    title_tokens = []
    episode_tokens = []
    stopped = False
    in_episode = False
    for tok in tokens:
        up = tok.upper()
        m = _SXXEXX.match(tok)
        if m:
            result['season'] = str(int(m.group(1)))
            result['episode'] = str(int(m.group(2)))
            stopped = True
            in_episode = True
            continue
        if in_episode and not _is_tech(tok):
            # Wörter direkt nach SxxExx sind der Episodentitel (z. B. "Anjin")
            episode_tokens.append(tok)
            continue
        in_episode = False
        if _YEAR.match(tok) and not result['year'] and not stopped:
            result['year'] = tok
            stopped = True
            continue
        if _RES.match(tok):
            result['resolution'] = tok.lower()
            stopped = True
            continue
        if up in _LANG:
            if _LANG[up] not in result['languages']:
                result['languages'].append(_LANG[up])
            stopped = True
            continue
        if up == 'DL':
            # "DL" hat mit der Sprache nichts zu tun: ignorieren
            continue
        if up in _SOURCE:
            result['source'] = _SOURCE[up]
            stopped = True
            continue
        if up in _CODEC:
            result['codec'] = _CODEC[up]
            stopped = True
            continue
        if up in _AUDIO:
            result['audio'] = _AUDIO[up]
            stopped = True
            continue
        if not stopped:
            title_tokens.append(tok)

    result['title'] = ' '.join(title_tokens)
    result['episode_title'] = ' '.join(episode_tokens)
    return result


def _is_tech(tok):
    """True, wenn das Wort ein technisches Merkmal ist (Sprache, Auflösung, Quelle, Codec, Audio)."""
    up = tok.upper()
    return (bool(_RES.match(tok)) or up in _LANG or up == 'DL' or up in _SOURCE
            or up in _CODEC or up in _AUDIO or bool(_YEAR.match(tok)))


_RES_IN_TEXT = re.compile(r'(?<!\d)(2160|1440|1080|720|576|480)\s*p?(?!\d)', re.I)
_SOURCE_DISPLAY = {'HD': 'HD', 'SD': 'SD', 'CAM': 'CAM', 'HDCAM': 'HDCAM', 'TS': 'TS', 'HDTS': 'HDTS',
                   'MD.CAM': 'MD.CAM', 'MD.TS': 'MD.TS', 'WEB': 'WEB', 'WEBRIP': 'WEBRip', 'WEB-DL': 'WEB-DL',
                   'HDTV': 'HDTV', 'BLURAY': 'BluRay', 'BRRIP': 'BRRip', 'BDRIP': 'BDRip', 'DVDRIP': 'DVDRip', 'DVD': 'DVD'}


def split_quality(text):
    """Qualitätsangabe einer Seite in (Auflösung, Quelle) zerlegen.
    '720' oder '1080p' -> Auflösung; 'HD', 'WEBRip', 'MD.CAM' -> Quelle; '4K' -> 2160p. Nichts Erratenes: leer bleibt leer."""
    if text is None:
        return '', ''
    t = str(text).strip()
    if not t or t.lower() == 'none':
        return '', ''
    resolution = ''
    m = _RES_IN_TEXT.search(t)
    if m:
        resolution = m.group(1) + 'p'
        t = (t[:m.start()] + ' ' + t[m.end():]).strip()
    elif re.search(r'(?<![A-Za-z])4K(?![A-Za-z])', t, re.I):
        resolution = '2160p'
        t = re.sub(r'(?<![A-Za-z])4K(?![A-Za-z])', ' ', t, flags=re.I).strip()
    source = re.sub(r'[\s*\[\]()]+', ' ', t).strip(' .-')
    if source:
        source = _SOURCE_DISPLAY.get(source.upper(), source)
    return resolution, source


# Unsichtbare Zeichen (Leerzeichen ohne Breite, weiches Trennzeichen, Richtungszeichen, BOM): manche Seiten
# hängen sie an Titel (filmo „The Birthday​ Gift​“, kinoger „… (2020)​“)
_INVISIBLE = re.compile('[­​-‏‪-‮⁠-⁤﻿]')


def strip_invisible(text):
    """Text ohne unsichtbare Zeichen. Nicht-Text (z. B. Menü-Labels als Zahl) bleibt unverändert."""
    if not isinstance(text, str):
        return text
    return _INVISIBLE.sub('', text).strip()


_YEAR_END = re.compile(r'\s*(?:\(((?:19|20)\d{2})\)|\*((?:19|20)\d{2})\*)\s*$')  # „(2025)“ oder „*2025*“ (filmpalast)


def split_title_year(name):
    """(Titel, Jahr): nur ein abschließendes „(JJJJ)“ oder „*JJJJ*“ wird abgetrennt („Whalefall (2026)“ -> „Whalefall“, „2026“).
    Jahreszahlen im Titel („1917“, „Blade Runner 2099“) bleiben. Bliebe nichts übrig, bleibt der Name unverändert."""
    text = strip_invisible(str(name or ''))
    m = _YEAR_END.search(text)
    if not m:
        return text, ''
    title = text[:m.start()].strip()
    if not title:
        return text, ''
    return title, m.group(1) or m.group(2)


_MARKER_TAIL = re.compile(r'\s*(?:\*([^*]{1,30})\*|\[([^\]]{1,30})\])\s*$')
_YEAR_ONLY = re.compile(r'^(?:19|20)\d{2}$')
_LANG_MARKERS = {'ENGLISH': 'ENGLISH', 'ENGLISCH': 'ENGLISH', 'SUBBED': 'SUBBED', 'GERSUB': 'GerSub'}
_EDITION_MARKERS = {"DIRECTOR'S CUT": "Director's Cut", 'DIRECTORS CUT': "Director's Cut", 'EXTENDED': 'Extended',
                    'UNRATED': 'Unrated', 'REMASTERED': 'Remastered', 'UNCUT': 'Uncut'}


def _classify_marker(value):
    """(Feld, Wert) eines Markers: Feld 'lang', 'source', 'resolution' oder 'edition'. None bei unbekanntem Marker."""
    up = value.strip().upper()
    if up in _LANG_MARKERS:
        return 'lang', _LANG_MARKERS[up]
    if up in _EDITION_MARKERS:
        return 'edition', _EDITION_MARKERS[up]
    resolution, source = split_quality(value)
    if resolution:
        return 'resolution', resolution
    if source and source.upper() in _SOURCE_DISPLAY:
        return 'source', source
    return None


def split_title_markers(name):
    """Marker am Titelende in Felder zerlegen: ('Das Ende *English*') -> ('Das Ende', {'lang': 'ENGLISH'}).
    Editionen bleiben im Titel („Fearless (Director's Cut)“). Ein unbekannter Marker lässt den Titel unverändert,
    damit nichts geraten wird. Gibt (Titel, {Feld: Wert}) zurück."""
    original = strip_invisible(str(name or ''))
    text = original
    fields, editions = {}, []
    while True:
        m = _MARKER_TAIL.search(text)
        if not m:
            break
        value = m.group(1) or m.group(2)
        if _YEAR_ONLY.match(value.strip()):
            break  # Jahr „*2025*“ ist kein Marker: bleibt stehen für split_title_year
        kind = _classify_marker(value)
        if kind is None:
            return original, {}
        field, value = kind
        if field == 'edition':
            editions.insert(0, value)
        else:
            fields.setdefault(field, value)
        text = text[:m.start()].rstrip()
    if not text:
        return original, {}
    for edition in editions:
        text = '%s (%s)' % (text, edition)
    return text, fields


def listing_episode(text):
    """
    Episodentext aus der Seitenliste in Felder: "Shogun S01E01Shogun.2024.S01E01.Anjin.GERMAN…"
    -> ('1', '1', 'Anjin'). Ohne SxxExx: (None, None, Text). Das Label baut labels.py.
    """
    if not text:
        return None, None, text
    m = re.match(r'^(.*?)\s*S(\d{1,2})E(\d{1,3})(.*)$', text.strip(), re.I)
    if not m:
        return None, None, text
    episode_title = parse_release(m.group(4)).get('episode_title', '')
    return str(int(m.group(2))), str(int(m.group(3))), episode_title

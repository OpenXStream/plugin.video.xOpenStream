# -*- coding: utf-8 -*-
"""
Labels aller Einträge an einer Stelle (Regel: rules/new-rule.md, Abschnitt „Labels“).

Sites übergeben nur Felder (Name, Staffel, Folge, Jahr, Qualität, Sprache); ListItemDTO.add baut daraus das Label:
- Menü-Labels als Zahl (30500) bleiben Zahl, ListItems übersetzt sie.
- Hoster: „Hoster - Sprache Auflösung Quelle - Titel - S01E05 - Folgentitel“ aus dem Metadaten-Objekt.
- Folge: „S01E05 - Folgentitel“, ohne Staffel „E05 - …“, ohne Titel nur die Kennung.
- Staffel: „Staffel 1“.
- Sonst der Name (Titel von der Site).

SPDX-License-Identifier: MIT
"""

SEASON_LABEL = 'Staffel %s'


def _set(value):
    """Feld gesetzt? 0 und '0' zählen (Staffel 0), None, '' und 'None' nicht."""
    return value is not None and str(value).strip() not in ('', 'None')


def _num(value, prefix):
    text = str(value).strip()
    return '%s%02d' % (prefix, int(text)) if text.isdigit() else prefix + text


def episode_code(season, episode):
    """„S01E05“; ohne Staffel „E05“; nicht-numerische Werte roh („E5a“). Leer ohne Folge."""
    if not _set(episode):
        return ''
    code = _num(episode, 'E')
    return _num(season, 'S') + code if _set(season) else code


def hoster_label(meta):
    """Anzeige eines Hosters: 'Hoster - Sprache Qualität - Titel - SxxExx - Folgentitel'. Leer, wenn nichts da ist."""
    if not meta:
        return ''
    hoster = str(meta.get('hoster') or '')
    # Reihenfolge der Attribute: Sprache, Auflösung, Quelle
    attributes = ' '.join(str(meta[k]) for k in ('lang', 'resolution', 'source') if meta.get(k))
    title = [str(meta.get('title') or ''), episode_code(meta.get('season'), meta.get('episode')),
             str(meta.get('sub') or '')]
    return ' - '.join(x for x in [hoster, attributes] + title if x)


def entry_label(pType, name, season, episode, meta):
    """Label eines Eintrags aus seinen Feldern. season/episode sind die eigenen Werte des Eintrags,
    meta das fertige Metadaten-Objekt (Staffel des Elternteils, Folgentitel ohne Serientitel)."""
    if isinstance(name, int):
        return name
    name = '' if name is None else str(name)
    if pType == 'HI':
        return hoster_label(meta) or name
    if _set(episode):
        code = episode_code(season if _set(season) else meta.get('season'), episode)
        # Folgentitel aus der Meta (ohne vorangestellten Serientitel); ohne Serientitel im Elternteil der Name
        sub = meta.get('sub') or name
        return '%s - %s' % (code, sub) if sub else code
    if _set(season):
        return SEASON_LABEL % str(season).strip()
    return name

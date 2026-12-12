"""Specific F2 nest selection. Names, progress and action must belong to the same row."""
import re
import unicodedata
from collections import Counter

NESTS = 'Selected nests'
PICK_NESTS = 'Nest locations'
REGIONS = (
    ('Mengzhou', ('Simulacrum Nexus', 'Southern Yuan Hills'),
     ('CureA', 'Xin', 'ThunderError', 'Yangyang', 'Qingxiao', 'Jingran')),
    ('Lahai-Roi', ('Starblind Crashsite', 'Rebirth Uplands', 'Stagnant Run'),
     ('IceA1', 'Support1', 'FireA1', 'FireA2', 'WindVision', 'LightWeakness', 'CureWeakness', 'AttackWeakness')),
    ('Nightmare Purification', ('Honami City', "Three Heroes' Crest", 'Tideline Verge', 'The Wastelands', 'Fallen Grave'),
     ('QianXiao', 'FireA', 'Support', 'Shield', 'DarkVision')),
)
TACET = set(REGIONS[0][1] + REGIONS[1][1])
NIGHTMARE = set(REGIONS[2][1])
NAMES = {
    'Simulacrum Nexus': ('梦枢天罗', '夢樞天羅'), 'Southern Yuan Hills': ('落渊南丘', '落淵南丘'),
    'Starblind Crashsite': ('盲望之塌', '盲望之塌'), 'Rebirth Uplands': ('复生丘原', '復生丘原'),
    'Stagnant Run': ('陷足流川', '陷足流川'), 'Honami City': ('穗波市', '穗波市'),
    "Three Heroes' Crest": ('三王峰', '三王峰'), 'Tideline Verge': ('潮痕岩滩', '潮痕岩灘'),
    'The Wastelands': ('受蚀地', '受蝕地'), 'Fallen Grave': ('千殁沉岛', '千歿沉島'),
}


def add_nest_settings(task):
    task.default_config[NESTS] = []
    task.config_type[NESTS] = {'hidden': True}
    task.config_description[PICK_NESTS] = 'Specific locations take priority over categories. Leave empty to use the task settings.'
    task.config_type[PICK_NESTS] = {'type': 'button', 'text': 'Select nests', 'callback': lambda: select_nests(task, task.config)}


def select_nests(task, config):
    from src.gui.DailyDialogs import NestDialog
    dialog = NestDialog(task, config)
    try:
        if dialog.exec():
            config[NESTS] = dialog.selection()
    finally:
        dialog.deleteLater()


def validate_nests(task):
    names = task.config.get(NESTS, [])
    if not isinstance(names, list) or any(name not in NAMES for name in names):
        raise ValueError(task.tr('Invalid nest selection. Select the locations again.'))


def _compact(text):
    return re.sub(r"[\s:·’'\-]", '', unicodedata.normalize('NFKC', text).casefold()).replace('穂', '穗')


def _titles():
    titles = {}
    for name, (cn, tw) in NAMES.items():
        suffixes = (('残象聚落', '殘象聚落', 'Tacet Discord Nest') if name in TACET
                    else ('梦魇聚落', '夢魘聚落', 'Nightmare Nest'))
        for location, suffix in zip((cn, tw, name), suffixes):
            titles[_compact(location + suffix)] = name
    return titles


_TITLES = _titles()
_COUNT = re.compile(r'(?<!\d)(\d{1,2})/(24|36|41|48)(?!\d)')
_GO = {'前往', '挑战', '直接挑战', '挑戰', '直接挑戰', 'challenge', 'go', 'proceed', 'startchallenge'}


def read_rows(boxes, width, height):
    """Require an unambiguous title, progress and visible button before selecting an incomplete row."""
    text = [(_compact(box.name), box) for box in boxes]
    titles = sorted(((box.y, _TITLES.get(s)) for s, box in text
                     if s.endswith(('聚落', 'nightmarenest', 'tacetdiscordnest'))), key=lambda pair: pair[0])
    counts = Counter(name for _, name in titles)
    rows = {}
    for index, (top, name) in enumerate(titles):
        if not name or counts[name] != 1:
            continue
        bottom = min(top + height * .126, titles[index + 1][0] if index + 1 < len(titles) else height * .95)
        region = [(s, b) for s, b in text if b.y >= top - .005 * height and b.y + b.height < bottom]
        progress = [match for s, _ in region for match in _COUNT.finditer(s)]
        buttons = [b for s, b in region if s in _GO and b.x >= .76 * width]
        if len(progress) != 1 or len(buttons) > 1:
            continue
        current, total = map(int, progress[0].groups())
        if current <= total and (current == total or buttons):
            rows[name] = (current, total, buttons[0] if buttons else None)
    return rows


def stable_rows(task):
    def read():
        return read_rows(task.ocr(.29, .16, .97, .96, threshold=.75), task.width, task.height)

    first = read()
    task.next_frame()
    for name, (current, total, button) in read().items():
        previous = first.get(name)
        if not previous or previous[:2] != (current, total):
            continue
        if button and (not previous[2] or abs(previous[2].y - button.y) > .008 * task.height
                       or abs(previous[2].x - button.x) > .015 * task.width):
            continue
        yield name, current, total, button

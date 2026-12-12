"""终焉矩阵每队选哪张增幅回路: 在「终局」矩阵页签的配队表里每队一格, 打本时照它选。

- 按队里的人存(玩法 + 队员 + 漂泊者形态), 不按队号: 哪支队打第几队是打的时候按疲劳和怪的抗性当场挑的。
- 换期后按本次识别的名称匹配。缓存只供页面显示，不能决定点击位置。
- 卡名是打本时在增幅回路页读的(OCR 偶尔读成繁体「強」「異」, 先归一再比), 存在 cache/endgame/matrix_buffs.json 给页面显示。
没单独选的队用「自动矩阵」里设的默认第几个。
"""
import json
import re
from datetime import datetime
from pathlib import Path

from ok import Logger
from src.endgame.characters import ROVER

logger = Logger.get_logger(__name__)

BUFF_CACHE = Path('cache') / 'endgame' / 'matrix_buffs.json'
BUFF_COUNT = 4

# OCR 偶尔给出的繁体 -> 简体(卡名、说明里见过的和可能出现的)
TRADITIONAL = str.maketrans({
    '強': '强', '異': '异', '應': '应', '礎': '础', '傷': '伤', '諧': '谐', '壞': '坏', '護': '护', '聲': '声',
    '響': '响', '擊': '击', '導': '导', '電': '电', '氣': '气', '動': '动', '熱': '热', '滅': '灭', '協': '协',
    '調': '调', '屬': '属', '終': '终', '極': '极', '減': '减', '輔': '辅', '環': '环', '復': '复', '體': '体',
    '態': '态', '點': '点', '擴': '扩', '張': '张', '鳴': '鸣', '與': '与', '會': '会', '對': '对', '發': '发',
    '時': '时', '間': '间', '續': '续', '漸': '渐', '幣': '币', '效': '效', '効': '效',
})
NOT_TITLE = re.compile(r'[^一-鿿]')  # 卡名只有汉字: 空格、标点、OCR 带出来的杂字都去掉


def clean_title(text):
    return NOT_TITLE.sub('', str(text or '').translate(TRADITIONAL))


def team_key(sub, members, rover_form=None):
    """这队的增幅回路按这个存: 玩法|队员(排好序)@漂泊者形态。"""
    names = '+'.join(sorted(set(members), key=str.casefold))
    form = f'@{rover_form.name}' if rover_form is not None and ROVER in members else ''
    return f'{sub}|{names}{form}'


def _valid(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if 1 <= value <= BUFF_COUNT else None
    if isinstance(value, str):
        return clean_title(value) or None
    return None


def stored_choices(options):
    """存的 {team_key: 卡名或位置} 的拷贝(坏了的项去掉); 改完整个赋回选项才会存盘。"""
    raw = options.get('matrix_buffs')
    if not isinstance(raw, dict):
        return {}
    return {key: value for key, value in ((key, _valid(value)) for key, value in raw.items())
            if isinstance(key, str) and value is not None}


def stored_choice(options, sub, members, rover_form=None):
    """这队单独选的增幅回路: 卡名(str) / 位置(1~4) / None = 用默认。"""
    return stored_choices(options).get(team_key(sub, members, rover_form))


def with_choice(options, key, value):
    """改完这队以后的 matrix_buffs(新字典); value None = 改回默认。"""
    choices = stored_choices(options)
    value = _valid(value)
    if value is None:
        choices.pop(key, None)
    else:
        choices[key] = value
    return choices


def titles_from_boxes(boxes, width, centers, half):
    """增幅回路页卡名那一行的 OCR 结果 -> 四张卡的名字(按卡中心 x 分, 读不出的是 '')。"""
    titles = [''] * len(centers)
    for box in boxes or ():
        x = (box.x + box.width / 2) / width
        for index, center in enumerate(centers):
            if abs(x - center) <= half:
                titles[index] = clean_title(titles[index] + str(box.name))
                break
    return tuple(titles)


def resolve(choice, titles, default):
    """只在本次画面唯一匹配时应用指定的卡名。"""
    if choice is None:
        return default
    wanted = _valid(choice)
    if isinstance(wanted, int):
        return wanted
    cleaned = [clean_title(title) for title in titles[:BUFF_COUNT]]
    if wanted and cleaned.count(wanted) == 1:
        return cleaned.index(wanted) + 1
    return None


def load_titles(sub, path=None):
    """上次在这个玩法的增幅回路页读到的四张卡名; 没读过是 ()。"""
    path = Path(path) if path else BUFF_CACHE
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return ()
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        logger.warning(f'endgame: read {path} failed: {e}')
        return ()
    entry = payload.get(sub) if isinstance(payload, dict) else None
    titles = entry.get('titles') if isinstance(entry, dict) else None
    if not isinstance(titles, list):
        return ()
    return tuple(clean_title(title) if isinstance(title, str) else '' for title in titles[:BUFF_COUNT])


def save_titles(sub, titles, path=None, now=None):
    """记下这次读到的卡名(读不出的那张沿用上次的); 和上次一样就不写。返回写了没有。"""
    path = Path(path) if path else BUFF_CACHE
    titles = tuple(clean_title(title) for title in titles)
    if not any(titles):
        return False
    old = load_titles(sub, path)
    merged = tuple(title or (old[index] if index < len(old) else '') for index, title in enumerate(titles))
    if merged == old:
        return False
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
        payload = payload if isinstance(payload, dict) else {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        payload = {}
    payload[sub] = {'titles': list(merged), 'read_at': (now or datetime.now()).strftime('%Y-%m-%d %H:%M')}
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(path)
    return True

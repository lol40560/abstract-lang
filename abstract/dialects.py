"""版本化保留字。文法只依賴正規記號。"""

from dataclasses import dataclass
import json
from pathlib import Path
from types import MappingProxyType

DIALECTS = ("文言", "白話", "抽象", "抽象 1.0", "實驗")
REGISTRY_VERSION = 2
LEGACY_REGISTRY = {
    "VAR": ("吾有", "變數", "給到"), "CONST": ("定", "常數", "焊死"),
    "FN": ("術", "函式", "整活"), "PRINT": ("曰", "輸出", "開香檳"),
    "INPUT": ("問", "輸入", "麥克風給你"), "IF": ("若", "如果", "假如"),
    "ELIF": ("又若", "否則如果", "退一萬步"), "ELSE": ("否則", "不然", "實在不行"),
    "THEN": ("則", "那麼", "直接"), "TRUE": ("然", "真", "包的"),
    "FALSE": ("非", "假", "並非"), "NULL": ("無", "空值", "虛無"),
    "WHILE": ("當", "當條件成立", "無限續杯"), "FOR": ("遍歷", "對於", "挨個點名"),
    "RETURN": ("歸", "返回", "給你了"), "BREAK": ("止", "跳出", "寄"),
    "CONTINUE": ("續", "繼續", "接著奏樂"), "THROW": ("擲", "拋出", "紅溫"),
    "TRY": ("試", "嘗試", "試試水"), "CATCH": ("捕", "捕捉", "接鍋"),
    "IMPORT": ("引", "匯入", "搖人"), "EXPORT": ("出", "匯出", "上架"),
    "ASSERT": ("驗", "斷言", "我要驗牌"), "END": ("終", "結束", "收"),
    "IN": ("於", "之中", "裡面"), "AS": ("為", "別名", "掛名"),
    "STRUCT": ("物", "結構", "人設"), "MATCH": ("辨", "比對", "對號入座"),
    "CASE": ("逢", "情形", "這一款"), "SET": ("集", "集合", "去重桶"),
}
WORD_OPERATORS = {
    "加": "+", "減": "-", "乘": "*", "除": "/", "餘": "%", "冪": "**",
    "等於": "==", "不等於": "!=", "大於": ">", "小於": "<",
    "大於等於": ">=", "小於等於": "<=", "且": "&&", "或": "||",
}


MODERN_WORDS = {
    "FN": "起手", "PRINT": "銳評", "INPUT": "等你說", "IF": "要是",
    "ELIF": "再不然", "ELSE": "不然", "THEN": "就", "NULL": "無",
    "WHILE": "一直", "FOR": "逐個", "RETURN": "交卷", "CONTINUE": "接著",
    "THROW": "拉完了", "TRY": "試試", "CATCH": "兜底", "EXPORT": "公開",
    "IN": "於", "AS": "別名", "STRUCT": "結構", "CASE": "對上", "SET": "集合",
}
REGISTRY = {key: (*words[:2], MODERN_WORDS.get(key, words[2])) for key, words in LEGACY_REGISTRY.items()}
REGISTRY["FINALLY"] = ("終試", "最後", "收尾")

SYNTAX_MODES = ("auto", "0.1", "0.2")
OLD = {word: key for key, words in LEGACY_REGISTRY.items() for word in words}
NEW = {word: key for key, words in REGISTRY.items() for word in words}
NEW["發言"] = "PRINT"
DEPRECATED = {word: REGISTRY[key][2] for word, key in OLD.items() if word not in NEW}
SETTINGS_FILE = "抽象.json"


@dataclass(frozen=True, slots=True)
class Syntax:
    version: str
    aliases: object
    preferred: object
    packs: tuple = ()


def syntax(version="auto", packs=()):
    if version not in SYNTAX_MODES:
        raise ValueError(f"未知語法版本「{version}」。")
    table = dict(WORD_OPERATORS)
    if version != "0.2":
        table.update(OLD)
    if version != "0.1":
        table.update(NEW)
    preferred, installed = {}, set()
    for pack in packs:
        if not isinstance(pack, dict) or set(pack) != {"名稱", "版本", "別名"}:
            raise ValueError("別名套件須包含名稱、版本、別名三個欄位。")
        name, ver, mappings = (pack[k] for k in ("名稱", "版本", "別名"))
        import re
        if not isinstance(name, str) or not name.isidentifier() or len(name) > 40:
            raise ValueError("套件名稱必須是 40 字以內的識別字。")
        if (not isinstance(ver, str) or not re.fullmatch(
                r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", ver) or len(ver) > 32):
            raise ValueError("套件版本須為 x.y.z。")
        if name in installed:
            raise ValueError(f"重複啟用別名套件「{name}」。")
        if not isinstance(mappings, dict) or not mappings:
            raise ValueError("別名須為語法記號至詞彙清單的映射。")
        installed.add(name)
        for key, words in mappings.items():
            active = LEGACY_REGISTRY if version == "0.1" else REGISTRY
            if key not in active or not isinstance(words, list) or not 1 <= len(words) <= 32:
                raise ValueError(f"不支援的別名記號或詞彙清單「{key}」。")
            for word in words:
                if (not isinstance(word, str) or not word.isidentifier() or len(word) > 30
                        or word in {"整數","浮點數","布林","字串","數值","陣列","字典",
                                    "物件","範圍","模組","任意","長度","型別","轉整數","字串化"}):
                    raise ValueError(f"無效或歧義的別名「{word}」。")
                reserved = table.get(word) or OLD.get(word) or NEW.get(word)
                if reserved and reserved != key:
                    raise ValueError(f"別名「{word}」與 {reserved} 衝突。")
                if word == "非":
                    raise ValueError("非是有上下文語意的保留字，不能做為自訂別名。")
                table[word] = key
            preferred.setdefault(key, words[0])
    return Syntax(version, MappingProxyType(table), MappingProxyType(preferred), tuple(packs))


DEFAULT_SYNTAX = syntax()
ALIASES = DEFAULT_SYNTAX.aliases


def keywords(config=DEFAULT_SYNTAX):
    return list(dict.fromkeys([*config.preferred.values(),
                               *(w for words in REGISTRY.values() for w in reversed(words) if w in config.aliases),
                               *(word for word in config.aliases if word not in DEPRECATED)]))


def project_syntax(path, override=None, *, root=None):
    if path == "-" or str(path).startswith("<"):
        base = Path(root or Path.cwd()).resolve()
    else:
        base = Path(path).resolve()
        base = base if base.is_dir() else base.parent
    boundary = Path(root).resolve() if root else None
    candidates = (base, *base.parents) if not boundary or base.is_relative_to(boundary) else (base,)
    for directory in candidates:
        location = directory / SETTINGS_FILE
        if location.is_file():
            if location.stat().st_size > 65_536:
                raise ValueError("方言設定檔超過 64 KiB。")
            data = json.loads(location.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or set(data) - {"語法", "別名套件"}:
                raise ValueError("方言設定只接受語法及別名套件欄位。")
            packs = data.get("別名套件", [])
            if not isinstance(packs, list) or len(packs) > 12:
                raise ValueError("專案最多可啟用十二個別名套件。")
            return syntax(override or data.get("語法", "auto"), packs)
        if directory == boundary:
            break
    return syntax(override or "auto")

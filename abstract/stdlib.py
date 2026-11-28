import json
import math
import random
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic, time
from urllib.parse import quote, unquote, urlsplit

from .diagnostics import Diagnostic, PERSONALITIES
from .runtime import (Module, Native, NUMBERS, check_type, display, equal, iterable,
                      key_value, type_name)

MODULES = {}
BUILTINS = {}


def native(entries, name, count):
    low, high = (count, count) if isinstance(count, int) else count
    def register(fn):
        def invoke(rt, span, *args):
            try:
                return fn(rt, span, *args)
            except (ValueError, TypeError, OverflowError, OSError, EOFError) as error:
                raise Diagnostic("E2002", f"「{name}」的輸入或作業無效（{type(error).__name__}）。", span) from None
            except RecursionError:
                raise Diagnostic("E2007", f"「{name}」的資料巢狀超過額度。", span) from None
        entries[name] = Native(name, invoke, low, high)
        return fn
    return register


def module(name):
    entries = MODULES.setdefault(name, {})
    return lambda word, count: native(entries, word, count)


def builtins():
    return BUILTINS


ORIGINAL_MODULES = {"算數", "文字", "資料", "時間", "隨機", "檔案", "網路", "抽象"}


def standard_module(name, version="auto"):
    if name in MODULES and (version != "0.1" or name in ORIGINAL_MODULES):
        return Module(name, MODULES[name].copy())
    return None


def require(rt, span, value, typ):
    check_type(value, typ, span)
    return value


def collect(rt, span, collection):
    rt.check_growth(list, len(collection), span) if isinstance(collection, (str, list, range, set, dict)) else None
    return list(iterable(collection, span))


@native(BUILTINS, "長度", 1)
def length(rt, span, value):
    if not isinstance(value, (str, list, range, dict, set)):
        raise Diagnostic("E2002", f"「{type_name(value)}」沒有長度。", span)
    return len(value)


@native(BUILTINS, "字串化", 1)
def stringify(rt, span, value):
    return rt.account(display(value, text_limit=rt.limits.collection), span)


@native(BUILTINS, "轉整數", 1)
def integer(rt, span, value):
    if type(value) not in (*NUMBERS, str):
        raise Diagnostic("E2002", "只能將數值或十進位字串轉成整數。", span)
    if isinstance(value, str) and (len(value) > 1024 or not value.strip().lstrip("+-").isascii()
                                  or not value.strip().lstrip("+-").isdigit()):
        raise Diagnostic("E2002", "無法解析十進位整數。", span)
    return rt.account(int(value), span)


@native(BUILTINS, "型別", 1)
def typename(rt, span, value):
    return type_name(value)


math_fn = module("算數")
for name, function in {
    "絕對值": abs, "平方根": math.sqrt, "正弦": math.sin, "餘弦": math.cos,
    "正切": math.tan, "對數": math.log, "向下取整": math.floor, "向上取整": math.ceil,
}.items():
    def unary(rt, span, x, fn=function):
        return rt.account(fn(require(rt, span, x, "數值")), span)
    math_fn(name, 1)(unary)
MODULES["算數"].update(圓周率=math.pi, 自然常數=math.e)


@math_fn("四捨五入", (1, 2))
def rounding(rt, span, value, digits=0):
    from decimal import Decimal, ROUND_HALF_UP, localcontext
    require(rt, span, value, "數值")
    require(rt, span, digits, "整數")
    if abs(digits) > 100:
        raise ValueError
    with localcontext() as ctx:
        ctx.prec = 1500
        result = Decimal(str(value)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
        return rt.account(int(result) if digits <= 0 else float(result), span)


def extremum(fn):
    def extreme(rt, span, *values):
        for value in values:
            require(rt, span, value, "數值")
        return fn(values)
    return extreme


math_fn("最小", (1, 20_000))(extremum(min))
math_fn("最大", (1, 20_000))(extremum(max))

strings = module("文字")
strings("長度", 1)(lambda rt, sp, x: len(require(rt, sp, x, "字串")))
strings("轉換", 1)(stringify)


@strings("分割", 2)
def split(rt, span, string, separator):
    string, separator = (require(rt, span, v, "字串") for v in (string, separator))
    if not separator:
        raise ValueError
    rt.size_guard(string.count(separator) + 1, span)
    return rt.account([rt.account(item, span) for item in string.split(separator)], span)


@strings("接合", 2)
def join(rt, span, separator, values):
    separator = require(rt, span, separator, "字串")
    parts = [require(rt, span, v, "字串") for v in collect(rt, span, values)]
    rt.check_growth(str, sum(map(len, parts)) + max(0, len(parts) - 1) * len(separator), span)
    return rt.account(separator.join(parts), span)


@strings("替換", 3)
def replace(rt, span, string, old, new):
    string, old, new = (require(rt, span, v, "字串") for v in (string, old, new))
    rt.check_growth(str, len(string) + string.count(old) * (len(new) - len(old)), span)
    return rt.account(string.replace(old, new), span)


@strings("搜尋", 2)
def find_text(rt, span, string, needle):
    a, b = (require(rt, span, v, "字串") for v in (string, needle))
    return a.find(b)


@strings("格式", (1, 20_000))
def format_text(rt, span, template, *values):
    pieces = require(rt, span, template, "字串").split("{}")
    if len(pieces) != len(values) + 1:
        raise Diagnostic("E2002", "每個引數須對應一個 {} 佔位符。", span)
    result, size = [pieces[0]], len(pieces[0])
    for value, part in zip(values, pieces[1:]):
        text = display(value, text_limit=rt.limits.collection)
        size += len(text) + len(part)
        rt.check_growth(str, size, span)
        result.extend((text, part))
    return rt.account("".join(result), span)


data = module("資料")


@data("排序", 1)
def sort(rt, span, collection):
    values = collect(rt, span, collection)
    if not all(type(item) in NUMBERS for item in values) and not all(type(item) is str for item in values):
        raise Diagnostic("E2002", "排序需要全為數值或全為字串。", span)
    return rt.account(sorted(values), span)


@data("映射", 2)
def mapping(rt, span, collection, fn):
    values = collect(rt, span, collection)
    return rt.account([rt.call(fn, [item], span) for item in values], span)


@data("篩選", 2)
def filtering(rt, span, collection, fn):
    values = collect(rt, span, collection)
    return rt.account([item for item in values if require(rt, span, rt.call(fn, [item], span), "布林")], span)


@data("歸約", 3)
def reduce(rt, span, collection, fn, initial):
    for item in collect(rt, span, collection):
        rt.tick(span)
        initial = rt.call(fn, [initial, item], span)
    return initial


@data("搜尋", 2)
def find_data(rt, span, collection, wanted):
    for i, item in enumerate(iterable(collection, span)):
        rt.tick(span)
        if equal(item, wanted, tick=lambda: rt.tick(span)):
            return i
    return -1


@data("去重", 1)
def unique(rt, span, collection):
    result = {}
    for item in iterable(collection, span):
        rt.tick(span)
        result.setdefault(key_value(item, span), item)
    return rt.account(list(result.values()), span)


@data("追加", 2)
def append(rt, span, values, item):
    require(rt, span, values, "陣列")
    rt.check_growth(list, len(values) + 1, span)
    rt.charge(16, span)
    values.append(item)
    return values


@data("移除末項", 1)
def pop(rt, span, values):
    if not require(rt, span, values, "陣列"):
        raise ValueError
    return values.pop()


@data("值", 1)
def values(rt, span, collection):
    return rt.account([item for _, item in require(rt, span, collection, "字典").values()], span)


@data("加入集合", 2)
def add_set(rt, span, collection, item):
    require(rt, span, collection, "集合")
    key = key_value(item, span)
    if key not in collection:
        rt.size_guard(len(collection) + 1, span)
        rt.charge(96, span)
        collection.add(key)
    return collection


clock = module("時間")


def allow_clock(rt, span):
    if not rt.clock:
        raise Diagnostic("E3002", "此模式停用了實際時鐘。", span)


@clock("現在", 0)
def now(rt, span):
    allow_clock(rt, span)
    return datetime.now(timezone.utc).isoformat()


@clock("時間戳", 0)
def stamp(rt, span):
    allow_clock(rt, span)
    return time()


@clock("單調時間", 0)
def monotonic_stamp(rt, span):
    allow_clock(rt, span)
    return monotonic()


@clock("時長", 2)
def duration(rt, span, start, end):
    a, b = (require(rt, span, v, "數值") for v in (start, end))
    return rt.account(b - a, span)


@clock("轉日期", 1)
def date_from_stamp(rt, span, value):
    return datetime.fromtimestamp(require(rt, span, value, "數值"), timezone.utc).isoformat()


@clock("格式", 2)
def date_format(rt, span, iso, template):
    iso, template = (require(rt, span, v, "字串") for v in (iso, template))
    if len(template) > 512:
        raise ValueError
    return rt.account(datetime.fromisoformat(iso).strftime(template), span)


rnd = module("隨機")


def generator(rt):
    if not hasattr(rt, "random"):
        rt.random = random.Random(0)
    return rt.random


@rnd("種子", 1)
def seed(rt, span, value):
    generator(rt).seed(require(rt, span, value, "整數"))


@rnd("整數", 2)
def random_int(rt, span, low, high):
    a, b = (require(rt, span, v, "整數") for v in (low, high))
    return generator(rt).randint(a, b)


@rnd("選擇", 1)
def random_choice(rt, span, collection):
    items = collect(rt, span, collection)
    if not items:
        raise ValueError
    return generator(rt).choice(items)


@rnd("洗牌", 1)
def shuffle(rt, span, collection):
    result = collect(rt, span, collection)
    generator(rt).shuffle(result)
    return rt.account(result, span)


files = module("檔案")


def rooted(rt, span, value):
    if rt.file_root is None:
        raise Diagnostic("E3002", "檔案作業需要 --allow-file 根目錄。", span)
    name = Path(require(rt, span, value, "字串"))
    root = Path(rt.file_root).resolve()
    if name.is_absolute():
        raise Diagnostic("E3002", "檔案模組只接受根目錄內的相對路徑。", span)
    path = (root / name).resolve()
    if not path.is_relative_to(root):
        raise Diagnostic("E3002", "檔案路徑超出授權目錄。", span)
    return path


@files("讀取", 1)
def read_file(rt, span, name):
    path = rooted(rt, span, name)
    if not path.is_file():
        raise ValueError
    with path.open("rb") as file:
        contents = file.read(rt.limits.collection * 4 + 1)
    if len(contents) > rt.limits.collection * 4:
        raise Diagnostic("E2007", "檔案超過讀取額度。", span)
    return rt.account(contents.decode("utf-8"), span)


@files("寫入", 2)
def write_file(rt, span, name, contents):
    value = require(rt, span, contents, "字串")
    path = rooted(rt, span, name)
    if path.exists() and not path.is_file():
        raise ValueError
    path.write_text(value, encoding="utf-8")
    return len(value)


@files("列目錄", 1)
def directory(rt, span, name):
    result = []
    for file in rooted(rt, span, name).iterdir():
        rt.tick(span)
        rt.size_guard(len(result) + 1, span)
        result.append(rt.account(file.name, span))
    return rt.account(sorted(result), span)


@files("接路徑", (1, 100))
def join_path(rt, span, *names):
    parts = [require(rt, span, name, "字串") for name in names]
    rt.check_growth(str, sum(len(part) + 1 for part in parts), span)
    return rt.account(str(Path(*parts)), span)


net = module("網路")


def from_json(rt, span, value, depth=0):
    if depth > 50:
        raise Diagnostic("E2007", "JSON 的巢狀深度超過 50。", span)
    if isinstance(value, list):
        value = [from_json(rt, span, item, depth + 1) for item in value]
    elif isinstance(value, dict):
        value = {key_value(k, span): (rt.account(k, span), from_json(rt, span, v, depth + 1))
                 for k, v in value.items()}
    return rt.account(value, span)


@net("解碼", 1)
def decode(rt, span, text):
    return from_json(rt, span, json.loads(require(rt, span, text, "字串")))


@net("編碼", 1)
def encode(rt, span, value):
    budget = rt.limits.collection
    def plain(item, depth=0):
        nonlocal budget
        rt.tick(span)
        budget -= len(item) + 1 if isinstance(item, str) else 1
        if budget < 0 or depth > 50:
            raise Diagnostic("E2007", "JSON 大小或深度超過額度。", span)
        if isinstance(item, dict):
            result = {}
            for k, v in item.values():
                require(rt, span, k, "字串")
                result[plain(k, depth + 1)] = plain(v, depth + 1)
            return result
        if isinstance(item, list):
            return [plain(v, depth + 1) for v in item]
        if type(item) in (int, float, str, bool, type(None)):
            # Escaped strings and long integers can use many output characters.
            budget -= max(0, len(json.dumps(item, ensure_ascii=False)) - 1)
            if budget < 0:
                raise Diagnostic("E2007", "JSON 大小超過額度。", span)
            return item
        raise Diagnostic("E2002", f"無法將「{type_name(item)}」編碼為 JSON。", span)
    return rt.account(json.dumps(plain(value), ensure_ascii=False, allow_nan=False, separators=(",", ":")), span)


net("網址編碼", 1)(lambda rt, sp, x: rt.account(quote(require(rt, sp, x, "字串"), safe=""), sp))
net("網址解碼", 1)(lambda rt, sp, x: rt.account(unquote(require(rt, sp, x, "字串")), sp))


@net("拆網址", 1)
def split_url(rt, span, value):
    parts = urlsplit(require(rt, span, value, "字串"))
    return from_json(rt, span, dict(zip(("協定", "主機", "路徑", "查詢", "片段"), parts)))


@net("請求", (1, 3))
def request(rt, span, url, method="GET", body=None):
    if not rt.networking:
        raise Diagnostic("E3002", "HTTP 請求需要 --allow-net。", span)
    from urllib.request import HTTPRedirectHandler, Request, build_opener

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    require(rt, span, url, "字串")
    require(rt, span, method, "字串")
    if urlsplit(url).scheme not in ("http", "https") or method not in ("GET", "POST", "HEAD"):
        raise ValueError
    raw = require(rt, span, body, "字串").encode("utf-8") if body is not None else None
    if raw is not None and method != "POST":
        raise ValueError
    with build_opener(NoRedirect).open(Request(url, method=method, data=raw),
                                        timeout=max(0.05, min(2, rt.deadline - monotonic()))) as reply:
        result = reply.read(rt.limits.collection * 4 + 1)
    rt.tick(span)
    return rt.account(result.decode("utf-8"), span)


meme = module("抽象")
RANKS = ("夯", "頂級", "人上人", "NPC", "拉完了")


@meme("排名", 1)
def rank(rt, span, score):
    require(rt, span, score, "數值")
    return next(label for minimum, label in zip((90, 75, 60, 40, -math.inf), RANKS) if score >= minimum)


@meme("語錄", 0)
def quote_meme(rt, span):
    return generator(rt).choice(("能跑就行，跑不了就沉澱。", "這一塊直接給到夯。", "並非如此。", "擱這套娃呢？"))


@meme("生成", 1)
def meme_generate(rt, span, topic):
    return rt.account(f"{require(rt, span, topic, '字串')}這一塊，多少沾點。", span)


@meme("診斷風格", 1)
def style(rt, span, value):
    if value not in PERSONALITIES:
        raise ValueError
    rt.personality = value


json_library = module("JSON")
json_library("解析", 1)(decode)
json_library("編碼", 1)(encode)

url = module("URL")
url("解析", 1)(split_url)
url("編碼", 1)(MODULES["網路"]["網址編碼"].fn)
url("解碼", 1)(MODULES["網路"]["網址解碼"].fn)

encoding = module("編碼")


@encoding("Base64", 1)
def base64_encode(rt, span, item):
    import base64
    raw = require(rt, span, item, "字串").encode("utf-8")
    rt.check_growth(str, (len(raw)+2)//3*4, span)
    return rt.account(base64.b64encode(raw).decode("ascii"), span)


@encoding("解Base64", 1)
def base64_decode(rt, span, item):
    import base64
    raw = require(rt, span, item, "字串")
    return rt.account(base64.b64decode(raw, validate=True).decode("utf-8"), span)


@encoding("SHA256", 1)
def sha256(rt, span, item):
    import hashlib
    return rt.account(hashlib.sha256(require(rt, span, item, "字串").encode("utf-8")).hexdigest(), span)


statistics = module("統計")


def numeric_series(rt, span, items):
    values = collect(rt, span, items)
    if not values:
        raise Diagnostic("E2002", "統計需要至少一筆資料。", span)
    for value in values:
        check_type(value, "數值", span)
    return values


@statistics("平均", 1)
def mean(rt, span, items):
    from statistics import mean as compute
    return rt.account(compute(numeric_series(rt, span, items)), span)


@statistics("中位數", 1)
def median(rt, span, items):
    from statistics import median as compute
    return rt.account(compute(numeric_series(rt, span, items)), span)


@statistics("母體變異數", 1)
def variance(rt, span, items):
    from statistics import pvariance as compute
    return rt.account(compute(numeric_series(rt, span, items)), span)


@statistics("加總", 1)
def total(rt, span, items):
    from .ast import Node
    result = 0
    for value in numeric_series(rt, span, items):
        rt.tick(span)
        result = rt.binary("+", result, value, Node("加總", span))
    return result


matrix = module("矩陣")


def matrix_shape(rt, span, value):
    rows = require(rt, span, value, "陣列")
    if not rows or not all(isinstance(row, list) for row in rows):
        raise Diagnostic("E2002", "矩陣需要非空的二維陣列。", span)
    columns = len(rows[0])
    if not columns or not all(len(row) == columns for row in rows):
        raise Diagnostic("E2002", "矩陣的每列長度必須相同且非零。", span)
    for row in rows:
        for cell in row:
            rt.tick(span)
            check_type(cell, "數值", span)
    return len(rows), columns


@matrix("轉置", 1)
def transpose(rt, span, value):
    _, columns = matrix_shape(rt, span, value)
    rt.check_growth(list, columns, span)
    return rt.account([rt.account(list(column), span) for column in zip(*value)], span)


@matrix("相乘", 2)
def matmul(rt, span, a, b):
    from .ast import Node
    ar, ac = matrix_shape(rt, span, a)
    br, bc = matrix_shape(rt, span, b)
    if ac != br:
        raise Diagnostic("E2002", "左矩陣欄數必須等於右矩陣列數。", span)
    rt.check_growth(list, ar * bc, span)
    node = Node("乘", span)
    results = []
    for row in a:
        result = []
        for j in range(bc):
            value = 0
            for k in range(ac):
                rt.tick(span)
                item = rt.binary("*", row[k], b[k][j], node)
                value = rt.binary("+", value, item, node)
            result.append(value)
        results.append(rt.account(result, span))
    return rt.account(results, span)


csv_library = module("CSV")


@csv_library("解析", 1)
def csv_decode(rt, span, value):
    import csv
    from io import StringIO
    text = require(rt, span, value, "字串")
    output = []
    try:
        for row in csv.reader(StringIO(text, newline=""), strict=True):
            rt.tick(span)
            rt.size_guard(len(output)+1, span)
            output.append(rt.account([rt.account(field, span) for field in row], span))
    except csv.Error:
        raise Diagnostic("E2002", "CSV 欄位引號或分隔格式無效。", span) from None
    return rt.account(output, span)


path_library = module("路徑")


@path_library("組合", (1,50))
def posix_path(rt, span, *parts):
    from pathlib import PurePosixPath
    strings = [require(rt, span, item, "字串") for item in parts]
    rt.check_growth(str, sum(len(item)+1 for item in strings), span)
    return rt.account(str(PurePosixPath(*strings)), span)


testing = module("測試")


@testing("相同", 2)
def assert_equal(rt, span, a, b):
    if not equal(a,b,tick=lambda:rt.tick(span)):
        raise Diagnostic("E2010", "預期值與實際值不同。", span)


@meme("詞彙", 1)
def vocabulary(rt, span, category):
    from .memes import WORDS
    name = require(rt, span, category, "字串")
    if name not in WORDS:
        raise Diagnostic("E2002", f"找不到詞彙分類「{name}」。", span)
    return rt.account(list(WORDS[name]), span)

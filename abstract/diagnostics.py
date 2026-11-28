from dataclasses import asdict, dataclass


@dataclass(frozen=True, slots=True)
class Span:
    file: str
    line: int
    column: int
    end_line: int
    end_column: int
    start: int
    end: int

    def through(self, other):
        return Span(self.file, self.line, self.column, other.end_line,
                    other.end_column, self.start, other.end)


PERSONALITIES = ("正經", "文言", "抽象", "紅溫")
HEADLINES = {
    "E1001": ("語法錯誤", "句法有闕", "何意味？", "何意味？解析器已經拉完了。"),
    "E1002": ("詞法錯誤", "字有未識", "這字多少沾點。", "這記號，到底要怎麼讀？"),
    "E2001": ("名稱未定義", "其名未立", "無中生有。", "純純無中生有。"),
    "E2002": ("型別或值無效", "其類不合", "並非同一型別。", "這型別硬湊，多少沾點。"),
    "E2003": ("除以零", "零不可為除數", "逆天。", "除數都歸零了還除？"),
    "E2004": ("遞迴超限", "層疊過深", "擱這套娃呢。", "套娃套到棧都紅溫了。"),
    "E2005": ("執行超限", "行程逾限", "繃不住了。", "執行額度用完了。"),
    "E2006": ("常數不可重新賦值", "既定不可易", "並非能改。", "焊死了。真焊死了。"),
    "E2007": ("資源超限", "所耗逾限", "爆了。", "額度已經爆了。"),
    "E2008": ("作用域或控制流程錯誤", "其位不當", "這活整錯地方了。", "上下文都錯了還硬整？"),
    "E2009": ("未處理的例外", "有所擲而無捕", "拉完了。", "這鍋最後還是沒人接。"),
    "E2010": ("斷言失敗", "驗而弗合", "驗牌失敗。", "牌翻開了，純純不合。"),
    "E3001": ("模組無法載入", "所引未得", "人沒搖到。", "人沒搖到，先看看名單。"),
    "E4001": ("後端不支援此功能", "此後端未備", "這段還沒接上。", "後端尚未支援。"),
    "E3002": ("權限不足", "未獲其許", "權限沒給到。", "沒給權限，這路走不通。"),
}
SUGGESTIONS = {
    "E4001": "改用直譯器，或查閱各後端支援表。",
    "E1001": "依預期記號檢查此處，以及上一行的區塊結尾。",
    "E1002": "檢查引號、跳脫序列及標點。",
    "E2001": "檢查拼字，並確認名稱已在可見作用域宣告。",
    "E2002": "檢查運算元、參數或索引的型別與範圍。",
    "E2003": "在運算前確認除數不為零。",
    "E2004": "確認遞迴會到達終止條件，或改用迴圈。",
    "E2005": "檢查迴圈終止條件，或調整步數與時間額度。",
    "E2006": "需要改變綁定時，使用變數宣告。",
    "E2007": "縮小輸入、集合或輸出。",
    "E2008": "檢查所在區塊中的宣告及控制流程。",
    "E2009": "在適當的嘗試區塊捕捉例外。",
    "E2010": "檢查斷言條件及其輸入。",
    "E3001": "檢查模組名稱、專案路徑及鎖定檔。",
    "E3002": "確認執行者已明確開放所需權限。",
}


class Diagnostic(Exception):
    def __init__(self, code, message, span, *, expected=None, actual=None, suggestion=None):
        super().__init__(message)
        self.code, self.message, self.span = code, message, span
        self.expected, self.actual = expected, actual
        self.suggestion = suggestion or SUGGESTIONS.get(code)
        self.stack = []

    def record(self, personality="正經"):
        return {
            "code": self.code, "title": HEADLINES[self.code][PERSONALITIES.index(personality)],
            "message": self.message, "span": asdict(self.span), "expected": self.expected,
            "actual": self.actual, "suggestion": self.suggestion, "stack": self.stack,
        }

    def render(self, sources, personality="正經"):
        info = self.record(personality)
        span = self.span
        lines = sources.get(span.file, "").split("\n")
        result = [f"[{self.code}] {info['title']}", f"{span.file}:{span.line}:{span.column}", self.message]
        if 0 < span.line <= len(lines):
            line = lines[span.line - 1]
            import unicodedata
            def width(value):
                return sum(4 if char == "\t" else 2 if unicodedata.east_asian_width(char) in "WF" else
                           0 if unicodedata.combining(char) else 1 for char in value)
            start = span.column - 1
            end = span.end_column - 1 if span.end_line == span.line else len(line)
            result += [line.replace("\t", "    "), " " * width(line[:start]) + "^" * max(1, width(line[start:end]))]
        if self.expected is not None:
            result.append(f"預期 {self.expected}，實際 {self.actual}。")
        if self.suggestion:
            result.append(f"建議：{self.suggestion}")
        for frame in reversed(self.stack):
            where = frame["span"]
            result.append(f"  於 {frame['name']}（{where['file']}:{where['line']}:{where['column']}）")
        return "\n".join(result)

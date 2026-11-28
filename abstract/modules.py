from pathlib import Path

from .diagnostics import Diagnostic

EXTENSIONS = (".抽", ".abs")


def valid_module(name):
    return bool(name) and len(name) <= 120 and all(part.isidentifier() or (
        bool(part) and all(x.isalnum() or x in "-_" for x in part)) for part in name.split("/"))


def disk_modules(root, use_packages=True):
    root = Path(root).resolve()
    def load(name, current, span):
        if not valid_module(name):
            raise Diagnostic("E3001", "模組名稱須為專案內的相對名稱。", span)
        options = [root / (name + ext) for ext in EXTENSIONS]
        def read(option):
            path = option.resolve()
            if not path.is_relative_to(root) or not path.is_file():
                return None
            try:
                if path.stat().st_size > 1_048_576:
                    raise Diagnostic("E2007", "模組檔案超過大小額度。", span)
                return str(path), path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                raise Diagnostic("E3001", f"無法讀取模組「{name}」。", span) from None

        for option in options:
            entry = read(option)
            if entry:
                return entry
        if use_packages and "/" not in name and (root / "哈基包.lock").is_file():
            from .packages import PackageError, installed_entry
            try:
                path = installed_entry(root, name)
            except PackageError as exc:
                raise Diagnostic("E3001", str(exc), span) from None
            if path:
                return read(path)
        return None
    return load

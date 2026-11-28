"""以 AST 驗證的語法遷移。"""

from difflib import unified_diff
from pathlib import Path
from tempfile import NamedTemporaryFile

from .dialects import project_syntax, syntax
from .formatter import convert
from .modules import EXTENSIONS


def sources(root):
    if root.is_file() and not root.is_symlink() and root.suffix in EXTENSIONS:
        return [root]
    if not root.is_dir() or root.is_symlink():
        raise ValueError("請指定 .抽、.abs 或專案目錄。")
    return sorted(path for path in root.rglob("*") if path.suffix in EXTENSIONS
                  and path.is_file() and not path.is_symlink()
                  and not any(part.startswith(".") or part in {"node_modules", "build", "dist"}
                              for part in path.relative_to(root).parts[:-1]))


def migrate(root: Path, previous: str, target: str, write: bool = False):
    changes, staged = [], []
    target_syntax = syntax(target)
    for path in sources(root):
        if path.stat().st_size > 1_048_576:
            raise ValueError(f"來源檔案過大「{path}」。")
        before = path.read_bytes()
        source = before.decode("utf-8")
        result = convert(source, "抽象" if target == "0.2" else "抽象 1.0", str(path),
                         source_syntax=project_syntax(path, previous), target_syntax=target_syntax)
        after = result.encode("utf-8")
        if after == before:
            continue
        diff = unified_diff(source.splitlines(keepends=True), result.splitlines(keepends=True),
                            fromfile=str(path) + f"（{previous}）", tofile=str(path) + f"（{target}）")
        backup = path.with_name(path.name + f".v{previous}.bak")
        changes.append({"file": str(path), "diff": "".join(diff), "backup": str(backup) if write else None})
        staged.append((path, backup, before, after))

    if write:
        for path, backup, before, _ in staged:
            if path.read_bytes() != before:
                raise ValueError(f"遷移期間來源已變更「{path}」。")
            if backup.exists() or backup.is_symlink():
                raise ValueError(f"已有備份「{backup}」。")
        for path, backup, before, after in staged:
            with backup.open("xb") as file:
                file.write(before)
            with NamedTemporaryFile(dir=path.parent, delete=False) as file:
                file.write(after)
                temporary = Path(file.name)
            try:
                temporary.chmod(path.stat().st_mode & 0o777)
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
    return changes

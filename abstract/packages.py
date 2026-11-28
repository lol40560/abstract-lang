"""哈基包。僅解決明確提供的本機套件，鎖定檔是唯一啟用索引。"""
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

MANIFEST = "哈基包.json"
LOCK = "哈基包.lock"
STORE = ".哈基包"
VERSION = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


class PackageError(ValueError):
    pass


def read_json(path):
    try:
        if path.stat().st_size > 262_144:
            raise ValueError
        result = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(result, dict):
            raise ValueError
        return result
    except (OSError, ValueError):
        raise PackageError(f"無法讀取有效的「{path.name}」。") from None


def write_json(path, value):
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as file:
        temp = Path(file.name)
        json.dump(value, file, ensure_ascii=False, indent=2, sort_keys=True)
        file.write("\n")
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def valid_name(name):
    return isinstance(name, str) and name.isidentifier() and len(name) <= 60


def manifest(directory):
    data = read_json(directory / MANIFEST)
    name, version, entry = (data.get(key) for key in ("名稱", "版本", "入口"))
    dependencies = data.get("依賴", {})
    if not valid_name(name) or not isinstance(version, str) or not VERSION.fullmatch(version):
        raise PackageError("套件必須有合法識別字名稱，以及 x.y.z 版本。")
    if not isinstance(entry, str) or Path(entry).suffix not in (".抽", ".abs"):
        raise PackageError("入口須指向 .抽 或 .abs 檔案。")
    if not isinstance(dependencies, dict) or any(
        not valid_name(k) or not isinstance(v, dict) or
        not isinstance(v.get("版本"), str) or not VERSION.fullmatch(v["版本"]) or
        ("路徑" in v and (not isinstance(v["路徑"], str) or not v["路徑"])) for k, v in dependencies.items()
    ):
        raise PackageError("依賴須包含套件名稱與確切版本，可選填本機路徑。")
    return data


def contents(directory, entry):
    result = {}
    total = 0
    for source in sorted(directory.rglob("*")):
        relative = source.relative_to(directory)
        if any(part.startswith(".") or part in ("node_modules", "dist", "__pycache__") for part in relative.parts):
            continue
        if source.is_symlink() or not source.is_file() or (
            source.name != MANIFEST and source.suffix not in (".抽", ".abs")
        ):
            continue
        if len(result) >= 200 or source.stat().st_size > 1_048_576:
            raise PackageError("套件內容超過 200 檔或單檔 1 MiB。")
        raw = source.read_bytes()
        total += len(raw)
        if total > 4_194_304:
            raise PackageError("套件內容超過 4 MiB。")
        result[relative.as_posix()] = raw
    if entry not in result:
        raise PackageError(f"套件入口「{entry}」不存在或不在套件目錄內。")
    return result


def digest(files):
    check = hashlib.sha256()
    for name, raw in sorted(files.items()):
        key = name.encode("utf-8")
        check.update(len(key).to_bytes(8, "big") + key)
        check.update(len(raw).to_bytes(8, "big") + raw)
    return check.hexdigest()


def read_lock(root):
    location = root / LOCK
    if not location.exists():
        return {"格式": 1, "直接依賴": [], "套件": {}}
    data = read_json(location)
    if data.get("格式") != 1 or not isinstance(data.get("套件"), dict) or not isinstance(data.get("直接依賴"), list):
        raise PackageError("鎖定檔格式無效。")
    return data


def init(root):
    target = root / MANIFEST
    try:
        with target.open("x", encoding="utf-8") as file:
            name = root.name if valid_name(root.name) else "新套件"
            json.dump({"名稱": name, "版本": "0.1.0", "入口": "main.抽", "依賴": {}},
                      file, ensure_ascii=False, indent=2)
            file.write("\n")
    except FileExistsError:
        raise PackageError("這裡已有哈基包清單。") from None


def store_entry(root, name, record):
    root = root.resolve()
    if not isinstance(record, dict) or not valid_name(name):
        raise PackageError("鎖定檔套件記錄無效。")
    expected, entry = record.get("SHA256"), record.get("入口")
    if not isinstance(expected, str) or not re.fullmatch("[0-9a-f]{64}", expected) or not isinstance(entry, str):
        raise PackageError("鎖定檔套件記錄無效。")
    directory = root / STORE / expected
    if directory.is_symlink() or not directory.resolve().is_relative_to(root):
        raise PackageError("套件存放位置不在專案內。")
    if digest(contents(directory, entry)) != expected:
        raise PackageError(f"套件「{name}」的 SHA-256 驗證失敗。")
    return directory / entry


def installed_entry(root, name):
    record = read_lock(root)["套件"].get(name)
    return store_entry(root, name, record) if record is not None else None


def install(root, argument, registry=None):
    lock = read_lock(root)
    if registry:
        name_part, separator, version = argument.partition("@")
        requested = registry.resolve(name_part, version or None)
    else:
        requested = Path(argument)
    if not requested.is_absolute():
        requested = root / requested
    if not requested.is_dir():
        if (root / MANIFEST).is_file() and argument in (deps := manifest(root).get("依賴", {})):
            if "路徑" not in deps[argument]:
                raise PackageError(f"套件「{argument}」需要 --registry 指定來源。")
            requested = root / deps[argument]["路徑"]
            version = deps[argument]["版本"]
        else:
            import sys
            local = root / "packages" / argument
            bundled = Path(sys.base_prefix) / "share" / "abstract-lang" / "packages" / argument
            requested = local if local.is_dir() else bundled
            version = None
    else:
        version = None
    incoming, pending, visiting = {}, {}, set()

    def solve(directory, expected_name=None, expected_version=None):
        directory = directory.resolve()
        info = manifest(directory)
        name, version, entry = (info[key] for key in ("名稱", "版本", "入口"))
        if expected_name and expected_name != name or expected_version and expected_version != version:
            raise PackageError(f"套件「{name}」的名稱或版本與依賴宣告不符。")
        if name in visiting:
            raise PackageError(f"循環依賴「{name}」。")
        if len(visiting) >= 50:
            raise PackageError("套件依賴巢狀深度超過 50。")
        payload = contents(directory, entry)
        deps = info.get("依賴", {})
        record = {"版本": version, "入口": entry, "SHA256": digest(payload), "依賴": sorted(deps)}
        previous = incoming.get(name) or lock["套件"].get(name)
        if previous and previous != record:
            raise PackageError(f"套件「{name}」出現版本或內容衝突。")
        if name in incoming:
            return name
        visiting.add(name)
        for dep, spec in sorted(deps.items()):
            if registry and "路徑" not in spec:
                dependency = registry.resolve(dep, spec["版本"])
            elif "路徑" in spec and not registry:
                dependency = directory / spec["路徑"]
            else:
                raise PackageError(f"套件「{dep}」缺少相符的依賴來源。")
            solve(dependency, dep, spec["版本"])
        visiting.remove(name)
        incoming[name], pending[record["SHA256"]] = record, payload
        return name

    name = solve(requested, argument if valid_name(argument) and requested.name != argument else None, version)
    storage = root / STORE
    if storage.is_symlink():
        raise PackageError("套件存放目錄不得是符號連結。")
    storage.mkdir(exist_ok=True)
    for sha, payload in pending.items():
        destination = storage / sha
        if destination.is_symlink():
            raise PackageError("套件存放位置不得是符號連結。")
        if not destination.exists():
            with tempfile.TemporaryDirectory(dir=storage) as folder:
                stage = Path(folder) / "套件"
                stage.mkdir()
                for filename, raw in payload.items():
                    path = stage / filename
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(raw)
                try:
                    stage.rename(destination)
                except OSError:
                    if not destination.is_dir() or destination.is_symlink():
                        raise
    for key, record in incoming.items():
        store_entry(root, key, record)
    lock["套件"].update(incoming)
    if registry:
        sources = lock.setdefault("來源", {})
        sources.update({key: str(registry.root) for key in incoming})
    lock["直接依賴"] = sorted(set(lock["直接依賴"]) | {name})
    write_json(root / LOCK, lock)
    return name


def remove(root, name):
    lock = read_lock(root)
    if name not in lock["直接依賴"]:
        raise PackageError(f"「{name}」不是直接依賴。")
    lock["直接依賴"].remove(name)
    reachable = set()
    remaining = list(lock["直接依賴"])
    while remaining:
        next_name = remaining.pop()
        if next_name not in reachable:
            reachable.add(next_name)
            remaining.extend(lock["套件"][next_name]["依賴"])
    lock["套件"] = {k: v for k, v in lock["套件"].items() if k in reachable}
    if "來源" in lock:
        lock["來源"] = {k:v for k,v in lock["來源"].items() if k in reachable}
    write_json(root / LOCK, lock)


def verify(root):
    entries = read_lock(root)["套件"]
    for name, record in entries.items():
        store_entry(root, name, record)
    return entries

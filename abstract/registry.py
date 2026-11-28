"""本機受控套件倉庫。只接收資料與抽象來源。"""

from hashlib import sha256
from hmac import compare_digest
from pathlib import Path
from tempfile import TemporaryDirectory

from .packages import PackageError, VERSION, contents, digest, manifest, read_json, valid_name, write_json


class Registry:
    def __init__(self, directory):
        self.root = Path(directory).resolve()
        self.catalog = self.root / "versions"
        self.auth = self.root / "發行憑證.json"

    @staticmethod
    def credential(token):
        if not isinstance(token, str) or not 24 <= len(token) <= 1024:
            raise PackageError("請用 ABSTRACT_PUBLISH_TOKEN 提供至少 24 字的發行憑證。")
        return sha256(token.encode()).hexdigest()

    def init(self, token):
        token_digest = self.credential(token)
        self.root.mkdir(parents=True, exist_ok=True)
        if self.catalog.is_symlink():
            raise PackageError("套件倉庫不能使用符號連結目錄。")
        self.catalog.mkdir(exist_ok=True)
        try:
            import json
            import os
            fd = os.open(self.auth, os.O_EXCL | os.O_CREAT | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                json.dump({"SHA256":token_digest},file)
        except FileExistsError:
            raise PackageError("此套件倉庫已有發行憑證。") from None

    def publish(self, folder, token):
        token_digest = self.credential(token)
        expected = read_json(self.auth).get("SHA256","")
        if not isinstance(expected,str) or not compare_digest(token_digest, expected):
            raise PackageError("發行憑證無效。")
        folder = Path(folder).resolve()
        info = manifest(folder)
        name, version, entry = info["名稱"],info["版本"],info["入口"]
        if len(version) > 32 or any("路徑" in spec for spec in info.get("依賴",{}).values()):
            raise PackageError("倉庫套件必須用版本引用倉庫依賴，清單內不可有主機路徑。")
        for dependency, spec in info.get("依賴",{}).items():
            self.resolve(dependency,spec["版本"])
        payload = contents(folder,entry)
        checksum = digest(payload)
        package = self.catalog / name
        if self.catalog.is_symlink() or package.is_symlink():
            raise PackageError("套件倉庫不能使用符號連結目錄。")
        package.mkdir(exist_ok=True)
        target = package / version
        if target.exists() or target.is_symlink():
            raise PackageError(f"「{name}@{version}」已發行，內容不可覆寫。")
        with TemporaryDirectory(dir=package) as tmp:
            stage = Path(tmp) / "edition"
            stage.mkdir()
            for path, data in payload.items():
                relative = Path(path)
                if relative.is_absolute() or ".." in relative.parts or "\\" in path:
                    raise PackageError("套件內容有不合法的路徑。")
                destination = stage / relative
                destination.parent.mkdir(parents=True,exist_ok=True)
                destination.write_bytes(data)
            write_json(stage / "完整性.json", {"SHA256":checksum,"名稱":name,"版本":version})
            try:
                stage.rename(target)
            except OSError:
                raise PackageError("發行寫入失敗，請確認版本未被佔用。") from None
        return {"名稱":name,"版本":version,"SHA256":checksum}

    def versions(self, name):
        directory = self.catalog / name
        if self.catalog.is_symlink() or directory.is_symlink() or not directory.is_dir():
            return []
        return sorted((path.name for path in directory.iterdir() if not path.is_symlink()
                       and path.is_dir() and len(path.name)<=32 and VERSION.fullmatch(path.name)),
                      key=lambda v:tuple(map(int,v.split("."))), reverse=True)

    def search(self, query=""):
        if not self.catalog.is_dir() or self.catalog.is_symlink():
            raise PackageError("找不到本機套件倉庫。")
        return [{"名稱":path.name,"版本":self.versions(path.name)}
                for path in sorted(self.catalog.iterdir())
                if valid_name(path.name) and query.casefold() in path.name.casefold() and not path.is_symlink()]

    def resolve(self,name,version=None):
        if not valid_name(name):
            raise PackageError("倉庫套件名稱無效。")
        versions = self.versions(name)
        version = version or (versions[0] if versions else None)
        if version not in versions:
            raise PackageError(f"倉庫找不到「{name}@{version or '任何版本'}」。")
        path = self.catalog / name / version
        info = manifest(path)
        metadata = read_json(path / "完整性.json")
        if info["名稱"]!=name or info["版本"]!=version or digest(contents(path,info["入口"])) != metadata.get("SHA256"):
            raise PackageError(f"「{name}@{version}」完整性驗證失敗。")
        return path

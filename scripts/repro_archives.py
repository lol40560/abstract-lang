"""正規化發行容器的成員順序、權限與時間。"""
import gzip
import os
from pathlib import Path
import shutil
import sys
import tarfile
from tempfile import NamedTemporaryFile
import zipfile


def normalize(path):
    with NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        dest = Path(tmp.name)
    try:
        if path.suffix in (".zip",".vsix",".whl"):
            with zipfile.ZipFile(path) as source, zipfile.ZipFile(dest,"w",zipfile.ZIP_DEFLATED,compresslevel=7) as out:
                for entry in sorted(source.infolist(), key=lambda item:item.filename):
                    info = zipfile.ZipInfo(entry.filename,(2020,1,1,0,0,0))
                    info.create_system = 3
                    # 維持可執行檔權限及資料夾旗標。
                    info.external_attr = ((0o40755 if entry.is_dir() else
                                           0o100755 if entry.external_attr >> 16 & 0o111 else 0o100644) << 16)
                    if entry.is_dir():
                        info.external_attr |= 0x10
                    out.writestr(info,source.read(entry),compress_type=zipfile.ZIP_DEFLATED,compresslevel=7)
        else:
            with tarfile.open(path,"r:gz") as source, dest.open("wb") as stream, gzip.GzipFile(
                 fileobj=stream,filename="",mode="wb",mtime=0) as compressed, tarfile.open(fileobj=compressed,mode="w") as out:
                for entry in sorted(source.getmembers(),key=lambda item:item.name):
                    entry.mtime=0
                    entry.uid=entry.gid=0
                    entry.uname=entry.gname=""
                    entry.mode=0o755 if entry.isdir() or entry.mode & 0o111 else 0o644
                    entry.pax_headers={key:value for key,value in entry.pax_headers.items()
                                       if key not in {"mtime","atime","ctime","uid","gid","uname","gname"}}
                    out.addfile(entry,source.extractfile(entry) if entry.isfile() else None)
        os.chmod(dest,0o644)
        shutil.move(dest,path)
    finally:
        dest.unlink(missing_ok=True)


if __name__=="__main__":
    for name in sys.argv[1:]:
        normalize(Path(name))

"""產生可離線交付的 0.3.0 原始碼和網站 ZIP、雜湊清單。"""

from hashlib import sha256
from pathlib import Path
import shutil
import sys
import zipfile
from repro_archives import normalize

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.3.0"
EXCLUDED = {".git", ".venv", "node_modules", "dist", "build", "artifacts", "__pycache__", ".哈基包"}
files = [ROOT / "dist" / f"abstract_lang-{VERSION}{ending}"
         for ending in ("-py3-none-any.whl", ".tar.gz")]
files += [ROOT / "playground" / "artifacts" / f"abstract-lang-{VERSION}.vsix"]


def create(output):
    output.mkdir(parents=True, exist_ok=True)
    for file in files:
        shutil.copy2(file, output/file.name)
    with zipfile.ZipFile(output/f"abstract-lang-{VERSION}-source.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=7) as archive:
        def visit(directory):
            for item in sorted(directory.iterdir()):
                if (item.name in EXCLUDED or item.name.endswith((".egg-info",".pyc",".bak")) or item.is_symlink()
                        or item==output or item.name==".DS_Store"):
                    continue
                if item.is_dir():
                    visit(item)
                else:
                    archive.write(item, Path("abstract-lang")/item.relative_to(ROOT))
        visit(ROOT)
        for path in (files[0],files[-1]):
            archive.write(path, Path("abstract-lang/playground/artifacts")/path.name)
    with zipfile.ZipFile(output/f"abstract-lang-{VERSION}-website.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=7) as archive:
        website=ROOT/"website"/"dist"
        for path in sorted(website.rglob("*")):
            if path.is_file() and not path.is_symlink():
                archive.write(path, Path("抽象網站")/path.relative_to(website))
    names = [f"abstract-lang-{VERSION}-source.zip",f"abstract-lang-{VERSION}-website.zip",*(p.name for p in files)]
    for name in names:
        normalize(output/name)
    (output/"SHA256SUMS.txt").write_text("".join(
        sha256((output/name).read_bytes()).hexdigest()+"  "+name+"\n" for name in names),encoding="utf-8")


if __name__=="__main__":
    create(Path(sys.argv[1]).resolve() if len(sys.argv)>1 else ROOT/"dist"/"release")

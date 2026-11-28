#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
SOURCE_DATE_EPOCH=1577836800
export SOURCE_DATE_EPOCH
mkdir -p playground/artifacts
uv build
cp dist/abstract_lang-0.3.0-py3-none-any.whl playground/artifacts/
(
  cd vscode-extension
  npm ci
  npm run package -- --out ../playground/artifacts/abstract-lang-0.3.0.vsix
)
python3 scripts/repro_archives.py playground/artifacts/abstract-lang-0.3.0.vsix playground/artifacts/abstract_lang-0.3.0-py3-none-any.whl
(
  cd website
  npm ci
  npm run build
)
python3 scripts/check_licenses.py
if [ "$#" -gt 0 ]; then
  python3 scripts/release_bundle.py "$1"
else
  python3 scripts/release_bundle.py
fi

#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
mkdir -p playground/artifacts
uv build
cp dist/abstract_lang-0.2.0-py3-none-any.whl playground/artifacts/
(
  cd vscode-extension
  npm ci
  npm run package -- --out ../playground/artifacts/abstract-lang-0.2.0.vsix
)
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

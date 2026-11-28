#!/bin/sh
set -eu
workspace="${1-}"
if [ -n "$workspace" ]; then workspace="$(cd "$workspace" && pwd)"; fi
cd "$(dirname "$0")/.."
if [ -z "$workspace" ]; then workspace="$(pwd)/examples"; fi
test -f playground/artifacts/abstract-lang-0.2.0.vsix || {
  printf '%s\n' '請先執行 scripts/release.sh 以建立發行檔。' >&2
  exit 2
}
docker build -f playground/Dockerfile -t abstract-lab:0.2.0 .
printf '%s\n' '抽象實驗室：http://127.0.0.1:3000/?folder=/home/workspace'
docker run --rm --init -p 127.0.0.1:3000:3000 \
  --mount "type=bind,source=$workspace,target=/home/workspace" \
  --mount type=volume,source=abstract-lab-profile,target=/home/abstract-profile abstract-lab:0.2.0

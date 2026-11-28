import json
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from abstract.dialects import DEPRECATED, LEGACY_REGISTRY, REGISTRY, WORD_OPERATORS, keywords

extension = root / "vscode-extension"
assets = extension / "dist" / "assets"
with ZipFile(assets / "abstract.zip", "w", ZIP_DEFLATED) as archive:
    for file in sorted((root / "abstract").glob("*.py")):
        archive.write(file, file.relative_to(root))
preferred_keywords = keywords()
REGISTRY = {key: tuple(dict.fromkeys((*words, *LEGACY_REGISTRY.get(key, ())))) for key, words in REGISTRY.items()}
REGISTRY["PRINT"] += ("發言",)
bundle = {
    "keywords": preferred_keywords,
    "deprecated": DEPRECATED,
    "docs": {path.name: path.read_text(encoding="utf-8") for path in sorted((root / "docs").glob("*.md"))},
    "examples": {path.name: path.read_text(encoding="utf-8") for path in sorted((root / "examples").glob("*.抽"))
                 if ".test." not in path.name},
}
os_example = root / "virtual-os" / "shell.抽"
if os_example.is_file():
    bundle["examples"]["抽象 OS.抽"] = os_example.read_text(encoding="utf-8")
for name in ("LANGUAGE_SPEC.md", "ARCHITECTURE.md", "SECURITY.md"):
    path = root / name
    if path.is_file():
        bundle["docs"][name] = path.read_text(encoding="utf-8")
(extension / "dist" / "content.json").write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")

import re

def pattern(words, scope):
    return {"name": scope, "match": r"(?<![\p{L}\p{N}\p{M}_])(?:" + "|".join(
        re.escape(word) for word in sorted(words, key=len, reverse=True)
    ) + r")(?![\p{L}\p{N}\p{M}_])"}

kinds = {
    "storage.type.abstract": ("VAR", "CONST", "FN", "STRUCT"),
    "constant.language.abstract": ("TRUE", "FALSE", "NULL"),
    "support.function.abstract": ("PRINT", "INPUT", "ASSERT", "SET"),
}
grouped = {kind for kinds in kinds.values() for kind in kinds}
rules = [
    {"name": "comment.line.abstract", "match": r"(?:#|//).*$"},
    {"name": "variable.other.abstract", "match": chr(96) + r"[^" + chr(96) + r"]+" + chr(96)},
    {"name": "constant.numeric.abstract", "match": r"(?<![\p{L}\p{N}_])[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?"},
]
for start, end in (('"', '"'), ("'", "'"), ("「", "」"), ("『", "』")):
    rules.append({"name": "string.quoted.abstract", "begin": re.escape(start), "end": re.escape(end) + "|$",
                  "patterns": [{"name": "constant.character.escape.abstract", "match": r"\\."},
                               {"name": "meta.interpolation.abstract", "begin": r"\$\{", "end": r"\}",
                                "patterns": [{"include": "$self"}]}]})
for scope, names in kinds.items():
    rules.append(pattern([stem for kind in names for stem in REGISTRY[kind]], scope))
rules.append(pattern([stem for kind in REGISTRY if kind not in grouped for stem in REGISTRY[kind]], "keyword.control.abstract"))
rules.append(pattern(WORD_OPERATORS, "keyword.operator.abstract"))
grammar = {"scopeName": "source.abstract", "name": "抽象", "patterns": rules}
(extension / "syntaxes" / "abstract.tmLanguage.json").write_text(
    json.dumps(grammar, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

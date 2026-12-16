#!/usr/bin/env python3
"""Regenerate tests/conformance/spec_examples.json from docs/specification.md
and the example files of docs/conformance/.

Run from the project root:
    python3 scripts/build_conformance.py           # regenerate
    python3 scripts/build_conformance.py --verify  # exit 1 if stale

Format: local_docs/conformance/format.md section 5. The file is language-neutral:
an implementation in any language reads it, runs each entry and compares the
result with `expected` (all defaults filled in). `optional_keys` lists the keys
of `expected` that an implementation may leave out of its conformance claim
(`lint`, format.md F-3). `packaged_config` is the packaged config, the config of
every entry whose `config` is null (decision conformance-triage-2, T-16); an
entry's own `config` is merged with it as S11 describes.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from conformance_reader import SpecFormatError, read_all, read_folder  # noqa: E402

ROOT = Path(__file__).parent.parent
SPEC = ROOT / "docs" / "specification.md"
FOLDER = ROOT / "docs" / "conformance"
OUT = ROOT / "tests" / "conformance" / "spec_examples.json"
PACKAGED_CONFIG = ROOT / "prosedag" / "parsers" / "graph_config.json"

FORMAT_VERSION = 3
OPTIONAL_KEYS = ["lint"]


def build(spec_text: str | None = None, folder_files: dict[str, str] | None = None) -> str:
    """The conformance file's text, built from the spec and the folder's files
    (or from `spec_text` and `folder_files`: name to text)."""
    if spec_text is None:
        spec_text = SPEC.read_text(encoding="utf-8")
    if folder_files is None:
        folder_files = read_folder(FOLDER)
    examples = read_all(spec_text, folder_files)
    payload = {
        "format_version": FORMAT_VERSION,
        "optional_keys": OPTIONAL_KEYS,
        "packaged_config": json.loads(PACKAGED_CONFIG.read_text(encoding="utf-8")),
        "examples": [
            {
                "id": ex.id,
                "rule": ex.rule,
                "source": ex.source,
                "line": ex.line,
                "files": ex.files,
                "config": ex.config,
                "expected": ex.expected,
            }
            for ex in examples
        ],
    }
    return json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    verify = "--verify" in argv
    try:
        text = build()
    except SpecFormatError as e:
        print(str(e), file=sys.stderr)
        return 1
    if verify:
        current = OUT.read_text(encoding="utf-8") if OUT.exists() else None
        if current != text:
            print(
                "tests/conformance/spec_examples.json is stale - run: "
                "python3 scripts/build_conformance.py",
                file=sys.stderr,
            )
            return 1
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

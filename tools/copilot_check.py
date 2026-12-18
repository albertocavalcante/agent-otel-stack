#!/usr/bin/env python3
"""Fail if a documented Copilot setting has drifted from the installed build.

Run by `just copilot-check`.

Every other gate in this repo checks structure: links resolve, paths exist, YAML
binds to a datasource. None of them checks whether a documented CLAIM is true,
and on 2026-09-21 three were not. The settings table listed five of eleven keys.
The headers setting was documented as not existing. Both were readable on disk
the whole time, because
Copilot ships built into VS Code rather than as a marketplace extension — so a
gate can simply look.

Not finding VS Code is not a failure: on a machine without it this warns and
passes. That is also why this gate is NOT in `just check` — a gate whose result
depends on what happens to be installed would spend most of its life reporting
✓ having verified nothing, which is the exact failure this repository documents.
Run it deliberately, like `just pins`.
"""

import json
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TypeGuard

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))

import copilot
import report

GATE = "copilot-check"
PREFIX = "github.copilot.chat.otel."
DOC = "docs/02-copilot.md"
ENV = "otel/env/copilot-vscode.env"
TABLE_ANCHOR = "keys, prefix `github.copilot.chat.otel.`"

# The doc table abbreviates types; the manifest uses JSON Schema names.
TYPE_ALIASES = {"bool": "boolean", "int": "integer"}

NUMBER_WORDS = {
    1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven",
    8: "eight", 9: "nine", 10: "ten", 11: "eleven", 12: "twelve", 13: "thirteen",
    14: "fourteen", 15: "fifteen",
}  # fmt: skip


def literal(raw: str, *, decode: Callable[[str], object] = json.loads) -> object:
    """Parse a documented table cell into the value the manifest would hold."""
    raw = raw.strip().strip("`").strip()
    try:
        return decode(raw)
    except ValueError:
        return raw


def same(a: object, b: object) -> bool:
    """Compare by serialisation, not by ==.

    Python holds 0 == False == 0.0, so a documented default of 0 would match a
    build that actually ships false. For maxAttributeSizeChars that is the
    difference between "truncation disabled" and a boolean.
    """
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


Settings = dict[str, dict[str, object]]
Table = dict[str, tuple[str, str]]


def is_array(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def is_record(value: object) -> TypeGuard[dict[object, object]]:
    return isinstance(value, dict)


def record(value: object) -> dict[str, object]:
    if not is_record(value):
        raise ValueError("expected a manifest object")
    result: dict[str, object] = {}
    for name, item in value.items():
        if not isinstance(name, str):
            raise ValueError("invalid manifest key")
        result[name] = item
    return result


def matches_type(label: str, kind: object) -> bool:
    """A JSON Schema type array lists alternatives in arbitrary order."""
    expected = {TYPE_ALIASES.get(t, t) for t in label.split(" or ")}
    if isinstance(kind, str):
        return expected == {kind}
    if not is_array(kind):
        return False
    actual: set[str] = set()
    for item in kind:
        if not isinstance(item, str) or item in actual:
            return False
        actual.add(item)
    return expected == actual


def real_settings(
    manifest: Path, *, decode: Callable[[str], object] = json.loads
) -> tuple[Settings, str]:
    """Every PREFIX key the installed build declares, plus its version."""
    doc = record(decode(manifest.read_text(encoding="utf-8")))

    section = record(doc.get("contributes", {})).get("configuration", [])
    blocks = section if is_array(section) else [section]

    real: Settings = {}
    for block in blocks:
        for key, spec in record(record(block).get("properties", {})).items():
            if key.startswith(PREFIX):
                real[key[len(PREFIX) :]] = record(spec)

    version = doc.get("version")
    return real, version if isinstance(version, str) else "unknown"


def documented_settings() -> tuple[Table, str | None]:
    """The doc table's keys mapped to (type, default), plus its anchor line.

    The table is the only place carrying documented DEFAULTS. The env file
    carries an example configuration, whose values are deliberately not
    defaults.
    """
    lines = Path(DOC).read_text(encoding="utf-8").splitlines()
    start = next((i for i, line in enumerate(lines) if TABLE_ANCHOR in line), None)
    if start is None:
        return {}, None

    documented: Table = {}
    for line in lines[start:]:
        if not line.startswith("|"):
            if documented:
                break
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or not cells[0].startswith("`"):
            continue
        documented[cells[0].strip("`")] = (cells[1], cells[2])

    return documented, lines[start]


def configured_settings() -> set[str]:
    """Keys appearing in the env file's settings.json snippet."""
    # [A-Za-z.]+ could not match a digit or underscore, so a stale key named
    # `retiredSetting2` was invisible to the very stale-key check below.
    pattern = re.compile(r'"' + re.escape(PREFIX) + r'([A-Za-z0-9._]+)"\s*:')
    text = Path(ENV).read_text(encoding="utf-8")
    return set(pattern.findall(text))


def compare(
    real: Settings, version: str, documented: Table, anchor: str | None, env_keys: set[str]
) -> list[str]:
    errors: list[str] = []

    if anchor is None:
        errors.append(
            f"{DOC} no longer contains the settings table anchored on "
            + f"'{TABLE_ANCHOR}' — this gate cannot find what to check"
        )

    for key in sorted(set(documented) - set(real)):
        errors.append(
            f"{DOC} documents '{PREFIX}{key}', which the installed {version} build does not define"
        )

    for key in sorted(set(real) - set(documented)):
        errors.append(
            f"the installed {version} build defines '{PREFIX}{key}', which {DOC} does not document"
        )

    for key in sorted(set(real) - env_keys):
        errors.append(
            f"the installed {version} build defines '{PREFIX}{key}', "
            + f"which is missing from the settings snippet in {ENV}"
        )

    # Both directions. A key withdrawn upstream but left in the snippet is
    # exactly the stale claim this gate exists to catch.
    for key in sorted(env_keys - set(real)):
        errors.append(
            f"{ENV} configures '{PREFIX}{key}', which the installed {version} build does not define"
        )

    for key in sorted(set(documented) & set(real)):
        doc_type, doc_default = documented[key]
        spec = real[key]
        if not matches_type(doc_type, spec.get("type")):
            errors.append(
                f"'{PREFIX}{key}' is documented as type {doc_type} but the "
                + f"installed build declares {spec.get('type')}"
            )
        if "default" not in spec or not same(literal(doc_default), spec.get("default")):
            errors.append(
                f"'{PREFIX}{key}' is documented with default {doc_default} "
                + f"but the manifest default is {json.dumps(spec.get('default', 'missing'))}"
            )

    # The prose count can lag behind the table. Compare whole words.
    expected = NUMBER_WORDS.get(len(real))
    if anchor is not None and expected and expected not in anchor.lower().split():
        errors.append(
            f"{DOC} says '{anchor.strip()}' but the installed {version} build "
            + f"defines {len(real)} keys ({expected})"
        )

    return errors


def main() -> int:
    _ = report.enter_repo_root()

    try:
        ext_dir = copilot.ext_dir()
    except copilot.OverrideMissing as missing:
        report.die(GATE, str(missing))

    if ext_dir is None:
        report.warn(
            GATE, "no VS Code Copilot build found — set COPILOT_EXT_DIR to check against one"
        )
        report.ok(GATE, "SKIPPED — no VS Code here, so no documented setting was verified")
        return 0

    real, version = real_settings(ext_dir / copilot.MANIFEST)

    # Negative control. An empty set means the bundle layout moved, and every
    # assertion below would then pass against nothing at all.
    if not real:
        report.warn(GATE, f"{ext_dir} exposes no OTel settings — cannot conclude")
        report.ok(GATE, "skipped: the installed build's layout is not one this gate understands")
        return 0

    documented, anchor = documented_settings()
    errors = compare(real, version, documented, anchor, configured_settings())

    for error in errors:
        report.fail(GATE, error)
    if errors:
        return 1

    report.ok(
        GATE,
        f"{len(real)} documented settings match the installed build (copilot-chat {version})",
    )
    return 0


if __name__ == "__main__":
    sys.exit(report.guard(GATE, main))

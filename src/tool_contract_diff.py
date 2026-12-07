"""Compare saved tool catalogs by name, description, and schema."""

import argparse
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import sys


FIELD_TYPES = {"description": str, "inputSchema": dict, "outputSchema": dict}


class InputError(ValueError):
    pass


@dataclass(frozen=True)
class Change:
    name: str
    paths: list[str]


@dataclass(frozen=True)
class Diff:
    added: list[str]
    removed: list[str]
    changed: list[Change]

    @property
    def has_changes(self) -> bool:
        return bool(self.added or self.removed or self.changed)


def distinct_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def reject_nonfinite(value: str) -> None:
    raise InputError(f"{value} is not a JSON number")


def tool_array(raw: object) -> list:
    if isinstance(raw, dict) and raw.get("jsonrpc") == "2.0":
        if "error" in raw or "result" not in raw:
            raise InputError("expected a successful JSON-RPC result")
        raw = raw["result"]
    if isinstance(raw, dict):
        if raw.get("nextCursor") is not None:
            raise InputError("catalog has more pages. Combine all tools into one array first")
        raw = raw.get("tools")
    if not isinstance(raw, list):
        raise InputError("expected an array of tools or a tools/list result")
    return raw


def read_catalog(path: Path) -> dict[str, dict[str, object]]:
    try:
        raw = json.loads(
            path.read_text(encoding="utf-8-sig"),
            object_pairs_hook=distinct_keys, parse_constant=reject_nonfinite,
            parse_int=Decimal, parse_float=Decimal,
        )
        tools = {}
        for number, tool in enumerate(tool_array(raw), 1):
            if not isinstance(tool, dict):
                raise InputError(f"tool {number} must be an object")
            name = tool.get("name")
            if not isinstance(name, str) or not name.strip():
                raise InputError(f"tool {number} must have a non-empty name")
            if name in tools:
                raise InputError(f"duplicate tool name {name!r}")
            if "inputSchema" not in tool:
                raise InputError(f"tool {name!r} is missing inputSchema")
            selected = {}
            for field, expected_type in FIELD_TYPES.items():
                if field in tool:
                    value = tool[field]
                    if not isinstance(value, expected_type):
                        raise InputError(f"tool {name!r} has an invalid {field}")
                    selected[field] = value
            tools[name] = selected
        return tools
    except (ValueError, InvalidOperation, RecursionError) as error:
        raise InputError(f"{path}: {error}") from error


def changed_paths(left: object, right: object, pointer: str = "") -> Iterator[str]:
    if type(left) is not type(right):
        yield pointer
    elif isinstance(left, dict):
        for key in sorted(left.keys() | right.keys()):
            token = key.replace("~", "~0").replace("/", "~1")
            path = f"{pointer}/{token}"
            if key not in left or key not in right:
                yield path
            else:
                yield from changed_paths(left[key], right[key], path)
    elif isinstance(left, list):
        for index in range(max(len(left), len(right))):
            path = f"{pointer}/{index}"
            if index >= len(left) or index >= len(right):
                yield path
            else:
                yield from changed_paths(left[index], right[index], path)
    elif left != right:
        yield pointer


def compare(baseline: dict, candidate: dict) -> Diff:
    changed = []
    for name in sorted(baseline.keys() & candidate.keys()):
        paths = list(changed_paths(baseline[name], candidate[name]))
        if paths:
            changed.append(Change(name, paths))
    return Diff(
        added=sorted(candidate.keys() - baseline.keys()),
        removed=sorted(baseline.keys() - candidate.keys()),
        changed=changed,
    )


def inline_code(value: str) -> str:
    text = "".join(c if c.isprintable() else ascii(c)[1:-1] for c in value)
    delimiter = "`"
    while delimiter in text:
        delimiter += "`"
    return f"{delimiter} {text} {delimiter}"


def markdown(report: Diff) -> str:
    lines = ["# Tool contract changes", ""]
    if not report.has_changes:
        return "\n".join([*lines, "The compared tool fields match."])
    for heading, names in (("Added tools", report.added), ("Removed tools", report.removed)):
        if names:
            lines.extend([f"## {heading}", ""])
            lines.extend(f"- {inline_code(name)}" for name in names)
            lines.append("")
    if report.changed:
        lines.extend(["## Changed tools", ""])
        for change in report.changed:
            lines.append(f"- {inline_code(change.name)}")
            lines.extend(f"  - {inline_code(path)}" for path in change.paths)
    return "\n".join(lines).rstrip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tool-contract-diff", description=__doc__)
    parser.add_argument("baseline", type=Path, help="saved catalog from the earlier version")
    parser.add_argument("candidate", type=Path, help="saved catalog from the newer version")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    parser.add_argument("--check", action="store_true", help="exit 1 when a compared field changed")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")

    try:
        report = compare(read_catalog(args.baseline), read_catalog(args.candidate))
    except (OSError, ValueError, RecursionError) as error:
        print(f"tool-contract-diff: {error}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(asdict(report), indent=2))
    else:
        print(markdown(report))
    return int(args.check and report.has_changes)


if __name__ == "__main__":
    sys.exit(main())

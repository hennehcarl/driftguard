#!/usr/bin/env python3
"""driftguard - Zero-dependency API/schema contract drift & frontend impact CLI."""

import argparse
import json
import os
import re
import sys
from pathlib import Path

VERSION = "0.1.0"

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".next"}
CODE_EXTS = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".py", ".go"}


def extract_schema_shape(data: object, prefix: str = "") -> dict[str, str]:
    """Flatten a JSON object or OpenAPI-style schema dict into dotted paths -> inferred type."""
    shape: dict[str, str] = {}
    if isinstance(data, dict):
        if not data:
            if prefix:
                shape[prefix] = "object(empty)"
            return shape
        for key, val in data.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            if isinstance(val, dict):
                shape[path] = "object"
                shape.update(extract_schema_shape(val, path))
            elif isinstance(val, list):
                elem_type = type(val[0]).__name__ if val else "any"
                shape[path] = f"array<{elem_type}>"
                if val and isinstance(val[0], dict):
                    shape.update(extract_schema_shape(val[0], f"{path}[]"))
            else:
                shape[path] = type(val).__name__ if val is not None else "null"
    elif isinstance(data, list):
        elem_type = type(data[0]).__name__ if data else "any"
        shape[prefix or "$root"] = f"array<{elem_type}>"
        if data and isinstance(data[0], dict):
            shape.update(extract_schema_shape(data[0], f"{prefix}[]" if prefix else "$root[]"))
    else:
        shape[prefix or "$root"] = type(data).__name__
    return shape


def scan_frontend_references(frontend_dir: Path, field_names: set[str]) -> dict[str, list[str]]:
    """Find files in frontend_dir referencing removed or type-changed field names."""
    hits: dict[str, list[str]] = {}
    if not field_names or not frontend_dir.is_dir():
        return hits

    patterns = {name: re.compile(rf"\b{re.escape(name)}\b") for name in field_names if name.isidentifier()}
    if not patterns:
        return hits

    for dirpath, dirnames, filenames in os.walk(frontend_dir):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fname in sorted(filenames):
            if Path(fname).suffix.lower() not in CODE_EXTS:
                continue
            fpath = Path(dirpath) / fname
            rel = str(fpath.relative_to(frontend_dir))
            try:
                lines = fpath.read_text(encoding="utf-8", errors="ignore").splitlines()
            except OSError:
                continue

            for idx, line in enumerate(lines, start=1):
                for field, pat in patterns.items():
                    if pat.search(line):
                        hits.setdefault(field, []).append(f"{rel}:{idx}")

    return hits


def diff_contracts(old_data: object, new_data: object, frontend_dir: Path | None) -> list[dict]:
    old_shape = extract_schema_shape(old_data)
    new_shape = extract_schema_shape(new_data)
    findings: list[dict] = []

    removed_paths = sorted(set(old_shape) - set(new_shape))
    added_paths = sorted(set(new_shape) - set(old_shape))
    common_paths = sorted(set(old_shape) & set(new_shape))

    changed_fields: set[str] = set()
    for p in removed_paths:
        leaf = p.split(".")[-1].replace("[]", "")
        changed_fields.add(leaf)
        findings.append({
            "severity": "FAIL",
            "kind": "field_removed",
            "path": p,
            "old_type": old_shape[p],
            "new_type": None,
            "message": f"Removed field '{p}' (was {old_shape[p]})",
        })

    for p in common_paths:
        if old_shape[p] != new_shape[p]:
            leaf = p.split(".")[-1].replace("[]", "")
            changed_fields.add(leaf)
            sev = "FAIL" if "null" not in (old_shape[p], new_shape[p]) else "WARN"
            findings.append({
                "severity": sev,
                "kind": "type_changed",
                "path": p,
                "old_type": old_shape[p],
                "new_type": new_shape[p],
                "message": f"Type drift at '{p}': {old_shape[p]} -> {new_shape[p]}",
            })

    for p in added_paths:
        findings.append({
            "severity": "PASS",
            "kind": "field_added",
            "path": p,
            "old_type": None,
            "new_type": new_shape[p],
            "message": f"Added field '{p}' ({new_shape[p]})",
        })

    if frontend_dir:
        refs = scan_frontend_references(frontend_dir, changed_fields)
        for field in sorted(refs):
            locs = ", ".join(refs[field][:5])
            findings.append({
                "severity": "WARN",
                "kind": "frontend_impact",
                "path": field,
                "locations": refs[field],
                "message": f"Affected frontend symbol '{field}' referenced at: {locs}",
            })

    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description="Zero-dependency API contract drift & frontend impact CLI.")
    parser.add_argument("before", help="Baseline JSON contract/payload file")
    parser.add_argument("after", help="Updated JSON contract/payload file")
    parser.add_argument("--frontend", type=Path, default=None, help="Optional frontend directory to scan for affected symbols")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Output structured JSON report")
    parser.add_argument("--version", action="version", version=f"driftguard {VERSION}")
    args = parser.parse_args()

    before_path = Path(args.before).resolve()
    after_path = Path(args.after).resolve()

    if not before_path.is_file() or not after_path.is_file():
        msg = f"Missing input file(s): {before_path}, {after_path}"
        if args.as_json:
            print(json.dumps({"error": msg}, indent=2))
        else:
            print(f"Error: {msg}", file=sys.stderr)
        return 2

    try:
        old_data = json.loads(before_path.read_text(encoding="utf-8"))
        new_data = json.loads(after_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        if args.as_json:
            print(json.dumps({"error": f"Invalid JSON: {exc}"}, indent=2))
        else:
            print(f"Error: Invalid JSON: {exc}", file=sys.stderr)
        return 2

    findings = diff_contracts(old_data, new_data, args.frontend.resolve() if args.frontend else None)
    fails = sum(1 for f in findings if f["severity"] == "FAIL")
    warns = sum(1 for f in findings if f["severity"] == "WARN")

    if args.as_json:
        print(json.dumps({
            "version": VERSION,
            "before": str(before_path),
            "after": str(after_path),
            "summary": {"fails": fails, "warnings": warns, "total": len(findings)},
            "findings": findings,
        }, indent=2))
        return 1 if fails > 0 else 0

    print(f"\n=== driftguard report: {before_path.name} -> {after_path.name} ===")
    for f in findings:
        print(f"  [{f['severity']}] ({f['kind']}) {f['message']}")
    print(f"\nSummary: {fails} fail(s), {warns} warning(s)\n")
    return 1 if fails > 0 else 0


if __name__ == "__main__":
    sys.exit(main())

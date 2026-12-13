#!/usr/bin/env python3
"""Detect updates in the source documents behind source maps.

Usage:
  python3 source_check.py <specs_folder>            # check for updates
  python3 source_check.py <specs_folder> --record   # record the digest

Source maps (specs/yaml/_plans/*.source-map.yaml) link each section of
a source document to the spec items written from it. With --record, the
map gains a top-level "source_digest": the first 16 hex digits of the
sha256 of the whole source file. In check mode the digest is recomputed
and compared; a mismatch means the source document has been updated.
Which parts changed is deliberately not judged here: read the diff in
the version control history of the source file, trace the affected
sections to items through the map, and update the items through the
usual spec-change flow. The file digest works for any file format.

The source path written in a map is resolved against the parent of the
specs folder (the project root) unless it is absolute. Exit code: 0 when
no source changed (or after a successful recording), 1 when a source
changed, has no recorded digest, cannot be read, or the specs directory
is invalid, 2 for usage errors.
"""
import argparse
import hashlib
import pathlib
import sys

# Keep stdio in UTF-8 on every platform: on Windows the default
# console encoding (cp932) garbles the Japanese output (#475).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:
        pass

import yaml


def file_digest(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def load_map(path: pathlib.Path) -> dict | None:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError):
        return None
    return data if isinstance(data, dict) else None


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Detect updates in source documents behind source maps.")
    parser.add_argument("specs", help="specs folder of the project")
    parser.add_argument("--record", action="store_true", help="record the source file digest into the source maps")
    args = parser.parse_args(argv)

    specs_dir = pathlib.Path(args.specs)
    source_dir = specs_dir / "yaml"
    if not source_dir.is_dir():
        print(f"検査対象ディレクトリがありません: {source_dir}")
        print("SOURCE CHECK: NG")
        return 1
    plans_dir = source_dir / "_plans"
    map_files = sorted(plans_dir.glob("*.source-map.yaml")) if plans_dir.is_dir() else []
    if not map_files:
        print("対応表（_plans/*.source-map.yaml）がありません。")
        print("SOURCE CHECK: OK")
        return 0

    changed_any = False
    failed = False
    for map_file in map_files:
        data = load_map(map_file)
        if data is None:
            print(f"対応表が読めません: {map_file.name}")
            failed = True
            continue
        source_value = data.get("source")
        if not isinstance(source_value, str):
            print(f"対応表の形式が不正です: {map_file.name}")
            failed = True
            continue
        source_path = pathlib.Path(source_value)
        if not source_path.is_absolute():
            source_path = specs_dir.parent / source_path
        try:
            current = file_digest(source_path)
        except OSError:
            print(f"原典が読めません: {source_value}（対応表: {map_file.name}）")
            failed = True
            continue

        if args.record:
            data["source_digest"] = current
            map_file.write_text(
                yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
                encoding="utf-8",
            )
            print(f"{map_file.name}: 原典の指紋を記録しました（{current}）")
            continue

        recorded = data.get("source_digest")
        if not isinstance(recorded, str):
            print(f"対応表: {map_file.name}（原典: {source_value}）")
            print("  → 指紋が記録されていないため、更新を判定できません。--record で記録してください。")
            changed_any = True
        elif recorded == current:
            print(f"対応表: {map_file.name}（原典: {source_value}）")
            print("  → 原典に更新はありません。")
        else:
            print(f"対応表: {map_file.name}（原典: {source_value}）")
            print("  → 原典が更新されています。バージョン管理の差分で変更箇所を確認し、対応表で対応する項目を辿って仕様変更の流れで更新し、最後に --record で指紋を取り直してください。")
            changed_any = True
    if failed:
        print("SOURCE CHECK: NG")
    else:
        print("SOURCE CHECK: CHANGED" if changed_any else "SOURCE CHECK: OK")
    return 1 if changed_any or failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

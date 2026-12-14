#!/usr/bin/env python3
"""導入済みプロジェクトの配布物を確認し、--apply で更新する。"""
import sys

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:
        pass

import argparse
import hashlib
import json
import re
import shutil
import stat
import tempfile
from pathlib import Path, PurePosixPath


def file_hash(path: Path) -> str:
    """ファイルのバイト列からマニフェスト形式のハッシュを返す。"""
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def project_hash(path: Path) -> str | None:
    """欠落なら None を返し、リンクや特殊ファイルは利用先の変更として扱う。"""
    if path.parent.is_symlink():
        return "通常ファイルではない"
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return None
    return file_hash(path) if stat.S_ISREG(mode) else "通常ファイルではない"


def unique_object(pairs):
    """JSON の同じキーに複数の記録があれば拒否する。"""
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("マニフェストのキーが重複しています")
    return obj


def valid_path(path) -> bool:
    """記録が正規の相対 POSIX パスかを確認する。"""
    if not isinstance(path, str):
        return False
    relative = PurePosixPath(path)
    return (bool(relative.parts) and not relative.is_absolute() and ".." not in relative.parts
            and relative.as_posix() == path and path.isprintable() and "\\" not in path)


def valid_entry(path: str, digest) -> bool:
    """記録が正規の相対 POSIX パスと SHA-256 ハッシュかを確認する。"""
    return (valid_path(path)
            and isinstance(digest, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", digest) is not None)


def version_key(version: str) -> tuple | None:
    """版の先頭の数値部分を比較用のタプルにし、読めなければ None を返す。"""
    match = re.match(r"\d+(?:\.\d+)*", version.strip())
    return tuple(int(part) for part in match.group().split(".")) if match else None


def read_manifest(path: Path) -> dict | None:
    """有効な配布記録を返し、欠落・読み取り失敗・形式不正の場合は None を返す。"""
    try:
        if path.parent.is_symlink() or not stat.S_ISREG(path.lstat().st_mode):
            return None
        record = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    except (OSError, ValueError, RecursionError):
        return None
    if (not isinstance(record, dict) or type(record.get("format")) is not int or record["format"] != 1
            or not isinstance(record.get("version"), str) or not record["version"].strip()
            or not isinstance(record.get("files"), dict)
            or not all(valid_entry(rel, digest) for rel, digest in record["files"].items())):
        return None
    unrecorded = record.get("unrecorded", [])
    if (not isinstance(unrecorded, list) or not all(valid_path(rel) for rel in unrecorded)
            or len(set(unrecorded)) != len(unrecorded)
            or not set(unrecorded).isdisjoint(record["files"])):
        return None
    record["unrecorded"] = unrecorded
    return record


def show_files(heading: str, paths: list[str]) -> None:
    """該当ファイルがある場合に見出しと相対パスを表示する。"""
    if paths:
        print(f"\n{heading}")
        for path in paths:
            print(f"  - {path}")


def update(source: Path, scaffold: Path, version: str, apply: bool) -> int:
    """配布物を比較し、適用を指定された場合に安全な変更を反映する。"""
    stock = {path.relative_to(scaffold).as_posix(): file_hash(path)
             for pattern in ("_schemas/*.json", "_templates/*.yaml", "tools/*.py", "tools/requirements.txt")
             for path in sorted(scaffold.glob(pattern)) if path.is_file()}
    manifest_path = source / "tools" / "tora-distribution.json"
    manifest = read_manifest(manifest_path)
    local = {rel: project_hash(source / rel) for rel in stock}
    latest = sum(local[rel] == digest for rel, digest in stock.items())

    print(f"記録されている版: {manifest['version'] if manifest is not None else '不明'}")
    print(f"現在の版: {version}")
    print(f"最新: {latest}件")
    if manifest is None:
        show_files("差分あり（配布時のハッシュ不明）", [rel for rel in stock if local[rel] != stock[rel]])
        print("\n有効なマニフェストが無いため、書き込みは行いません。")
        return 1

    recorded = manifest["files"]
    unrecorded = set(manifest["unrecorded"])
    # 記録された版が現在の版より新しい場合は、古い配布元からの適用で
    # 配布物を巻き戻さないよう、確認の提示だけに留める。
    recorded_key, current_key = version_key(manifest["version"]), version_key(version)
    newer_recorded = recorded_key is None or current_key is None or recorded_key > current_key
    updates, modified, additions, missing, unknown = [], [], [], [], []
    for rel, digest in stock.items():
        if local[rel] == digest:
            continue
        if local[rel] is None:
            if rel in recorded:
                missing.append(rel)
            elif rel in unrecorded:
                unknown.append(rel)
            else:
                additions.append(rel)
        elif local[rel] == recorded.get(rel):
            updates.append(rel)
        else:
            modified.append(rel)
    retired = sorted(recorded.keys() - stock.keys())
    sections = {"更新可能": updates, "利用先で変更済み": modified, "新規追加": additions,
                "欠落（利用先で削除済み）": missing,
                "記録なし（配布時の内容不明のため自動では触らない）": unknown,
                "配布終了": retired}
    for heading, paths in sections.items():
        show_files(heading, paths)
    if newer_recorded:
        print("\n記録されている版が現在の版より新しいか、版を比較できないため、"
              "書き込みは行いません。スキルを更新してから確認してください。")
        return 1
    if not apply:
        return int(any(sections.values()))

    copied = updates + additions + missing
    for rel in copied:
        target = source / rel
        if project_hash(target) != local[rel]:
            raise OSError(f"確認後に利用先のファイルが変わりました: {rel}")
        target.parent.mkdir(parents=True, exist_ok=True)
        # コピーが失敗しても元のファイルを残し、確認後に変わったファイルは置き換えない。
        with tempfile.TemporaryDirectory(dir=target.parent) as staging:
            staged = Path(staging) / target.name
            shutil.copy(scaffold / rel, staged)
            if file_hash(staged) != stock[rel]:
                raise OSError(f"確認後に配布元のファイルが変わりました: {rel}")
            if project_hash(target) != local[rel]:
                raise OSError(f"確認後に利用先のファイルが変わりました: {rel}")
            staged.replace(target)
    show_files("適用したファイル", copied)

    files = {rel: digest for rel, digest in stock.items() if rel not in modified and rel not in unknown}
    files.update({rel: recorded[rel] for rel in modified if rel in recorded})
    # 配布対象から外れた unrecorded の記録も残す。同じパスが再配布された
    # ときに「新規追加」と誤判定して自動復元しないためである。
    record = {"format": 1, "version": version, "files": files,
              "unrecorded": sorted({rel for rel in stock if rel not in files}
                                   | (unrecorded - stock.keys()))}
    if read_manifest(manifest_path) != manifest:
        raise OSError("確認後にマニフェストが変わりました")
    with tempfile.TemporaryDirectory(dir=manifest_path.parent) as staging:
        staged = Path(staging) / manifest_path.name
        staged.write_text(json.dumps(record, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                          encoding="utf-8", newline="\n")
        if read_manifest(manifest_path) != manifest:
            raise OSError("確認後にマニフェストが変わりました")
        shutil.copymode(manifest_path, staged)
        staged.replace(manifest_path)
    return int(bool(modified or unknown))


def main() -> int:
    """引数を読み、プロジェクトの配布物を確認または更新する。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="プロジェクトのルート")
    parser.add_argument("--apply", action="store_true", help="更新可能・新規追加・欠落のファイルを適用する")
    args = parser.parse_args()

    try:
        source = args.project.resolve() / "specs" / "yaml"
        if not source.is_dir() or source.resolve() != source:
            parser.error(f"プロジェクトの specs/yaml を確認できません: {source}")
        assets = Path(__file__).resolve().parents[1] / "assets"
        version = (assets / "VERSION").read_text(encoding="utf-8").strip()
        return update(source, assets / "scaffold" / "specs" / "yaml", version, args.apply)
    except (OSError, UnicodeError, RuntimeError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

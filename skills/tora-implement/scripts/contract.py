#!/usr/bin/env python3
"""Show the specification items governing a file before editing it."""
import pathlib
import sys

# Keep stdio in UTF-8 on every platform: on Windows the default
# console encoding (cp932) garbles the Japanese output (#475).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:
        pass

from impl_check import _hit, load_items, parse_bindings

CONTEXT_TYPES = {"decision", "policy", "requirement", "nonfunctional"}
TYPE_LABELS = {
    "requirement": "要件",
    "specification": "機能仕様",
    "flow": "業務フロー",
    "screen": "画面仕様",
    "interface": "インターフェース",
    "data": "データ",
    "nonfunctional": "非機能要件",
    "permission": "権限マトリクス",
    "state": "状態遷移",
    "job": "バッチ・ジョブ",
    "deployment": "デプロイ・環境",
    "operation": "運用仕様",
    "design": "設計",
    "decision": "決定記録",
    "test": "テスト仕様",
    "policy": "方針",
}


def related_items(items, seeds):
    neighbors = {iid: set() for iid in items}
    for iid, item in items.items():
        links = item.get("links") or {}
        for direction in ("upstream", "downstream"):
            for linked in links.get(direction) or []:
                if linked in items:
                    neighbors[iid].add(linked)
                    neighbors[linked].add(iid)
    visited = set()
    pending = list(seeds)
    while pending:
        iid = pending.pop()
        if iid in visited or iid not in items:
            continue
        visited.add(iid)
        pending.extend(neighbors[iid] - visited)
    return visited


def show_item(iid, items):
    if iid not in items:
        print(f"  {iid} （未知の束縛）")
        return
    item = items[iid]
    kind = item.get("type", "")
    print(f"  {iid} {item.get('title', '')}（{TYPE_LABELS.get(kind, kind)}）")


def main():
    if len(sys.argv) != 4:
        print("使い方: contract.py <specsフォルダ> <コードの場所> <ファイル>")
        return 2
    root, code_dir, file = map(pathlib.Path, sys.argv[1:])
    if not file.is_absolute():
        file = code_dir / file
    if not file.is_file():
        print(f"エラー: ファイルが存在しません: {file}")
        return 1
    if not (root / "yaml").is_dir():
        print(f"エラー: 仕様フォルダが存在しません: {root / 'yaml'}")
        return 1
    items = load_items(root / "yaml")
    try:
        text = file.read_text(encoding="utf-8-sig", errors="ignore")
    except OSError as exc:
        print(f"エラー: ファイルを読み込めません: {exc}")
        return 1
    bound = {iid for iid, _ in parse_bindings(text)}
    print(f"対象ファイル: {file}")
    if not bound:
        print("束縛なし")
        print("ID参照:")
        references = sorted(iid for iid in items if _hit(iid, text))
        for iid in references:
            show_item(iid, items)
        if not references:
            print("  なし")
        return 0
    print("束縛された項目:")
    for iid in sorted(bound):
        show_item(iid, items)
    print("関連する決定・方針・要件・非機能:")
    context = sorted(iid for iid in related_items(items, bound) - bound
                     if items[iid].get("type") in CONTEXT_TYPES)
    for iid in context:
        show_item(iid, items)
    if not context:
        print("  なし")
    return 0


if __name__ == "__main__":
    sys.exit(main())

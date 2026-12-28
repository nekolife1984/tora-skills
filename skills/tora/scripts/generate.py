"""パックの定義と生成物を同期する。"""

import argparse
import json
from pathlib import Path
import sys

import yaml
from jsonschema.exceptions import SchemaError, ValidationError

from tora_lib.generate import SCHEMAS, SUPPLEMENTS, TEMPLATES, generate


ROOT = Path(__file__).resolve().parents[1]


def extra_files(files):
    extras = []
    for directory, pattern in ((SCHEMAS, "*.schema.json"), (TEMPLATES, "*.yaml"), (SUPPLEMENTS, "*.md")):
        folder = ROOT / directory
        if not folder.exists():
            continue
        for output in sorted(folder.glob(pattern)):
            path = output.relative_to(ROOT)
            if output.is_file() and path not in files:
                extras.append(str(path))
    return extras


def configure_utf8():
    """Windowsコンソールの既定の文字コードでも日本語出力が文字化けしないようにする。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass


def main():
    configure_utf8()
    parser = argparse.ArgumentParser(description="全パックの定義を検査し、スキーマ、雛形、表示ラベル、ガイドを生成します。")
    parser.add_argument("--check", action="store_true", help="書き込まずに差分を検査し、差分があれば終了コード1を返します。")
    parser.add_argument("--json", action="store_true", help="結果をJSONで表示します。")
    args = parser.parse_args()
    changed = []
    try:
        files = generate(ROOT / "definitions")
        extras = extra_files(files)
        for path, content in files.items():
            output = ROOT / path
            encoded = content.encode("utf-8")
            if output.exists() and output.read_bytes() == encoded:
                continue
            changed.append(str(path))
            if not args.check:
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_bytes(encoded)
    except (OSError, ValueError, yaml.YAMLError, SchemaError, ValidationError) as error:
        message = f"生成に失敗しました。{error}"
        print(json.dumps({"error": message}, ensure_ascii=False) if args.json else message, file=sys.stderr)
        return 2

    differences = changed + extras
    success = not args.check or not differences
    if args.json:
        result = {"ok": success, "changed": differences, "extra": extras}
        print(json.dumps(result, ensure_ascii=False))
    elif differences:
        if changed:
            print("差分あり" if args.check else "生成しました")
            print(*changed, sep="\n")
        if extras:
            print("余剰ファイル（削除せず残しています）")
            print(*extras, sep="\n")
    else:
        print("定義と生成物は一致しています。")
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())

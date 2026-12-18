#!/usr/bin/env python3
"""Initialize a YAML-spec project scaffold.
Usage: python3 init.py <project_path> [--name NAME] [--no-separated]
Existing files are never overwritten; they are reported as skipped.
"""
import sys

# Keep stdio in UTF-8 on every platform: on Windows the default
# console encoding (cp932) garbles the Japanese output (#475).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:
        pass
import argparse
import hashlib
import json
import pathlib
import re
import shutil

PROJECT_YAML = """project:
  name: {name}
  title: <プロジェクト名>
  version: 0.1.0
  description: <概要>
  # background: <背景>（任意。プロジェクトの説明として生成Markdownに出る）
  # purpose: <目的>（任意）
  # scope: <対象範囲>（任意）
  # out_of_scope: <対象外>（任意）
  # overview_image: assets/project-overview.svg（任意。プロジェクト概要ポスターのアセット。_project からの相対パス。生成 project.md の先頭に出る）
domains: []
id_rules:
  format: "<TYPE>-<DOMAIN>-<NNN>"
  types: [REQ, SPEC, FLOW, SCR, IF, DATA, PDATA, NFR, PERM, STATE, JOB, DEP, OPS, DES, DDES, DEC, TEST, POL]
  reuse: forbidden
components: [common, frontend, backend]
profile: web
# profile: web = frontend/backend books; generic = one program book per component
# components are project-defined: redefine for other system forms,
# e.g. [common, batch] or [common, client, server] or [common, firmware, driver]
statuses: [draft, review, approved, deprecated]
# applicability: 種別ごとに「作る／作らない／未定」の判断を記録する。
# decision は apply（作る）/ skip（作らない。reason に理由を書く）/ undecided（未定）。
# checkup が実態と照合し、「作る」のに項目が0件の種別を作り忘れの疑いとして報告する。
# 次は profile: web の既定である。profile を generic に変える場合は、
# SCR を skip にし、PERM・DEP・OPS を undecided に寄せるのが目安。
applicability:
  - { type: REQ, decision: apply }
  - { type: SPEC, decision: apply }
  - { type: FLOW, decision: apply }
  - { type: SCR, decision: apply }
  - { type: IF, decision: apply }
  - { type: DATA, decision: apply }
  - { type: PDATA, decision: undecided }
  - { type: NFR, decision: apply }
  - { type: PERM, decision: apply }
  - { type: STATE, decision: undecided }
  - { type: JOB, decision: undecided }
  - { type: DEP, decision: apply }
  - { type: OPS, decision: apply }
  - { type: DES, decision: apply }
  - { type: DDES, decision: undecided }
  - { type: DEC, decision: apply }
  - { type: TEST, decision: apply }
  - { type: POL, decision: apply }
# review_policy: 利用者範囲でレビューの強度を切り替える判断を記録する。
# audience は personal（ローカル・個人向け）/ limited（社内・限定利用）/
# public（不特定多数向け）。開始時の聞き取りで利用者範囲と一緒に決める。
# 未設定でも動くが、checkup が設定を案内する。
# review_policy:
#   audience: limited
#   reason: <その利用者範囲とした理由>
# reading_start: 目的別の読み始め（任意、最大5件）。生成目次と閲覧HTMLの
# トップに、目的（label）から項目（target のID）への入口リンクとして出る。
# 初めて読む人が入口で迷わないよう、必要なプロジェクトだけ指定する。
# reading_start:
#   - { label: <目的、例: ログインの振る舞いを知る>, target: <項目ID> }
# implementation (optional, used by tora-implement)
# code_dir: .
# test_command: ""
"""
REGISTRY_FILES = {
    "glossary.yaml": "terms: []\n",
    "params.yaml": "parameters: []\n",
    "errors.yaml": "errors: []\n",
    "logs.yaml": "logs: []\n",
    "systems.yaml": "systems: []\n",
    "metrics.yaml": "metrics: []\n",
    "calendars.yaml": "calendars: []\n",
    "design.yaml": "tokens: []\n",
    "notifications.yaml": "notifications: []\n",
}


def parse_args():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--name", default=None)
    ap.add_argument("--no-separated", action="store_true", help="accepted for compatibility; item folders are created on demand, so this no longer changes the layout")
    ap.add_argument("--with-starter-policies", action="store_true", help="deploy all starter policies (POL-0001..0006) as approved into specs/yaml/policies")
    ap.add_argument("--starter-policies", default=None, help="deploy only the listed starter policies (comma-separated IDs, e.g. POL-0001,POL-0003) as approved")
    ap.add_argument("--approved-by", default=None, help="approver name recorded on the deployed starter policies (required when starter policies are deployed)")
    return ap.parse_args()


def main() -> None:
    args = parse_args()
    root = pathlib.Path(args.project)
    name = args.name or root.name
    skill_dir = pathlib.Path(__file__).resolve().parents[1]
    scaffold = skill_dir / "assets" / "scaffold" / "specs" / "yaml"

    # starter policy selection is fully validated and transformed before
    # anything is placed, so a bad argument leaves no partial project behind
    starter = skill_dir / "assets" / "starter-policies"
    available = {t.stem: t for t in sorted(starter.glob("POL-*.yaml"))}
    if args.with_starter_policies and args.starter_policies is not None:
        raise SystemExit("use either --with-starter-policies or --starter-policies, not both")
    selected = None
    if args.with_starter_policies:
        selected = sorted(available)
    elif args.starter_policies is not None:
        selected = list(dict.fromkeys(x.strip() for x in args.starter_policies.split(",") if x.strip()))
        unknown = [x for x in selected if x not in available]
        if unknown:
            raise SystemExit(f"unknown starter policy ID(s): {', '.join(unknown)} (available: {', '.join(sorted(available))})")
        if not selected:
            raise SystemExit("--starter-policies lists no policy IDs")
    starter_texts = {}
    if selected:
        if not args.approved_by:
            raise SystemExit("starter policies are deployed as approved; pass --approved-by <name> to record the approver")
        ab = args.approved_by
        if ab.strip() != ab or "\n" in ab or ": " in ab or ab.endswith(":"):
            raise SystemExit("--approved-by must be a plain name (no newline, no ': ', no trailing ':')")
        import base64
        import datetime
        import yaml
        today = datetime.date.today().isoformat()
        # Approval hash (#560): starter policies are deployed as
        # approved, so record the hash of their meaning fields at
        # deployment, like approval.py record does at approval.
        # Keep this hash in sync with approval.py.
        _excluded = {"status", "version", "updated", "approved_by",
                     "approved_at", "approved_hash", "suspect", "owner", "tags",
                      "links", "created", "pending_confirmations"}
        def _approval_hash(data):
            def norm(v):
                if isinstance(v, dict):
                    return {(k if isinstance(k, str) else f"{type(k).__name__}:{k}"): norm(x)
                            for k, x in v.items()}
                if isinstance(v, (list, tuple)):
                    return [norm(x) for x in v]
                if isinstance(v, (set, frozenset)):
                    return sorted((norm(x) for x in v),
                                  key=lambda x: json.dumps(x, ensure_ascii=False,
                                                           sort_keys=True, default=str))
                if isinstance(v, (datetime.date, datetime.datetime)):
                    return v.isoformat()
                if isinstance(v, bytes):
                    return {"__bytes__": base64.b64encode(v).decode("ascii")}
                return v
            payload = {k: norm(v) for k, v in data.items() if k not in _excluded}
            text = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                              separators=(",", ":"), default=str)
            return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        for pid in selected:
            text = available[pid].read_text(encoding="utf-8")
            for old, new in (("status: draft", "status: approved"),
                             ("approved_by: null", f"approved_by: {ab}"),
                             ("approved_at: null", f"approved_at: {today}")):
                if old not in text:
                    raise SystemExit(f"starter policy template {pid} does not contain '{old}'; template shape changed")
                text = text.replace(old, new, 1)
            digest = _approval_hash(yaml.safe_load(text))
            text = text.replace(f"approved_at: {today}\n",
                                f'approved_at: {today}\napproved_hash: "{digest}"\n', 1)
            starter_texts[pid] = text

    created: list = []
    skipped: list = []

    def place(dst: pathlib.Path, content: str | None = None, src: pathlib.Path | None = None):
        if dst.exists():
            skipped.append(str(dst.relative_to(root)))
            return
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src is not None:
            shutil.copy(src, dst)
        else:
            dst.write_text(content if content is not None else "", encoding="utf-8")
        created.append(str(dst.relative_to(root)))

    # Only the structural folders are created here. Item-type folders
    # (requirements, specifications, designs, data, interfaces, tests,
    # decisions, permissions, states, jobs, policies, ...) are created on
    # demand when the first item of that type is placed, so a project only
    # carries the folders it actually uses.
    dirs = ["specs/yaml/_project", "specs/yaml/tools", "specs/yaml/_plans",
            "specs/yaml/_plans/archive",
            "specs/markdown"]
    for d in dirs:
        p = root / d
        if not p.exists():
            p.mkdir(parents=True, exist_ok=True)
            (p / ".gitkeep").write_text("", encoding="utf-8")
            created.append(d + "/")

    source = root / "specs" / "yaml"
    project = source / "_project"
    # Keep supplementary Unicode characters intact and escape characters YAML
    # would reject or interpret as line breaks inside a double-quoted scalar.
    yaml_name = re.sub(
        r"[\x7f-\x9f\u2028\u2029\ud800-\udfff\ufffe\uffff]",
        lambda match: f"\\u{ord(match[0]):04x}",
        json.dumps(name, ensure_ascii=False),
    )
    place(project / "project.yaml", content=PROJECT_YAML.replace("{name}", yaml_name))
    for filename, content in REGISTRY_FILES.items():
        place(project / filename, content=content)

    distribution = [path.relative_to(scaffold)
                    for pattern in ("_schemas/*.json", "_templates/*.yaml", "tools/*.py", "tools/requirements.txt")
                    for path in sorted(scaffold.glob(pattern)) if path.is_file()]
    for rel in distribution:
        place(source / rel, src=scaffold / rel)

    manifest = source / "tools" / "tora-distribution.json"
    manifest_label = str(manifest.relative_to(root))
    if manifest.exists() or manifest.is_symlink():
        skipped.append(manifest_label)
    else:
        files = {}
        unrecorded = []
        for rel in distribution:
            content = (scaffold / rel).read_bytes()
            deployed = source / rel
            try:
                matches = deployed.is_file() and deployed.read_bytes() == content
            except OSError:
                # 読めない既存ファイルは配布元との一致を確認できない。
                matches = False
            if matches:
                files[rel.as_posix()] = "sha256:" + hashlib.sha256(content).hexdigest()
            else:
                # 配布対象であることだけを記録し、配布時の内容が不明な
                # ファイルとして更新対象から外す（削除されても復元しない）。
                unrecorded.append(rel.as_posix())
        version = (skill_dir / "assets" / "VERSION").read_text(encoding="utf-8").strip()
        record = {"format": 1, "version": version, "files": files, "unrecorded": sorted(unrecorded)}
        try:
            with manifest.open("x", encoding="utf-8", newline="\n") as output:
                output.write(json.dumps(record, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
        except FileExistsError:
            skipped.append(manifest_label)
        else:
            created.append(manifest_label)

    for pid, text in starter_texts.items():
        place(source / "policies" / available[pid].name, content=text)

    print(f"project: {root}")
    print(f"created: {len(created)}")
    for path in created:
        print("  +", path)
    print(f"skipped (already exists): {len(skipped)}")
    for path in skipped:
        print("  =", path)
    print("next: register domains in specs/yaml/_project/project.yaml, then create items with tora-author.")


if __name__ == "__main__":
    main()

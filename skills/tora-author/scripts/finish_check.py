#!/usr/bin/env python3
"""Mandatory final check for tora-author: validate, then rebuild by default.
Usage: python3 finish_check.py <specs_folder> [--no-build]
Validation runs first; when it passes, the generated Markdown is regenerated
automatically so the generated docs never lag behind the YAML source.
--no-build skips regeneration (only when the user asked to postpone it).
--build is still accepted for compatibility and is now the default.
Prints the validator output and a final summary line:
  AUTHOR CHECK: OK   (validation passed)
  AUTHOR CHECK: NG   (validation failed; the authoring task is NOT complete)
Exit code mirrors the validation result (and the build result with --build).
Tool lookup order: <specs>/yaml/tools/ first, then the skill that owns
the tool (validate.py -> tora-validate, build.py -> tora-build).
"""
import os
import pathlib
import subprocess
import sys

# Keep stdio in UTF-8 on every platform: on Windows the default
# console encoding (cp932) garbles the Japanese output (#475).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:
        pass

TOOL_OWNERS = {"validate.py": "tora-validate", "build.py": "tora-build",
               "impact.py": "tora-validate", "check_generated.py": "tora-validate"}


def find_tool(root, skill_dir, name):
    project_tool = root / "yaml" / "tools" / name
    if project_tool.exists():
        return project_tool
    owner = TOOL_OWNERS.get(name)
    if owner:
        sibling = skill_dir.parent / owner / "scripts" / name
        if sibling.exists():
            return sibling
    return None


def run_tool(tool, root):
    return subprocess.run([sys.executable, str(tool), str(root)], capture_output=True, text=True, env={**os.environ, "PYTHONUTF8": "1"}, encoding="utf-8", errors="replace")


def main() -> None:
    pos = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not pos:
        print("usage: finish_check.py <specs_folder> [--build]")
        sys.exit(2)
    root = pathlib.Path(pos[0])
    skill_dir = pathlib.Path(__file__).resolve().parents[1]

    validate = find_tool(root, skill_dir, "validate.py")
    if validate is None:
        print("AUTHOR CHECK: NG (validate.py not found in project tools or tora-validate)")
        sys.exit(1)

    validation = run_tool(validate, root)
    print(validation.stdout, end="")
    if validation.stderr:
        print(validation.stderr, end="", file=sys.stderr)
    if validation.returncode != 0:
        print("AUTHOR CHECK: NG (fix the YAML and run this check again)")
        sys.exit(1)

    if "--no-build" not in sys.argv:
        build = find_tool(root, skill_dir, "build.py")
        if build is None:
            print("AUTHOR CHECK: NG (build.py not found)")
            sys.exit(1)
        build_result = run_tool(build, root)
        print(build_result.stdout, end="")
        if build_result.stderr:
            print(build_result.stderr, end="", file=sys.stderr)
        if build_result.returncode != 0:
            print("AUTHOR CHECK: NG (build failed)")
            sys.exit(1)
        print("AUTHOR CHECK: OK (validation passed, generated docs rebuilt)")
    else:
        print("AUTHOR CHECK: OK (validation passed, build skipped by --no-build)")


if __name__ == "__main__":
    main()

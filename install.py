#!/usr/bin/env python3
"""Deploy the skills in this repository into a skills directory.

Usage:
    python3 install.py [--target DIR] [--check]

The source is the skills/ directory next to this script. Each skill
folder under it is synced into <target>/<skill>/ (default target:
.agents/skills under the current directory): a file is copied when
its SHA-256 differs from the target copy, and a file that no longer
exists in the source is removed from that skill's folder in the
target. The source skills must be plain files and directories: a
symbolic link in the source, or a directory that cannot be read,
stops the run before anything is written. Nothing outside the skill folders is touched, and symbolic
links in the target are never written through: a link is replaced
with a real file. After syncing, every deployed file is verified by
SHA-256. With --check nothing is written and the exit code is 1
when any difference is found.

Get the repository first with an authenticated GitHub session, e.g.
`gh repo clone nekolife1984/tora-skills`; to update, pull in
that checkout and run this script again.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path


class ScanError(Exception):
    pass


class SkillBlocked(Exception):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_real_dir(path: Path) -> bool:
    return path.is_dir() and not path.is_symlink()


def walk_entries(root: Path) -> Iterator[tuple[Path, bool]]:
    """Yield non-directories and directory links, skipping bytecode caches."""
    def on_error(error: OSError) -> None:
        raise ScanError(str(error))

    for dirpath, dirnames, filenames in os.walk(root, onerror=on_error):
        directory = Path(dirpath)
        descend = []
        for name in dirnames:
            if name == "__pycache__":
                continue
            entry = directory / name
            if entry.is_symlink():
                yield entry, True
            else:
                descend.append(name)
        dirnames[:] = descend
        for name in filenames:
            if name != "__pycache__":
                entry = directory / name
                yield entry, entry.is_symlink()


def scan_source(root: Path) -> tuple[dict[str, Path], list[str], list[str]]:
    files = {}
    links = []
    special_files = []
    for entry, is_link in walk_entries(root):
        relative = entry.relative_to(root).as_posix()
        if is_link:
            links.append(relative)
        elif entry.is_file():
            files[relative] = entry
        else:
            special_files.append(relative)
    return files, links, special_files


def scan_target(root: Path) -> tuple[dict[str, Path], set[str]]:
    files = {}
    if is_real_dir(root):
        for entry, is_link in walk_entries(root):
            if not is_link:
                files[entry.relative_to(root).as_posix()] = entry
    # Collect links in their own scan, after the file scan completes.
    links = set()
    if is_real_dir(root):
        for entry, is_link in walk_entries(root):
            if is_link:
                links.add(entry.relative_to(root).as_posix())
    return files, links


def remove_entry(path: Path) -> None:
    if path.is_symlink() or not path.is_dir():
        path.unlink()
    else:
        shutil.rmtree(path)


def prunable_dirs(dst_dir: Path, source_files: dict[str, Path]) -> list[str]:
    if not is_real_dir(dst_dir):
        return []

    occupied: set[str] = set()
    for entry in dst_dir.rglob("*"):
        if not is_real_dir(entry):
            occupied.update(parent.as_posix() for parent in entry.relative_to(dst_dir).parents)
    for cache in dst_dir.rglob("__pycache__"):
        if is_real_dir(cache):
            occupied.update(parent.as_posix() for parent in cache.relative_to(dst_dir).parents)

    prunable = []
    for directory in dst_dir.rglob("*"):
        if not is_real_dir(directory):
            continue
        relative = directory.relative_to(dst_dir)
        relative_name = relative.as_posix()
        if "__pycache__" in relative.parts or relative_name in occupied:
            continue
        prefix = relative_name + "/"
        if not any(key.startswith(prefix) for key in source_files):
            prunable.append(relative_name)
    return prunable


def clear_for_file(dst_dir: Path, dst: Path) -> None:
    node = dst_dir
    for part in dst.relative_to(dst_dir).parts[:-1]:
        node = node / part
        if node.is_symlink() or node.is_file():
            node.unlink()
    if dst.is_symlink() or dst.is_dir() or (os.path.lexists(dst) and not dst.is_file()):
        remove_entry(dst)


def is_own_cache(name: str, stem: str) -> bool:
    if not name.endswith(".pyc") or not name.startswith(stem + "."):
        return False
    parts = name[len(stem) + 1:-4].split(".")
    return len(parts) == 1 or (len(parts) == 2 and parts[1].startswith("opt-"))


def bytecode_entries(cache: Path, stem: str) -> list[Path]:
    return [entry for entry in cache.iterdir() if is_own_cache(entry.name, stem)]


def find_conflicts(
    dst_dir: Path, dst_map: dict[str, Path], dst_links: set[str], keys: list[str]
) -> list[str]:
    conflicts = []
    for k in keys:
        parts = k.split("/")
        if any("/".join(parts[:i]) in dst_links for i in range(1, len(parts))):
            continue
        dst = dst_dir / k
        if is_real_dir(dst):
            if next(dst.rglob("__pycache__"), None) is not None:
                conflicts.append(f"cannot replace a directory holding an unmanaged cache: {dst}")
            else:
                for e in dst.rglob("*"):
                    rel = e.relative_to(dst_dir).as_posix()
                    if not is_real_dir(e) and rel not in dst_map and rel not in dst_links:
                        conflicts.append(f"cannot replace a directory holding unmanaged entries: {dst} ({rel})")
                        break
        if k.endswith(".py"):
            cache = dst.parent / "__pycache__"
            if cache.is_dir():
                stale = bytecode_entries(cache, dst.stem)
                if stale and (cache.is_symlink() or any(p.is_symlink() or p.is_dir() for p in stale)):
                    conflicts.append(f"cannot invalidate a linked bytecode cache: {cache}")
    return conflicts


@dataclass
class SyncPlan:
    destination: Path
    source_files: dict[str, Path]
    source_hashes: dict[str, str]
    replace_destination: bool
    added: list[str]
    updated: list[str]
    removed: list[str]


def plan_skill(skill: Path, target_root: Path, check: bool) -> tuple[SyncPlan, list[str]]:
    dst_dir = target_root / skill.name
    src_resolved = skill.resolve()
    dst_resolved = target_root.resolve() / skill.name
    if src_resolved == dst_resolved or src_resolved in dst_resolved.parents or dst_resolved in src_resolved.parents:
        raise SkillBlocked(f"source and target overlap: {skill} -> {dst_dir}")
    try:
        source_files, source_links, special_files = scan_source(skill)
        replace_destination = dst_dir.is_symlink() or (dst_dir.exists() and not dst_dir.is_dir())
        target_files, target_links = ({}, set()) if replace_destination else scan_target(dst_dir)
    except ScanError as e:
        raise SkillBlocked(f"cannot scan: {e}") from e
    if source_links:
        raise SkillBlocked(f"source contains a symbolic link: {source_links[0]}")
    if special_files:
        raise SkillBlocked(f"source contains a special file: {special_files[0]}")
    try:
        source_hashes = {relative: sha256(path) for relative, path in source_files.items()}
    except OSError as e:
        raise SkillBlocked(f"cannot read a source file: {e}") from e
    target_hashes = {}
    for relative, path in target_files.items():
        if relative in source_files and path.is_file():
            try:
                target_hashes[relative] = sha256(path)
            except OSError as e:
                raise SkillBlocked(f"cannot read a target file: {path}: {e}") from e
    added = [key for key in source_files if key not in target_files and key not in target_links]
    updated = [
        key for key in source_files
        if key in target_links or (key in target_files and target_hashes.get(key) != source_hashes[key])
    ]
    removed = [key for key in target_files if key not in source_files]
    removed.extend(key for key in target_links if key not in source_files)
    conflicts = []
    if not check and not replace_destination:
        conflicts = find_conflicts(dst_dir, target_files, target_links, added + updated)
    return SyncPlan(dst_dir, source_files, source_hashes, replace_destination, added, updated, removed), conflicts


def copy_file(source: Path, dst_dir: Path, dst: Path) -> None:
    clear_for_file(dst_dir, dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.suffix == ".py":
        cache = dst.parent / "__pycache__"
        if is_real_dir(cache):
            for pyc in bytecode_entries(cache, dst.stem):
                if not pyc.is_symlink():
                    pyc.unlink()
    fd, tmp_name = tempfile.mkstemp(dir=dst.parent, prefix=".install-", suffix=".tmp")
    os.close(fd)
    try:
        shutil.copy2(source, tmp_name)
        os.replace(tmp_name, dst)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def prune_empty_dirs(dst_dir: Path) -> int:
    pruned = 0
    if dst_dir.is_dir():
        for d in sorted((p for p in dst_dir.rglob("*") if is_real_dir(p)),
                        key=lambda p: len(p.parts), reverse=True):
            if "__pycache__" in d.relative_to(dst_dir).parts:
                continue
            if not any(d.iterdir()):
                d.rmdir()
                pruned += 1
    return pruned


def apply_plan(plan: SyncPlan) -> int:
    dst_dir = plan.destination
    if plan.replace_destination:
        dst_dir.unlink()
    for relative in plan.removed:
        remove_entry(dst_dir / relative)
    for relative in plan.added + plan.updated:
        copy_file(plan.source_files[relative], dst_dir, dst_dir / relative)
    removed_count = len(plan.removed) + prune_empty_dirs(dst_dir)
    bad = []
    for relative in plan.source_files:
        dst = dst_dir / relative
        if dst.is_symlink() or not dst.is_file() or sha256(dst) != plan.source_hashes[relative]:
            bad.append(relative)
    print(f"{dst_dir.name}: added {len(plan.added)}, updated {len(plan.updated)}, removed {removed_count}"
          + (f", VERIFY FAILED: {bad}" if bad else ""))
    return len(bad)


def report_check(plan: SyncPlan) -> bool:
    if plan.replace_destination:
        removed_count = 1
    else:
        removed_count = len(plan.removed) + len(prunable_dirs(plan.destination, plan.source_files))
    added_count = len(plan.added)
    updated_count = len(plan.updated)
    if added_count or updated_count or removed_count:
        print(f"{plan.destination.name}: differs (added {added_count}, updated {updated_count}, removed {removed_count})")
        return False
    print(f"{plan.destination.name}: OK")
    return True


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Deploy the skills into a skills directory.")
    parser.add_argument(
        "--target", default=None,
        help="destination skills directory (default: .agents/skills under the current directory)",
    )
    parser.add_argument(
        "--check", action="store_true",
        help="write nothing; exit 1 when any difference is found",
    )
    return parser.parse_args()


def validate_target(target: str | None, src_root: Path) -> Path:
    if target:
        target_root = Path(target).expanduser()
    else:
        target_root = Path.cwd() / ".agents" / "skills"
    if not target_root.is_absolute():
        target_root = Path.cwd() / target_root
    node = Path(target_root.anchor)
    for part in target_root.parts[1:]:
        node = node / part
        if node.is_symlink():
            raise SkillBlocked(f"target path contains a symbolic link: {node}")
    src_resolved_root = src_root.resolve()
    target_resolved = target_root.resolve()
    if target_resolved == src_resolved_root or src_resolved_root in target_resolved.parents:
        raise SkillBlocked(f"target is inside the source skills directory: {target_root}")
    return target_root


def finish(check: bool, success: bool) -> int:
    prefix = "INSTALL CHECK: " if check else "INSTALL: "
    print(prefix + ("OK" if success else "NG"))
    return 0 if success else 1


def main() -> int:
    args = parse_args()
    src_root = Path(__file__).resolve().parent / "skills"
    if not src_root.is_dir():
        print(f"skills directory not found: {src_root}")
        return finish(False, False)
    if src_root.is_symlink():
        print(f"skills directory is a symbolic link: {src_root}")
        return finish(args.check, False)
    try:
        target_root = validate_target(args.target, src_root)
    except SkillBlocked as error:
        print(error)
        return finish(args.check, False)

    plans = []
    blocked = False
    differs = False
    for skill in sorted(entry for entry in src_root.iterdir() if entry.name != "__pycache__"):
        try:
            if skill.is_symlink():
                raise SkillBlocked(f"source skill is a symbolic link: {skill}")
            if not skill.is_dir():
                continue
            plan, conflicts = plan_skill(skill, target_root, args.check)
        except SkillBlocked as error:
            print(f"{skill.name}: stopped: {error}")
            blocked = True
            continue
        if args.check:
            if not report_check(plan):
                differs = True
        else:
            for conflict in conflicts:
                print(f"{skill.name}: stopped: {conflict}")
                blocked = True
            plans.append(plan)

    if args.check:
        return finish(True, not differs and not blocked)
    if blocked:
        return finish(False, False)
    failures = sum(apply_plan(plan) for plan in plans)
    return finish(False, failures == 0)


if __name__ == "__main__":
    sys.exit(main())

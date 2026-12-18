#!/usr/bin/env python3
"""Validate YAML spec items: schema, duplicate IDs, filename, links, coverage.
Usage: python3 validate.py [specs_folder]
Exit 0 = OK, 1 = errors found. Warnings do not fail.
"""
import base64
import datetime
import hashlib
import json
import pathlib
import re
import sys

# Keep stdio in UTF-8 on every platform: on Windows the default
# console encoding (cp932) garbles the Japanese output (#475).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:
        pass
from collections import Counter

import yaml
from jsonschema import Draft202012Validator


class UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that raises on duplicate mapping keys (PyYAML normally overwrites silently)."""

def _unique_mapping(loader, node, deep=False):
    keys = []
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            dup = key in keys
        except TypeError:
            dup = False
        if dup:
            raise ValueError(f"duplicate key: {key!r} at line {key_node.start_mark.line + 1}")
        keys.append(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=deep)

UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)

def load_yaml(path):
    return yaml.load(path.read_text(encoding="utf-8"), Loader=UniqueKeyLoader)

root = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parents[2]
if not (root / "yaml").is_dir():
    print(f"ERROR: {root}/yaml not found (the split layout specs/yaml + specs/markdown is required)")
    sys.exit(1)
root = root / "yaml"
specs = root

def _pfile(name):
    return root / "_project" / name

SKIP_DIRS = {"_project", "_schemas", "_templates", "tools", "generated", "_plans"}
SKIP_FILES = {"project.yaml", "glossary.yaml", "params.yaml", "errors.yaml", "logs.yaml", "systems.yaml", "metrics.yaml", "calendars.yaml", "design.yaml", "notifications.yaml"}

errors: list[str] = []
warnings: list[str] = []

items: dict = {}
for p in sorted(specs.rglob("*.yaml")):
    rel_dirs = p.relative_to(specs).parts[:-1]
    if not SKIP_DIRS.isdisjoint(rel_dirs) or p.name in SKIP_FILES:
        continue
    try:
        data = load_yaml(p)
    except Exception as e:
        errors.append(f"{p.relative_to(root)}: YAML parse error: {e}")
        continue
    if not isinstance(data, dict) or "id" not in data:
        errors.append(f"{p.relative_to(root)}: missing id")
        continue
    iid = data["id"]
    if not isinstance(iid, str):
        errors.append(f"{p.relative_to(root)}: id must be a string")
        continue
    if iid in items:
        errors.append(f"{iid}: duplicate id ({items[iid]['path']} and {p.relative_to(root)})")
    if p.stem != iid:
        errors.append(f"{p.relative_to(root)}: filename does not match id {iid}")
    items[iid] = {"data": data, "path": str(p.relative_to(root))}

# component membership: the allowed set is defined by the project itself
proj_file = _pfile("project.yaml")
if proj_file.exists():
    try:
        proj = load_yaml(proj_file) or {}
        allowed = {cid for c in (proj.get("components") or []) if (cid := (c.get("id") if isinstance(c, dict) else c)) is not None}
        if allowed:
            for iid, it in items.items():
                comp = it["data"].get("component")
                if comp is not None and comp not in allowed:
                    errors.append(f"{iid}: component '{comp}' is not defined in project.yaml components {sorted(allowed)}")
    except Exception as e:
        warnings.append(f"project.yaml: could not read components: {e}")

# applicability: the per-type decisions (apply / skip / undecided) recorded
# in project.yaml must be well-formed; checkup compares them with reality
APPLICABILITY_DECISIONS = ("apply", "skip", "undecided")
VERIFICATION_METHODS = ("test", "inspection", "analysis", "demonstration")
LINK_TYPES = ("satisfies", "verifies", "derives", "refines", "uses")
CONNECTIVES = ("かつ", "および", "または", "もしくは")
EARS_PATTERNS = ("ubiquitous", "event-driven", "state-driven", "optional", "unwanted")
RULE_ID_PREFIXES = {"ubiquitous": "U", "event-driven": "E", "state-driven": "S", "optional": "O", "unwanted": "X"}
SCREEN_RULE_CATEGORIES = ("operation", "display", "appearance", "state")
SCREEN_RULE_ID_PREFIXES = {"operation": "OP", "display": "DP", "appearance": "AP", "state": "ST"}
DEFAULT_TYPE_CODES = ["REQ", "SPEC", "FLOW", "SCR", "IF", "DATA", "PDATA", "NFR", "PERM", "STATE", "JOB", "DEP", "OPS", "DES", "DDES", "DEC", "TEST", "POL"]
if proj_file.exists():
    try:
        proj = load_yaml(proj_file) or {}
    except Exception:
        proj = {}
    if isinstance(proj, dict) and proj.get("applicability") is not None:
        _idr = proj.get("id_rules")
        _codes = _idr.get("types") if isinstance(_idr, dict) else None
        known_codes = [c for c in _codes if isinstance(c, str)] if isinstance(_codes, list) and _codes else DEFAULT_TYPE_CODES
        app = proj.get("applicability")
        if not isinstance(app, list):
            errors.append("project.yaml: applicability must be a list of {type, decision} entries")
        else:
            seen_codes = []
            for i, entry in enumerate(app):
                if not isinstance(entry, dict):
                    errors.append(f"project.yaml: applicability[{i}] must be a mapping with type and decision")
                    continue
                code = entry.get("type")
                if not isinstance(code, str) or code not in known_codes:
                    errors.append(f"project.yaml: applicability[{i}] type {code!r} is not one of the type codes {known_codes}")
                elif code in seen_codes:
                    errors.append(f"project.yaml: applicability has a duplicate entry for type {code}")
                else:
                    seen_codes.append(code)
                if entry.get("decision") not in APPLICABILITY_DECISIONS:
                    errors.append(f"project.yaml: applicability[{i}] decision {entry.get('decision')!r} must be one of {list(APPLICABILITY_DECISIONS)}")
                if "reason" in entry and not isinstance(entry["reason"], str):
                    errors.append(f"project.yaml: applicability[{i}] reason must be a string")

# review_policy: how strict review is, decided from who uses the
# system (#676). Optional; unset projects keep working and checkup
# guides the decision instead of validate failing them.
REVIEW_AUDIENCES = ("personal", "limited", "public")
if proj_file.exists():
    try:
        proj = load_yaml(proj_file) or {}
    except Exception:
        proj = {}
    if isinstance(proj, dict) and proj.get("review_policy") is not None:
        _rp = proj.get("review_policy")
        if not isinstance(_rp, dict):
            errors.append("project.yaml: review_policy must be a mapping with audience")
        else:
            if _rp.get("audience") not in REVIEW_AUDIENCES:
                errors.append(f"project.yaml: review_policy audience {_rp.get('audience')!r} must be one of {list(REVIEW_AUDIENCES)}")
            if "reason" in _rp and not isinstance(_rp["reason"], str):
                errors.append("project.yaml: review_policy reason must be a string")

# reading_start: the optional purpose-based entry links shown at the
# top of the generated index and the browsing HTML home (#583). The
# project picks a few by hand; a target that does not exist would
# strand the first reader, so it is an error here, not a dead link.
READING_START_MAX = 5
if proj_file.exists():
    try:
        proj = load_yaml(proj_file) or {}
    except Exception:
        proj = {}
    if isinstance(proj, dict) and proj.get("reading_start") is not None:
        rs = proj.get("reading_start")
        if not isinstance(rs, list):
            errors.append("project.yaml: reading_start must be a list of {label, target} entries")
        else:
            if len(rs) > READING_START_MAX:
                errors.append(f"project.yaml: reading_start has {len(rs)} entries; keep it to at most {READING_START_MAX} so the entrance stays a short list")
            seen_targets = []
            for i, entry in enumerate(rs):
                if not isinstance(entry, dict):
                    errors.append(f"project.yaml: reading_start[{i}] must be a mapping with label and target")
                    continue
                label = entry.get("label")
                if not isinstance(label, str) or not label.strip():
                    errors.append(f"project.yaml: reading_start[{i}] label must be a non-empty string")
                target = entry.get("target")
                if not isinstance(target, str) or not target.strip():
                    errors.append(f"project.yaml: reading_start[{i}] target must be an item id")
                elif target not in items:
                    errors.append(f"project.yaml: reading_start[{i}] target {target!r} does not exist")
                elif target in seen_targets:
                    errors.append(f"project.yaml: reading_start has a duplicate entry for {target}")
                else:
                    seen_targets.append(target)
                    if items[target]["data"].get("status") == "deprecated":
                        warnings.append(f"project.yaml: reading_start[{i}] target {target} is deprecated")

# schema check (types with a dedicated schema file). Registry and
# project schemas live in the same folder but are not item types:
# their file names carry a registry- prefix (design would collide
# with the design item schema) or are project.schema.json, and they
# validate the _project files below instead of items.
schema_by_type = {}
schema_by_project_file = {}
sdir = specs / "_schemas"
for f in sorted(sdir.glob("*.schema.json")):
    _name = f.name.split(".")[0]
    _validator = Draft202012Validator(json.loads(f.read_text(encoding="utf-8")))
    if _name.startswith("registry-"):
        schema_by_project_file[_name[len("registry-"):] + ".yaml"] = _validator
    elif _name == "project":
        schema_by_project_file["project.yaml"] = _validator
    else:
        schema_by_type[_name] = _validator
for iid, it in items.items():
    _t = it["data"].get("type")
    v = schema_by_type.get(_t) if isinstance(_t, str) else None
    if v is None:
        errors.append(f"{iid}: unknown type {_t!r} (no schema in _schemas)")
    else:
        for err in sorted(v.iter_errors(it["data"]), key=lambda e: e.path):
            errors.append(f"{iid}: schema: {err.message} at {list(err.path)}")

# registry and project files: schema check on top of the registry
# reference checks below (required keys, duplicates, references),
# which stay in place. A file that cannot be parsed is reported by
# those checks (glossary has none, so report it here).
for _fname, _v in sorted(schema_by_project_file.items()):
    _f = _pfile(_fname)
    if not _f.exists():
        continue
    try:
        _data = load_yaml(_f)
    except Exception as e:
        if _fname in ("glossary.yaml", "project.yaml"):
            errors.append(f"{_fname}: cannot be parsed ({e})")
        continue
    if _data is None:
        _data = {}
    for err in sorted(_v.iter_errors(_data), key=lambda e: e.path):
        errors.append(f"{_fname}: schema: {err.message} at {list(err.path)}")

# open questions and vague wording: unresolved issues must block approval
VAGUE_WORDS = ["速やかに", "適宜", "なるべく", "原則として", "必要に応じて", "適切に", "十分に", "すぐに", "など", "柔軟に", "効率的に", "可能な限り", "できるだけ", "適当", "相当な", "相当の", "大幅", "効果的に", "円滑に", "スムーズに", "簡単に", "容易に", "手軽に", "使いやすく", "素早く", "迅速に", "高速に", "柔軟な", "頻繁に", "時々", "多くの場合", "場合によっては", "おおむね", "大量", "随時", "状況に応じて", "場合に応じて", "必要があれば", "可能であれば", "できれば", "望ましい", "努める", "基本的に", "極力", "早めに", "等々"]
def _strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, list):
        for x in v:
            yield from _strings(x)
    elif isinstance(v, dict):
        for x in v.values():
            yield from _strings(x)
for iid, it in items.items():
    oq = it["data"].get("open_questions") or []
    if oq and it["data"].get("status") == "approved":
        errors.append(f"{iid}: approved item has {len(oq)} open question(s); resolve them or return the item to draft")
    elif oq:
        warnings.append(f"{iid}: has {len(oq)} open question(s)")
    for pc in (it["data"].get("pending_confirmations") or []):
        if isinstance(pc, dict):
            _missing = [f for f in ("what", "owner", "evidence", "blocks") if not pc.get(f)]
            if _missing:
                warnings.append(f"{iid}: pending confirmation lacks {'/'.join(_missing)}: {pc.get('what') or '(no what)'}")
            # Optional feasibility-check fields (#628): how the
            # check is done, what happens if it fails, and by
            # when. When present they must be usable text.
            for _f in ("how", "fallback"):
                if _f in pc and not (isinstance(pc[_f], str) and pc[_f].strip()):
                    warnings.append(f"{iid}: pending confirmation {_f} must be a non-empty string: {pc.get('what') or '(no what)'}")
            # due is a date: YAML reads an unquoted YYYY-MM-DD as
            # a date object, so accept that as well as text such
            # as a milestone name.
            if "due" in pc and not (isinstance(pc["due"], (datetime.date, datetime.datetime))
                                    or (isinstance(pc["due"], str) and pc["due"].strip())):
                warnings.append(f"{iid}: pending confirmation due must be a date or non-empty string: {pc.get('what') or '(no what)'}")
    rules = it["data"].get("rules")
    if isinstance(rules, list):
        errors.append(f"{iid}: rules must be grouped by pattern (a mapping from the pattern name to its rules); the flat list form is no longer accepted (477)")
    if isinstance(rules, dict):
        _groups = list(EARS_PATTERNS) + ["plain"]
        for _g in rules:
            if _g not in _groups:
                errors.append(f"{iid}: rules group {_g!r} must be one of {_groups}")
            elif not isinstance(rules[_g], list):
                errors.append(f"{iid}: rules group {_g!r} must be a list of rules")
        _flat = []
        for _g in _groups:
            _grules = rules.get(_g)
            if isinstance(_grules, list):
                _flat += [r for r in _grules if isinstance(r, dict)]
        for rule in _flat:
            if isinstance(rule.get("text"), str):
                rhits = [w for w in VAGUE_WORDS if w in rule["text"]]
                if rhits:
                    rid = rule.get("id")
                    where = f"rules {rid}" if isinstance(rid, str) and rid else "rules"
                    warnings.append(f"{iid}: possibly vague wording in {where}: {', '.join(rhits)}")
                _found = [w for w in CONNECTIVES if w in rule["text"]]
                if sum(rule["text"].count(w) for w in CONNECTIVES) >= 2:
                    rid = rule.get("id")
                    where = f"rules {rid}" if isinstance(rid, str) and rid else "rules"
                    warnings.append(f"{iid}: possibly composite condition in {where}: connectives {', '.join(_found)}")
        for rule in _flat:
            if "pattern" in rule:
                rid = rule.get("id")
                where = f"rules {rid}" if isinstance(rid, str) and rid else "rules"
                errors.append(f"{iid}: {where}: pattern is decided by the group; remove the pattern field")
        _pats = [_g for _g in _groups if _g != "plain" and isinstance(rules.get(_g), list) and rules.get(_g)]
        if _pats and "unwanted" not in _pats and not it["data"].get("exceptions"):
            warnings.append(f"{iid}: rules carry patterns but none is unwanted and there are no exceptions; check the abnormal cases are covered")
        if not _pats and isinstance(rules.get("plain"), list) and rules.get("plain"):
            warnings.append(f"{iid}: all rules are in the plain group; check each rule against the EARS patterns before settling for plain")
        # rule ids are numbered per group (477, the numbering
        # scheme itself is from 460): the prefix comes from the
        # group (R for the plain group) and the number counts the
        # rules of that group in order.
        for _g in _groups:
            _grules = rules.get(_g)
            if not isinstance(_grules, list):
                continue
            _prefix = RULE_ID_PREFIXES.get(_g, "R")
            for _n, rule in enumerate(_grules, 1):
                if not isinstance(rule, dict):
                    errors.append(f"{iid}: rules group {_g!r}: each rule must be a mapping with id and text")
                    continue
                _expected = f"{_prefix}{_n}"
                _rid = rule.get("id")
                _where = f"rules {_rid}" if isinstance(_rid, str) and _rid else "rules"
                if _rid != _expected:
                    errors.append(f"{iid}: {_where}: id must be {_expected} (numbered per pattern in source order)")
                if not isinstance(rule.get("text"), str) or not rule["text"]:
                    errors.append(f"{iid}: {_where}: text is required")
    screen_rules = it["data"].get("screen_rules")
    if "screen_rules" in it["data"] and it["data"].get("type") != "screen":
        errors.append(f"{iid}: screen_rules is only for screen items")
    if isinstance(screen_rules, list):
        errors.append(f"{iid}: screen_rules must be grouped by category (a mapping from the category name to its rules); the flat list form is not accepted")
    elif "screen_rules" in it["data"] and not isinstance(screen_rules, dict):
        errors.append(f"{iid}: screen_rules must be a mapping from the category name to its rules")
    if isinstance(screen_rules, dict):
        for _g in screen_rules:
            if _g not in SCREEN_RULE_CATEGORIES:
                errors.append(f"{iid}: screen_rules category {_g!r} must be one of {list(SCREEN_RULE_CATEGORIES)}")
            elif not isinstance(screen_rules[_g], list):
                errors.append(f"{iid}: screen_rules category {_g!r} must be a list of rules")
        for _g in SCREEN_RULE_CATEGORIES:
            _grules = screen_rules.get(_g)
            if not isinstance(_grules, list):
                continue
            _prefix = SCREEN_RULE_ID_PREFIXES[_g]
            for _n, rule in enumerate(_grules, 1):
                if not isinstance(rule, dict):
                    errors.append(f"{iid}: screen_rules category {_g!r}: each rule must be a mapping with id and text")
                    continue
                _rid = rule.get("id")
                _where = f"screen_rules {_rid}" if isinstance(_rid, str) and _rid else "screen_rules"
                _extra = sorted(str(k) for k in rule if k not in ("id", "text"))
                if _extra:
                    errors.append(f"{iid}: {_where}: unknown key(s) {', '.join(_extra)}; a screen rule carries only id and text")
                _expected = f"{_prefix}{_n}"
                if _rid != _expected:
                    errors.append(f"{iid}: {_where}: id must be {_expected} (numbered per category in source order)")
                if not isinstance(rule.get("text"), str) or not rule["text"].strip():
                    errors.append(f"{iid}: {_where}: text is required")
                elif isinstance(rule.get("text"), str):
                    rhits = [w for w in VAGUE_WORDS if w in rule["text"]]
                    if rhits:
                        warnings.append(f"{iid}: possibly vague wording in {_where}: {', '.join(rhits)}")
                    _found = [w for w in CONNECTIVES if w in rule["text"]]
                    if sum(rule["text"].count(w) for w in CONNECTIVES) >= 2:
                        warnings.append(f"{iid}: possibly composite condition in {_where}: connectives {', '.join(_found)}")
    _vague_src = {k: v for k, v in it["data"].items() if k not in ("rules", "screen_rules")
                  and not (it["data"].get("type") == "specification" and k == "examples")}
    hits = [w for w in VAGUE_WORDS if any(w in s for s in _strings(_vague_src))]
    if hits:
        warnings.append(f"{iid}: possibly vague wording: {', '.join(hits)}")

# abolished field: a specification's examples (the decision table)
# were abolished (#624); a leftover examples field is not an error,
# but it no longer renders, so warn and ask for its removal
for iid, it in items.items():
    if it["data"].get("type") == "specification" and "examples" in it["data"]:
        warnings.append(f"{iid}: field 'examples' is abolished for specifications and no longer renders; remove it")
# duplicate overview text: the same overview repeated across items
# of one type is boilerplate that tells the reader nothing in a
# list (#626; every TEST overview was the same sentence in a real
# project). The overview is the text the list shows -- summary when
# present, otherwise description, the same choice as the generated
# pages -- so a shared description under distinct summaries does
# not warn, and boilerplate split across the two fields still
# does. Warn once per duplicated text, never error: an existing
# project keeps building, and the writer decides. Grouping is
# within one type, because the list view is per type and the same
# sentence across types can be a deliberate mirror; deprecated
# items are history and do not count.
_overviews = {}
for iid, it in items.items():
    _data = it["data"]
    if _data.get("status") == "deprecated":
        continue
    _value = _data.get("summary")
    if not (isinstance(_value, str) and _value.strip()):
        _value = _data.get("description")
    if isinstance(_value, str):
        _normalized = " ".join(_value.split())
        if _normalized:
            _overviews.setdefault((_data.get("type"), _normalized), []).append(iid)
for (_type, _text), _ids in sorted(_overviews.items(),
                                   key=lambda kv: (str(kv[0][0]), kv[1])):
    if len(_ids) > 1:
        _shown = _text if len(_text) <= 60 else _text[:60] + "…"
        warnings.append(
            f"{', '.join(sorted(_ids))}: duplicate overview text shared by "
            f"{len(_ids)} {_type} items; write each item's own overview "
            f"instead of boilerplate: {_shown}")
# verification method: defined on requirements and specifications;
# when recorded there, it must be one of the four
for iid, it in items.items():
    vm = it["data"].get("verification_method")
    if vm is not None and it["data"].get("type") in ("requirement", "specification") and vm not in VERIFICATION_METHODS:
        errors.append(f"{iid}: verification_method {vm!r} must be one of {list(VERIFICATION_METHODS)}")
# data id prefix: the layer decides the prefix -- physical data is
# PDATA, logical data (an omitted layer counts as logical) is DATA,
# so the layer is visible from the id alone (442)
for iid, it in items.items():
    if it["data"].get("type") == "data" and isinstance(iid, str):
        _prefix = iid.split("-", 1)[0]
        _layer = it["data"].get("layer")
        if _layer == "physical":
            if _prefix != "PDATA":
                errors.append(f"{iid}: physical data must use a PDATA id")
        elif _layer in (None, "logical"):
            if _prefix != "DATA":
                errors.append(f"{iid}: logical data must use a DATA id")
# flow branches: a stage may branch to another stage of the same
# flow, or to the reserved end marker. The target must exist, and
# duplicated stage names make a target ambiguous (444)
for iid, it in items.items():
    if it["data"].get("type") != "flow":
        continue
    _stages = it["data"].get("stages")
    if not isinstance(_stages, list):
        continue
    _names = [str(_s.get("name")) for _s in _stages if isinstance(_s, dict) and _s.get("name") not in (None, "")]
    if "終了" in _names:
        warnings.append(f"{iid}: a stage is named '終了', which is also the reserved branch target for the end of the flow")
    for _s in _stages:
        if not isinstance(_s, dict):
            continue
        _br = _s.get("branches")
        if _br is None:
            continue
        if not isinstance(_br, list) or any(not isinstance(_b, dict) or not isinstance(_b.get("condition"), str) or not isinstance(_b.get("to"), str) for _b in _br):
            errors.append(f"{iid}: branches of stage {_s.get('name')!r} must be a list of entries with a condition and a to")
            continue
        for _b in _br:
            if _b["to"] == "終了":
                continue
            if _names.count(_b["to"]) == 0:
                errors.append(f"{iid}: branch target {_b['to']!r} of stage {_s.get('name')!r} is not a stage of this flow")
            elif _names.count(_b["to"]) > 1:
                errors.append(f"{iid}: branch target {_b['to']!r} of stage {_s.get('name')!r} is ambiguous: the stage name is used more than once")
# suspect flags: a downstream item flagged for re-confirmation after an
# upstream item changed. The reference must resolve; a flag from an item
# that is not an upstream link is suspect itself, so it only warns.
for iid, it in items.items():
    sus = it["data"].get("suspect")
    if sus is None:
        continue
    if not isinstance(sus, list) or any(not isinstance(e, dict) or not isinstance(e.get("item"), str) for e in sus):
        errors.append(f"{iid}: suspect must be a list of entries with an item id")
        continue
    upstream = {str(x) for x in ((it["data"].get("links") or {}).get("upstream") or [])}
    seen_from = set()
    for e in sus:
        ref = e["item"]
        if ref not in items:
            errors.append(f"{iid}: suspect refers to unknown item {ref}")
        elif ref not in upstream:
            warnings.append(f"{iid}: suspect refers to {ref}, which is not in its upstream links")
        if ref in seen_from:
            warnings.append(f"{iid}: duplicate suspect entry for {ref}")
        seen_from.add(ref)
# link types (TIM): an optional mapping from a linked item's id to the
# kind of that link. The reference must resolve and the kind must be
# one of the defined set; an entry naming an item the item does not
# link to only warns, like a suspect flag from a non-upstream item.
for iid, it in items.items():
    lt = it["data"].get("link_types")
    if lt is None:
        continue
    if not isinstance(lt, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in lt.items()):
        errors.append(f"{iid}: link_types must be a mapping of item id to link type")
        continue
    _links = it["data"].get("links") or {}
    linked = {str(x) for x in (_links.get("upstream") or [])} | {str(x) for x in (_links.get("downstream") or [])}
    for ref, kind in lt.items():
        if ref not in items:
            errors.append(f"{iid}: link_types refers to unknown item {ref}")
        elif ref not in linked:
            warnings.append(f"{iid}: link_types entry {ref} is not in its links")
        if kind not in LINK_TYPES:
            errors.append(f"{iid}: link type {kind!r} for {ref} must be one of {list(LINK_TYPES)}")

# approval record: approved items must say who approved and when
for iid, it in items.items():
    st = it["data"].get("status")
    by, at = it["data"].get("approved_by"), it["data"].get("approved_at")
    if st == "approved" and (not by or not at):
        errors.append(f"{iid}: approved item has no approval record (approved_by / approved_at)")
    elif st in ("draft", "review") and (by or at):
        warnings.append(f"{iid}: approval record present on a {st} item; clear it until approval")

# approval hash (#560): approved_hash records the item's meaning at
# approval time (approval.py record). A mismatch means the meaning
# changed after approval and needs re-approval; that is a judgment
# warning, not an error, because the change may be the approved
# revision whose re-recording is still pending. No hash recorded is
# not warned about, so older projects are not flooded. Keep this
# hash in sync with approval.py / checkup.py / build_html.py.
_APPROVAL_EXCLUDED = {"status", "version", "updated", "approved_by",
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
    payload = {k: norm(v) for k, v in data.items() if k not in _APPROVAL_EXCLUDED}
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
for iid, it in items.items():
    st = it["data"].get("status")
    recorded = it["data"].get("approved_hash")
    if recorded is None:
        continue
    if not isinstance(recorded, str):
        errors.append(f"{iid}: approved_hash must be a string (record it with approval.py record)")
    elif st == "approved" and recorded != _approval_hash(it["data"]):
        warnings.append(f"{iid}: meaning changed after approval (approved_hash mismatch); if this is an approved change-proposal diff reflected as approved, update approved_by/approved_at and re-record with approval.py record without re-approval after the post-reflection review confirms it is within scope, if this is an emergency-fix catch-up, get post-approval and then update approved_by/approved_at and re-record with approval.py record; otherwise update the change proposal (only if nothing has been reflected yet or the reflected part was reverted) or create a separate change proposal for the additional diff and get it approved, or revert the excess, before re-recording")
    elif st in ("draft", "review"):
        warnings.append(f"{iid}: approved_hash present on a {st} item; clear it until approval")

def load_registry(fname, key, required):
    """Load a registry file strictly. A registry that exists but cannot be
    parsed, has a non-mapping root, a non-list section, or entries missing
    required keys is an error - never silently an empty registry."""
    f = _pfile(fname)
    try:
        reg = load_yaml(f)
    except Exception as e:
        errors.append(f"{fname}: cannot be parsed ({e})")
        return []
    if not isinstance(reg, dict):
        errors.append(f"{fname}: root must be a mapping")
        return []
    rows = reg.get(key) or []
    if not isinstance(rows, list):
        errors.append(f"{fname}: '{key}' must be a list")
        return []
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            errors.append(f"{fname}: {key}[{i}] must be a mapping")
            continue
        for k in required:
            if row.get(k) is None:
                errors.append(f"{fname}: {key}[{i}] is missing required key '{k}'")
    return rows

def check_registry_references(
    fname: str, section: str, required: tuple[str, ...], field: str, *,
    entry_label: str, unknown_label: str, duplicate_label: str | None = None,
    missing_is_empty: bool = False,
) -> None:
    # A missing registry file normally skips the check (the legacy
    # root location is not read, and older projects may not have
    # deployed the file yet). The notifications registry is new, so
    # no project relies on that leniency for it: references without
    # the file are unknown events.
    if not _pfile(fname).exists() and not missing_is_empty:
        return
    names = []
    rows = load_registry(fname, section, required) if _pfile(fname).exists() else []
    for row in rows:
        name = row.get(required[0]) if isinstance(row, dict) else None
        if name:
            if name in names:
                errors.append(f"{fname}: duplicate {duplicate_label or entry_label} {name}")
            names.append(name)

    used = set()
    for iid, item in items.items():
        refs = item["data"].get(field)
        for name in refs if isinstance(refs, list) else []:
            if not isinstance(name, str):
                continue
            used.add(name)
            if name not in names:
                errors.append(f"{iid}: {field} references unknown {unknown_label} {name}")
    for name in names:
        if name not in used:
            warnings.append(f"{fname}: {entry_label} {name} is not referenced by any item")


check_registry_references(
    "params.yaml", "parameters", ("name", "value"), "uses_params",
    entry_label="parameter", unknown_label="parameter", duplicate_label="parameter name",
)

# state transitions must stay within the declared states, and the
# initial state must be one of them; the schema also requires a
# non-empty states list, so a missing list is caught twice
for iid, it in items.items():
    if it["data"].get("type") == "state":
        _states = it["data"].get("states") or []
        _transitions = it["data"].get("transitions") or []
        if _transitions and not _states:
            errors.append(f"{iid}: transitions are present but states is empty or missing")
        _initial = it["data"].get("initial_state")
        if _initial and _states and _initial not in _states:
            errors.append(f"{iid}: initial_state '{_initial}' is not in states")
        for _tr in _transitions:
            if isinstance(_tr, dict):
                for _k in ("from", "to"):
                    if _states and _tr.get(_k) not in _states:
                        errors.append(f"{iid}: transition {_k} '{_tr.get(_k)}' is not in states")

check_registry_references(
    "errors.yaml", "errors", ("code", "message"), "error_codes",
    entry_label="error code", unknown_label="code",
)
check_registry_references(
    "logs.yaml", "logs", ("event", "level"), "log_events",
    entry_label="log event", unknown_label="event",
)
check_registry_references(
    "metrics.yaml", "metrics", ("name", "meaning"), "metric_events",
    entry_label="metric event", unknown_label="metric",
)
check_registry_references(
    "notifications.yaml", "notifications", ("event", "channel", "message"), "notification_events",
    entry_label="notification event", unknown_label="notification",
    missing_is_empty=True,
)

# systems registry: interface participants must reference registered systems
_sys_names = []
if _pfile("systems.yaml").exists():
    for row in load_registry("systems.yaml", "systems", ("system_id", "name")):
        _n = row.get("system_id") if isinstance(row, dict) else None
        if _n:
            if _n in _sys_names:
                errors.append(f"systems.yaml: duplicate system {_n}")
            _sys_names.append(_n)
_sys_used = set()
for iid, item in items.items():
    if item["data"].get("type") != "interface":
        continue
    for _p in item["data"].get("participants") or []:
        if isinstance(_p, dict) and _p.get("system"):
            _sys_used.add(_p["system"])
            if _p["system"] not in _sys_names:
                errors.append(f"{iid}: participants references unknown system {_p['system']}")
for _n in _sys_names:
    if _n not in _sys_used:
        warnings.append(f"systems.yaml: system {_n} is not referenced by any item")

# calendars registry: job calendar_ref must reference a registered calendar
_cal_keys = []
_cal_ids = []
if _pfile("calendars.yaml").exists():
    for row in load_registry("calendars.yaml", "calendars", ("calendar_id", "version", "name")):
        _cid = row.get("calendar_id") if isinstance(row, dict) else None
        _ver = row.get("version") if isinstance(row, dict) else None
        if _cid:
            if (_cid, _ver) in _cal_keys:
                errors.append(f"calendars.yaml: duplicate calendar {_cid} version {_ver}")
            _cal_keys.append((_cid, _ver))
            if _cid not in _cal_ids:
                _cal_ids.append(_cid)
_cal_used = set()
for iid, item in items.items():
    if item["data"].get("type") != "job":
        continue
    _ref = item["data"].get("calendar_ref")
    if isinstance(_ref, str) and _ref:
        _cal_used.add(_ref)
        if _ref not in _cal_ids:
            errors.append(f"{iid}: calendar_ref references unknown calendar {_ref}")
for _cid in _cal_ids:
    if _cid not in _cal_used:
        warnings.append(f"calendars.yaml: calendar {_cid} is not referenced by any item")

# design tokens registry: token names must be unique (kind and value are
# required, enforced by load_registry). A design item's design_rules
# reference tokens by name (#670); an unknown name is an error, like the
# other registry references. A missing registry file skips the check,
# matching the older registries, so projects that have not deployed
# design.yaml yet are not flooded.
_tok_names = []
if _pfile("design.yaml").exists():
    for row in load_registry("design.yaml", "tokens", ("name", "kind", "value")):
        _n = row.get("name") if isinstance(row, dict) else None
        if _n:
            if _n in _tok_names:
                errors.append(f"design.yaml: duplicate token {_n}")
            _tok_names.append(_n)
    for iid, item in items.items():
        _rules = item["data"].get("design_rules")
        for _rule in _rules if isinstance(_rules, list) else []:
            _tokens = _rule.get("tokens") if isinstance(_rule, dict) else None
            for _name in _tokens if isinstance(_tokens, list) else []:
                if isinstance(_name, str) and _name not in _tok_names:
                    errors.append(f"{iid}: design_rules references unknown design token {_name}")

# layout figures: each referenced file must exist under the source tree,
# stay inside it, and carry a binding note (what in the figure is binding).
# layout is one mapping (the original single-figure form, still accepted)
# or a list of mappings, one per state ({state, file, binding}).
for iid, item in items.items():
    _lay = item["data"].get("layout")
    if _lay is None:
        continue
    _entries = _lay if isinstance(_lay, list) else [_lay]
    if not _entries:
        errors.append(f"{iid}: layout must be a mapping or a non-empty list of mappings with a file path")
        continue
    for _entry in _entries:
        if not isinstance(_entry, dict) or not isinstance(_entry.get("file"), str) or not _entry.get("file"):
            errors.append(f"{iid}: layout must be a mapping or a list of mappings with a file path")
            continue
        if "state" in _entry and not isinstance(_entry["state"], str):
            errors.append(f"{iid}: layout state must be a string")
            continue
        if isinstance(_lay, list) and not (isinstance(_entry.get("state"), str) and _entry["state"].strip()):
            warnings.append(f"{iid}: layout figure has no state name （状態名）: {_entry['file']}")
        _rel = _entry["file"]
        _target = (specs / _rel).resolve()
        if specs.resolve() not in _target.parents and _target != specs.resolve():
            errors.append(f"{iid}: layout file {_rel} is outside the source tree")
            continue
        if not _target.is_file():
            errors.append(f"{iid}: layout file not found: {_rel}")
            continue
        if _target.suffix != ".svg":
            errors.append(f"{iid}: layout file must be an SVG: {_rel}")
            continue
        # Figures belong under assets/ (the guide's canonical place);
        # older deployed tools only collect images from assets/, so a
        # figure elsewhere could silently vanish from the viewing
        # HTML. Warn, do not error: existing projects keep working.
        _parts = _target.relative_to(specs.resolve()).parts
        if _parts[0] != "assets" and _parts[:2] != ("_project", "assets"):
            warnings.append(f"{iid}: layout figure is outside assets （図は specs/yaml/assets/ に置く）: {_rel}")
        if not _entry.get("binding"):
            warnings.append(f"{iid}: layout has no binding note （拘束範囲）: {_rel}")
        _svg = _target.read_text(encoding="utf-8", errors="ignore")
        if 'href="http' in _svg or 'src="http' in _svg or "@import" in _svg:
            warnings.append(f"{iid}: layout figure {_rel} references external resources")

# job structure: completion_check refs and job_dependencies must resolve
for iid, item in items.items():
    if item["data"].get("type") != "job":
        continue
    _cc = item["data"].get("completion_check")
    if isinstance(_cc, dict):
        if "refs" in _cc and not isinstance(_cc["refs"], list):
            errors.append(f"{iid}: completion_check refs must be a list")
        for _r in _cc.get("refs") or [] if isinstance(_cc.get("refs"), list) else []:
            if not isinstance(_r, str):
                continue
            if _r not in items:
                errors.append(f"{iid}: completion_check references unknown item {_r}")
            elif items[_r]["data"].get("type") not in ("specification", "data"):
                errors.append(f"{iid}: completion_check references {_r} which is not a specification or data item")
    for _dep in item["data"].get("job_dependencies") or []:
        if isinstance(_dep, dict) and isinstance(_dep.get("job_ref"), str) and _dep["job_ref"]:
            _jr = _dep["job_ref"]
            if _jr == iid:
                errors.append(f"{iid}: job_dependencies references itself")
            elif _jr not in items:
                errors.append(f"{iid}: job_dependencies references unknown item {_jr}")
            elif items[_jr]["data"].get("type") != "job":
                errors.append(f"{iid}: job_dependencies references {_jr} which is not a job item")

# logs registry: common_fields, when present, must be a list of field names.
# An event may also carry a message template (#635); when present it must
# be a string, and a {field} placeholder that matches neither the event's
# fields nor common_fields warns (a typo there would print literally),
# without failing: a project may use another placeholder syntax.
if _pfile("logs.yaml").exists():
    try:
        _logs_doc = load_yaml(_pfile("logs.yaml"))
    except Exception:
        _logs_doc = None
    if isinstance(_logs_doc, dict):
        _cfv = _logs_doc.get("common_fields")
        if _cfv is not None and (not isinstance(_cfv, list) or any(not isinstance(x, str) for x in _cfv)):
            errors.append("logs.yaml: common_fields must be a list of field names")
            _cfv = []
        _common = set(_cfv) if isinstance(_cfv, list) else set()
        _rows = _logs_doc.get("logs")
        if isinstance(_rows, list):
            for _row in _rows:
                if not isinstance(_row, dict) or "message" not in _row:
                    continue
                _msg = _row["message"]
                if not isinstance(_msg, str):
                    errors.append(f"logs.yaml: message of {_row.get('event')} must be a string")
                    continue
                _known = set(_common)
                if isinstance(_row.get("fields"), list):
                    _known |= {x for x in _row["fields"] if isinstance(x, str)}
                for _ph in re.findall(r"\{([^{}]+)\}", _msg):
                    if _ph.strip() not in _known:
                        warnings.append(
                            f"logs.yaml: message of {_row.get('event')} embeds {{{_ph}}}, "
                            "which is not in its fields or common_fields")

# notifications registry: a {field} placeholder in the subject or
# message template that is not in the entry's fields warns, mirroring
# the log message check above (a typo would be sent literally).
if _pfile("notifications.yaml").exists():
    try:
        _ntf_doc = load_yaml(_pfile("notifications.yaml"))
    except Exception:
        _ntf_doc = None
    if isinstance(_ntf_doc, dict):
        _rows = _ntf_doc.get("notifications")
        if isinstance(_rows, list):
            for _row in _rows:
                if not isinstance(_row, dict):
                    continue
                _known = {x for x in _row.get("fields") if isinstance(x, str)} \
                    if isinstance(_row.get("fields"), list) else set()
                for _key in ("subject", "message"):
                    _msg = _row.get(_key)
                    if _msg is None:
                        continue
                    if not isinstance(_msg, str):
                        errors.append(f"notifications.yaml: {_key} of {_row.get('event')} must be a string")
                        continue
                    for _ph in re.findall(r"\{([^{}]+)\}", _msg):
                        if _ph.strip() not in _known:
                            warnings.append(
                                f"notifications.yaml: {_key} of {_row.get('event')} embeds {{{_ph}}}, "
                                "which is not in its fields")

# data authority: the master system and the correction route must exist
for iid, item in items.items():
    if item["data"].get("type") != "data":
        continue
    _auth = item["data"].get("authority")
    if not isinstance(_auth, dict):
        continue
    if _auth.get("system_ref") and _auth["system_ref"] not in _sys_names:
        errors.append(f"{iid}: authority references unknown system {_auth['system_ref']}")
    if _auth.get("write_via_ref") and _auth["write_via_ref"] not in items:
        errors.append(f"{iid}: authority references unknown item {_auth['write_via_ref']}")
    elif _auth.get("write_via_ref") and items[_auth["write_via_ref"]]["data"].get("type") not in ("interface", "flow"):
        errors.append(f"{iid}: authority write_via_ref {_auth['write_via_ref']} is not an interface or flow item")

# interface mapping/lifecycle: referenced items must exist
for iid, item in items.items():
    if item["data"].get("type") != "interface":
        continue
    _mp = item["data"].get("mapping")
    if isinstance(_mp, dict):
        for _k in ("source_ref", "target_ref"):
            if _mp.get(_k) and _mp[_k] not in items:
                errors.append(f"{iid}: mapping references unknown item {_mp[_k]}")
            elif _mp.get(_k) and items[_mp[_k]]["data"].get("type") != "data":
                errors.append(f"{iid}: mapping {_k} {_mp[_k]} is not a data item")
    _lc = item["data"].get("lifecycle")
    if isinstance(_lc, dict) and _lc.get("successor_ref"):
        if _lc["successor_ref"] not in items:
            errors.append(f"{iid}: lifecycle references unknown item {_lc['successor_ref']}")
        elif _lc["successor_ref"] == iid:
            errors.append(f"{iid}: lifecycle successor_ref must not be the item itself")
        elif items[_lc["successor_ref"]]["data"].get("type") != "interface":
            errors.append(f"{iid}: lifecycle successor_ref {_lc['successor_ref']} is not an interface item")

# table references: referenced tables must be existing data items
for iid, item in items.items():
    _trefs = item["data"].get("table_refs")
    if _trefs is None:
        continue
    if not isinstance(_trefs, list):
        errors.append(f"{iid}: table_refs must be a list")
        continue
    for _tr in _trefs:
        if isinstance(_tr, dict) and isinstance(_tr.get("ref"), str) and _tr["ref"]:
            _tref = _tr["ref"]
            if _tref not in items:
                errors.append(f"{iid}: table_refs references unknown item {_tref}")
            elif items[_tref]["data"].get("type") != "data":
                errors.append(f"{iid}: table_refs references {_tref} which is not a data item")

def _link_list(data, rel):
    links = data.get("links")
    if not isinstance(links, dict):
        return []
    v = links.get(rel)
    return v if isinstance(v, list) else []

# link existence + symmetry (downstream listed one way must be mirrored upstream, and vice versa)
for iid, it in items.items():
    for rel in ("upstream", "downstream"):
        for target in _link_list(it["data"], rel):
            if not isinstance(target, str):
                errors.append(f"{iid}: link {rel} entries must be item ID strings")
            elif target not in items:
                errors.append(f"{iid}: broken link {rel} -> {target}")
    for target in _link_list(it["data"], "downstream"):
        if isinstance(target, str) and target in items and iid not in _link_list(items[target]["data"], "upstream"):
            warnings.append(f"{iid} -> {target}: downstream not mirrored in target upstream")
    for target in _link_list(it["data"], "upstream"):
        if isinstance(target, str) and target in items and iid not in _link_list(items[target]["data"], "downstream"):
            warnings.append(f"{target} -> {iid}: upstream not mirrored in source downstream")

# link cycles: the item graph must stay acyclic over downstream edges
def _find_cycles():
    color = {}
    found, reported = [], set()
    def _edges(iid):
        return iter(sorted(x for x in _link_list(items[iid]["data"], "downstream")
                           if isinstance(x, str) and x in items))
    for root in sorted(items):
        if color.get(root):
            continue
        color[root] = 1
        path = [root]
        stack = [(root, _edges(root))]
        while stack:
            node, it = stack[-1]
            advanced = False
            for nxt in it:
                if color.get(nxt) == 1:
                    cyc = path[path.index(nxt):] + [nxt]
                    if frozenset(cyc) not in reported:
                        reported.add(frozenset(cyc))
                        found.append(cyc)
                elif not color.get(nxt):
                    color[nxt] = 1
                    path.append(nxt)
                    stack.append((nxt, _edges(nxt)))
                    advanced = True
                    break
            if not advanced:
                color[node] = 2
                stack.pop()
                path.pop()
    return found

for _cyc in _find_cycles():
    errors.append(f"{_cyc[0]}: link cycle detected: {' -> '.join(_cyc)}")

# state items: duplicate state names are structural breakage
# (error), and a state that cannot be reached from the initial
# state is a completeness question for the author (judgment
# warning). Undefined transition endpoints and an initial state
# outside the declared states are already errors above.
for iid, it in items.items():
    d = it["data"]
    if d.get("type") != "state":
        continue
    _states = d.get("states")
    if not isinstance(_states, list):
        continue
    _names = [s for s in _states if isinstance(s, str)]
    if len(_names) != len(set(_names)):
        errors.append(f"{iid}: duplicate state names in states")
    _known = set(_names)
    _initial = d.get("initial_state")
    _edges = {}
    _transitions = d.get("transitions")
    if isinstance(_transitions, list):
        for _t in _transitions:
            if not isinstance(_t, dict):
                continue
            _f, _to = _t.get("from"), _t.get("to")
            if isinstance(_f, str) and isinstance(_to, str) and _f in _known and _to in _known:
                _edges.setdefault(_f, set()).add(_to)
    if isinstance(_initial, str) and _initial in _known:
        _seen, _stack = {_initial}, [_initial]
        while _stack:
            for _nxt in _edges.get(_stack.pop(), ()):
                if _nxt not in _seen:
                    _seen.add(_nxt)
                    _stack.append(_nxt)
        for _s in dict.fromkeys(_names):
            if _s not in _seen:
                warnings.append(f"{iid}: state '{_s}' is not reachable from initial_state '{_initial}'")

# permission items: the matrix is a decision table over
# (target, role). A row naming an undeclared role, a target ID
# that does not exist, or an effect other than allow/deny is a
# broken reference (error). A (target, role) pair with no row is
# an undefined permission, and conflicting effects on the same
# pair need a human decision (judgment warnings); conditions are
# free text, so overlap through conditions cannot be judged
# mechanically.
for iid, it in items.items():
    d = it["data"]
    if d.get("type") != "permission":
        continue
    _roles = d.get("roles")
    _role_names = [r for r in _roles if isinstance(r, str)] if isinstance(_roles, list) else []
    if len(_role_names) != len(set(_role_names)):
        errors.append(f"{iid}: duplicate role names in roles")
    _known_roles = set(_role_names)
    _matrix = d.get("matrix")
    if not isinstance(_matrix, list):
        continue
    if _matrix and not _role_names:
        warnings.append(f"{iid}: matrix is present but roles is empty or missing; undefined roles and missing cells cannot be checked")
    _cells = {}
    _row_counts = {}
    _targets = []
    for _row in _matrix:
        if not isinstance(_row, dict):
            continue
        _target, _role, _effect = _row.get("target"), _row.get("role"), _row.get("effect")
        if isinstance(_role, str) and _known_roles and _role not in _known_roles:
            errors.append(f"{iid}: matrix role '{_role}' is not in roles")
        if isinstance(_target, str):
            _parts = _target.split("-")
            if len(_parts) >= 2 and _parts[0].isupper() and _parts[-1].isdigit() and _target not in items:
                errors.append(f"{iid}: matrix target '{_target}' not found")
            if _target not in _targets:
                _targets.append(_target)
        if _effect not in ("allow", "deny"):
            errors.append(f"{iid}: matrix effect must be allow or deny (got {_effect!r})")
        if isinstance(_target, str) and isinstance(_role, str) and _effect in ("allow", "deny"):
            _cells.setdefault((_target, _role), set()).add(_effect)
            _row_counts[(_target, _role, _effect)] = _row_counts.get((_target, _role, _effect), 0) + 1
    for (_target, _role), _effects in sorted(_cells.items()):
        if {"allow", "deny"} <= _effects:
            warnings.append(f"{iid}: matrix has both allow and deny for target {_target} and role {_role}; check the conditions decide which applies")
    for (_target, _role, _effect), _count in sorted(_row_counts.items()):
        if _count > 1:
            warnings.append(f"{iid}: matrix has duplicate {_effect} rows for target {_target} and role {_role}")
    for _target in _targets:
        for _role in dict.fromkeys(_role_names):
            if (_target, _role) not in _cells:
                warnings.append(f"{iid}: matrix has no row for target {_target} and role {_role}; the permission is undefined")

# coverage for approved items (Lv2 rule)
# Test coverage is classified by the statuses of the downstream TEST
# items, the same four-way判定 as checkup and the viewing HTML
# (#578): an approved TEST exists (承認済みあり), only draft/review
# TESTs exist (下書きのみ; review counts as draft here), only
# deprecated TESTs exist (廃止済みのみ), or no TEST is connected at
# all (TEST未接続). A deprecated TEST never counts as reached, and a
# draft-only link is not presented as covered. These stay warnings,
# so generation in the draft phase is not stopped.
def test_coverage(iid):
    statuses = set()
    seen, stack = set(), [iid]
    while stack:
        cur = stack.pop()
        for d in _link_list(items.get(cur, {}).get("data") or {}, "downstream"):
            if not isinstance(d, str): continue
            if d in seen: continue
            seen.add(d); stack.append(d)
            data = items.get(d, {}).get("data", {})
            if data.get("type") == "test":
                if data.get("status") == "approved":
                    return "承認済みあり"
                # A non-string status is a schema error reported
                # elsewhere; count it as unapproved here instead of
                # crashing on an unhashable value.
                statuses.add(data.get("status") if isinstance(data.get("status"), str) else "draft")
    if statuses - {"deprecated"}:
        return "下書きのみ"
    if statuses:
        return "廃止済みのみ"
    return "TEST未接続"

def has_downstream_of_type(iid, t):
    seen, stack = set(), [iid]
    while stack:
        cur = stack.pop()
        for d in _link_list(items.get(cur, {}).get("data") or {}, "downstream"):
            if not isinstance(d, str): continue
            if d in seen: continue
            seen.add(d); stack.append(d)
            if items.get(d, {}).get("data", {}).get("type") == t:
                return True
    return False

for iid, it in items.items():
    d = it["data"]
    if d.get("status") != "approved":
        continue
    _refs: dict[str, str] = {}
    for u in _link_list(d, "upstream"):
        if isinstance(u, str):
            _refs.setdefault(u, "upstream")
    if isinstance(d.get("target"), str):
        _refs.setdefault(d["target"], "target")
    for _ref, _via in _refs.items():
        if _ref in items and items[_ref]["data"].get("status") in ("draft", "review"):
            warnings.append(f"{iid}: approved item depends on unapproved {_ref} (status: {items[_ref]['data'].get('status')}) via {_via}")
    if d.get("type") == "requirement" and not has_downstream_of_type(iid, "specification") and not has_downstream_of_type(iid, "screen"):
        warnings.append(f"{iid}: approved requirement has no downstream specification")
    _test_kind = None
    if d.get("type") in ("specification", "screen", "flow", "deployment"):
        _test_kind = "specification"
    elif d.get("type") == "operation" and d.get("verifiable", True) is not False:
        _test_kind = "operation"
    if _test_kind is not None:
        _coverage = test_coverage(iid)
        if _coverage == "TEST未接続":
            warnings.append(f"{iid}: approved {_test_kind} has no downstream test (test coverage: TEST未接続; traceability gap)")
        elif _coverage == "廃止済みのみ":
            warnings.append(f"{iid}: approved {_test_kind} has only deprecated downstream test(s) (test coverage: 廃止済みのみ; traceability gap)")
        elif _coverage == "下書きのみ":
            warnings.append(f"{iid}: approved {_test_kind} has only draft/review downstream test(s) (test coverage: 下書きのみ; traceability gap)")

# source maps: a recorded decision for an intentional divergence must exist and be approved
# shape drift and unknown fields: the schemas deliberately leave body
# fields open so items can grow, but that lets a misspelt key pass
# unnoticed and degrade the generated output silently (a table falls
# back to bullets; a section appears under its raw English key). Warn
# instead of failing, so legitimate extensions stay possible while
# mistakes stop being silent. _TABLE_SHAPES mirrors the table shapes in
# build.py's _table_for and _KNOWN_FIELDS mirrors the item templates;
# tests/run_tests.py pins both mirrors against the templates, the
# schemas and the example project.
_TABLE_FIELD_KEYS = {"name", "label", "type", "control", "required", "unique", "description", "default", "example", "format", "pattern", "length", "min_length", "max_length", "min", "max", "constraint", "validations", "rule", "values", "ref"}
# (required keys, allowed keys, extra condition) — extra condition is
# "" (none), "steps" (procedure steps table numbered even without
# expected/confirm, #584; action rows under any other field need
# expected or confirm on every row) or "fields" (some row carries
# type or control), mirroring build.py.
_TABLE_SHAPES = [
    ({"target", "role", "effect"}, {"target", "role", "effect", "conditions"}, ""),
    ({"from", "to"}, {"from", "to", "trigger", "conditions", "actions"}, ""),
    ({"status", "body"}, {"status", "body", "description"}, ""),
    ({"column", "physical_type"}, {"name", "column", "physical_type", "length", "required", "primary_key", "unique", "default", "description"}, ""),
    ({"code", "condition"}, {"code", "condition", "message"}, ""),
    ({"action"}, {"action", "expected", "confirm"}, "steps"),
    ({"metric", "threshold"}, {"metric", "threshold", "measurement"}, ""),
    ({"system", "role"}, {"system", "role"}, ""),
    ({"code", "text"}, {"code", "text"}, ""),
    ({"given", "when", "then"}, {"given", "when", "then"}, ""),
    ({"name", "calls"}, {"name", "label", "calls"}, ""),
    ({"name", "columns"}, {"name", "columns", "unique"}, ""),
    ({"category", "name"}, {"category", "name", "version"}, ""),
    ({"name", "gate"}, {"name", "gate", "description"}, ""),
    ({"option", "rejected_reason"}, {"option", "rejected_reason"}, ""),
    ({"name", "actor"}, {"name", "actor", "description", "handoff", "branches"}, ""),
    ({"on", "to"}, {"on", "to"}, ""),
    ({"name", "responsibility", "location"}, {"name", "responsibility", "location"}, ""),
    ({"name", "depends_on"}, {"name", "responsibility", "depends_on"}, ""),
    ({"job_ref"}, {"job_ref", "wait_for", "condition"}, ""),
    ({"ref"}, {"ref", "version", "fixed_at"}, ""),
    ({"id", "text"}, {"id", "text", "pattern"}, ""),
    ({"what"}, {"what", "owner", "evidence", "blocks", "how", "fallback", "due"}, ""),
    ({"item"}, {"item", "since", "via"}, ""),
    ({"target", "rule"}, {"target", "rule", "tokens", "rationale"}, ""),
    ({"name"}, _TABLE_FIELD_KEYS, "fields"),
]
_COMMON_FIELDS = {"id", "type", "title", "domain", "component", "status", "version", "owner", "created", "updated", "links", "link_types", "tags", "layout", "description", "summary", "rationale", "open_questions", "pending_confirmations", "suspect", "approved_by", "approved_at", "approved_hash", "uses_params", "error_codes", "log_events", "metric_events", "notification_events"}
_KNOWN_FIELDS = {
    "requirement": {"acceptance_refs", "category", "constraints", "priority", "source", "examples", "verification_method"},
    "specification": {"rules", "inputs", "outputs", "exceptions", "preconditions", "postconditions", "table_refs", "os_permissions", "verification_method"},
    "flow": {"stages", "start_condition", "end_condition"},
    "screen": {"fields", "actions", "screen_rules", "transitions", "messages", "table_refs"},
    "interface": {"kind", "direction", "protocol", "method", "path", "auth", "participants", "request", "response", "records", "delivery", "lifecycle", "mapping", "realtime", "completion", "openapi_ref", "format", "encoding", "file_name_pattern", "header", "trailer", "delimiter", "line_ending", "location", "timing", "contract"},
    "data": {"fields", "indexes", "authority", "save_format", "device_storage", "retention", "layer", "table", "table_version", "engine", "invariants"},
    "nonfunctional": {"metrics"},
    "permission": {"roles", "matrix"},
    "state": {"entity", "initial_state", "states", "transitions", "invariants"},
    "job": {"schedule", "trigger", "calendar_ref", "target", "input", "output", "retry", "rerun", "timeout_minutes", "idempotency", "failure_handling", "completion_check", "job_dependencies"},
    "deployment": {"targets", "stages", "promotion_path", "env_differences", "rollback", "rollback_boundary", "release_strategy", "channels", "applied_versions"},
    "operation": {"steps", "trigger_condition", "prerequisites", "completion", "escalation", "responders", "environments", "targets", "verifiable"},
    "design": {"level", "layers", "components", "classes", "functions", "directories", "tech_stack", "design_rules", "decisions"},
    "decision": {"context", "decision", "alternatives", "consequences"},
    "policy": {"policy", "scope", "exceptions", "reference"},
    "test": {"kind", "target", "steps", "preconditions", "automation", "code_ref"},
}

def _row_keyset(row):
    # YAML reads a bare `on` key as boolean True; build.py normalises
    # it back to "on" for the screen-transition shape, and so do we.
    return {"on" if k is True else k for k in row.keys()}

def _shape_extra_ok(extra, keysets_rows):
    if extra == "fields":
        return any(("type" in ks or "control" in ks) for ks in keysets_rows)
    return True

for iid, it in items.items():
    data = it["data"]
    itype = data.get("type")
    known = _COMMON_FIELDS | _KNOWN_FIELDS.get(itype, set())
    for key in data.keys():
        if key not in known:
            if itype == "specification" and key == "examples":
                continue  # abolished field: warned separately above
            warnings.append(f"{iid}: field '{key}' is not a known {itype} field (not in the template or the common fields); check for a misspelling — unknown fields render under their raw key name")
    def _shape_check(field, rows):
        keysets = [_row_keyset(r) for r in rows]
        def _full(req, allowed, extra):
            if extra == "steps":
                # build.py tables the steps field numbered even when
                # a row carries neither expected nor confirm (#584);
                # action rows under any other field still need one
                # of them on EVERY row to table.
                if field == "steps":
                    return all(req <= ks <= allowed for ks in keysets)
                return all(req <= ks <= allowed and ("expected" in ks or "confirm" in ks) for ks in keysets)
            return _shape_extra_ok(extra, keysets) and all(req <= ks <= allowed for ks in keysets)
        if any(_full(req, allowed, extra) for req, allowed, extra in _TABLE_SHAPES):
            return
        best = None
        steps_gap = False
        for req, allowed, extra in _TABLE_SHAPES:
            if extra == "steps":
                if all(req <= ks for ks in keysets) and any(("expected" in ks or "confirm" in ks) for ks in keysets):
                    offending = set().union(*(ks - allowed for ks in keysets))
                    if offending and (best is None or len(offending) < len(best[0])):
                        best = (offending, req)
                    elif field != "steps" and any("expected" not in ks and "confirm" not in ks for ks in keysets):
                        steps_gap = True
                continue
            if not _shape_extra_ok(extra, keysets):
                continue
            if all(req <= ks for ks in keysets):
                offending = set().union(*(ks - allowed for ks in keysets))
                if offending and (best is None or len(offending) < len(best[0])):
                    best = (offending, req)
        if best is not None:
            offending, req = best
            _msg = f"{iid}: {field}: key(s) {', '.join(sorted(str(k) for k in offending))} fall outside the table shape ({', '.join(sorted(req))}); this list will render as bullets instead of a table"
            if _msg not in warnings:
                warnings.append(_msg)
        elif steps_gap:
            _msg = f"{iid}: {field}: row(s) without expected or confirm fall outside the table shape (action, expected, confirm); this list will render as bullets instead of a table"
            if _msg not in warnings:
                warnings.append(_msg)
    for field, value in data.items():
        if itype == "specification" and field == "examples":
            continue  # abolished field (#624): removal warning only
        if isinstance(value, list) and value and all(isinstance(r, dict) for r in value):
            _shape_check(field, value)
        elif field in ("rules", "screen_rules") and isinstance(value, dict):
            # grouped rules (477): the rows live one level down, in
            # each pattern group's list
            for _sub in value.values():
                if isinstance(_sub, list) and _sub and all(isinstance(r, dict) for r in _sub):
                    _shape_check(field, _sub)

for _mp in (sorted((root / "_plans").glob("*.source-map.yaml")) if (root / "_plans").is_dir() else []):
    try:
        _mdata = load_yaml(_mp)
    except Exception:
        _mdata = None
    if not isinstance(_mdata, dict) or not isinstance(_mdata.get("entries"), list):
        warnings.append(f"{_mp.name}: source map cannot be read or has an invalid format; decision references are not checked")
        continue
    for _e in _mdata["entries"]:
        if not isinstance(_e, dict):
            continue
        if _e.get("verified_at") and _e.get("status") != "mapped":
            warnings.append(f"{_mp.name}: section {_e.get('section')}: verified_at recorded on a section that is not mapped")
        if _e.get("verified_at") and not _e.get("verified_by"):
            warnings.append(f"{_mp.name}: section {_e.get('section')}: verified_at recorded without verified_by")
        _dec = _e.get("decision")
        if (_e.get("divergence") or _dec) and _e.get("status") != "mapped":
            warnings.append(f"{_mp.name}: section {_e.get('section')}: divergence/decision recorded on a section that is not mapped")
            continue
        if _e.get("divergence") and not _dec:
            warnings.append(f"{_mp.name}: section {_e.get('section')}: divergence recorded without a decision")
        if not _dec:
            continue
        if not isinstance(_dec, str):
            errors.append(f"{_mp.name}: section {_e.get('section')}: decision must be a single decision item ID")
            continue
        if _dec not in items:
            errors.append(f"{_mp.name}: section {_e.get('section')}: decision {_dec} not found")
        elif items[_dec]["data"].get("type") != "decision":
            errors.append(f"{_mp.name}: section {_e.get('section')}: {_dec} is not a decision item")
        elif items[_dec]["data"].get("status") != "approved":
            warnings.append(f"{_mp.name}: section {_e.get('section')}: decision {_dec} is not approved (status: {items[_dec]['data'].get('status')})")


def _iso_date(value):
    """Read a YAML date or a canonical YYYY-MM-DD string."""
    if type(value) is datetime.date:
        return value
    if isinstance(value, str):
        try:
            parsed = datetime.date.fromisoformat(value)
        except ValueError:
            return None
        if parsed.isoformat() == value:
            return parsed
    return None


# test execution records (_plans/test-results.yaml, issue #303): the
# append-only log that ties execution results, evidence references and
# acceptance verdicts to TEST items. Only the format is checked here;
# a TEST item with no record is not an error or a warning (checkup
# reports the state instead).
_TEST_RESULT_FIELDS = {"test", "test_version", "executed_at", "result",
                       "build", "environment", "evidence", "acceptance",
                       "accepted_by", "note"}
_tr_file = root / "_plans" / "test-results.yaml"
if _tr_file.is_file():
    try:
        _tr_data = load_yaml(_tr_file)
    except Exception as e:
        errors.append(f"test-results.yaml: YAML parse error: {e}")
        _tr_data = None
    if _tr_data is None:
        _tr_data = []
    if not isinstance(_tr_data, list):
        errors.append("test-results.yaml: root must be a list of execution records")
    else:
        for _i, _rec in enumerate(_tr_data):
            _where = f"test-results.yaml: record {_i + 1}"
            if not isinstance(_rec, dict):
                errors.append(f"{_where}: must be a mapping")
                continue
            for _k in _rec:
                if _k not in _TEST_RESULT_FIELDS:
                    errors.append(f"{_where}: unknown field {_k!r}")
            for _req in ("test", "test_version", "executed_at", "result"):
                if _req not in _rec or _rec[_req] is None or _rec[_req] == "":
                    errors.append(f"{_where}: missing required field '{_req}'")
            _tid = _rec.get("test")
            if _tid is not None:
                if not isinstance(_tid, str):
                    errors.append(f"{_where}: test must be a TEST item ID string")
                elif _tid not in items:
                    errors.append(f"{_where}: test {_tid} not found")
                elif items[_tid]["data"].get("type") != "test":
                    errors.append(f"{_where}: {_tid} is not a test item")
            _tv = _rec.get("test_version")
            if _tv is not None and (isinstance(_tv, bool)
                                    or not isinstance(_tv, (int, float, str))
                                    or (isinstance(_tv, str) and not _tv.strip())):
                errors.append(f"{_where}: test_version must be a version number or string")
            _ea = _rec.get("executed_at")
            if _ea is not None and _iso_date(_ea) is None:
                errors.append(f"{_where}: executed_at must be a date (YYYY-MM-DD)")
            if _rec.get("result") is not None and _rec["result"] not in ("pass", "fail", "blocked"):
                errors.append(f"{_where}: result must be one of pass, fail, blocked (got {_rec['result']!r})")
            if _rec.get("acceptance") is not None and _rec["acceptance"] not in ("accepted", "rejected", "pending"):
                errors.append(f"{_where}: acceptance must be one of accepted, rejected, pending (got {_rec['acceptance']!r})")
            if _rec.get("acceptance") in ("accepted", "rejected") and not str(_rec.get("accepted_by") or "").strip():
                errors.append(f"{_where}: acceptance requires accepted_by (who judged, including an AI judge)")
            for _f in ("build", "environment", "accepted_by", "note"):
                _v = _rec.get(_f)
                if _v is not None and (isinstance(_v, bool) or not isinstance(_v, (str, int, float))):
                    errors.append(f"{_where}: {_f} must be a string or a number")
            _ev = _rec.get("evidence")
            if _ev is not None:
                _ev_list = [_ev] if isinstance(_ev, str) else _ev
                if not isinstance(_ev_list, list) or not _ev_list or not all(isinstance(x, str) and x.strip() for x in _ev_list):
                    errors.append(f"{_where}: evidence must be a reference string or a list of reference strings")

# Change proposals are outside item validation; validate their date
# fields here. Active proposals sit in _plans/ itself and applied /
# rejected ones in _plans/archive/ (#640); both are read, and the
# filing convention (date-prefixed name, finished proposals archived)
# is a warning, not an error, so older projects keep validating.
_seen_proposal_stems = set()
for _sub in ("", "archive"):
    _folder = root / "_plans" / _sub if _sub else root / "_plans"
    if not _folder.is_dir():
        continue
    for _proposal in sorted(_folder.glob("*.change.yaml")):
        _rel = f"archive/{_proposal.name}" if _sub else _proposal.name
        _stem = _proposal.name[: -len(".change.yaml")]
        if _stem in _seen_proposal_stems:
            errors.append(f"{_rel}: duplicate change proposal name {_stem} (in _plans and _plans/archive)")
            continue
        _seen_proposal_stems.add(_stem)
        _date_match = re.match(r"^(\d{4}-\d{2}-\d{2})-", _proposal.name)
        if not _date_match:
            warnings.append(f"{_rel}: change proposal file name has no date prefix (use YYYY-MM-DD-<name>.change.yaml)")
        elif _iso_date(_date_match.group(1)) is None:
            warnings.append(f"{_rel}: change proposal file name date {_date_match.group(1)} is not a real date")
        try:
            _doc = load_yaml(_proposal)
        except (OSError, ValueError, yaml.YAMLError):
            errors.append(f"{_rel}: cannot read change proposal")
            continue
        _change = _doc.get("change") if isinstance(_doc, dict) else None
        if isinstance(_change, dict):
            for _field in ("expires_at", "waiver_closed_at"):
                if _field in _change and _iso_date(_change[_field]) is None:
                    errors.append(f"{_rel}: change.{_field} must be a date (YYYY-MM-DD)")
            _created = _iso_date(_change.get("created")) if _change.get("created") is not None else None
            if _date_match and _created is not None and _date_match.group(1) != _created.isoformat():
                warnings.append(f"{_rel}: change proposal file name date {_date_match.group(1)} differs from change.created {_created.isoformat()}")
            _status = _change.get("status")
            if _status in ("applied", "rejected") and not _sub:
                warnings.append(f"{_rel}: {_status} change proposal still in _plans (move it to _plans/archive)")
            if _status in ("proposed", "approved") and _sub:
                warnings.append(f"{_rel}: {_status} change proposal in _plans/archive (keep active proposals in _plans)")

print(f"items: {len(items)}")

print("by type:", dict(Counter(it['data'].get('type') for it in items.values())))
# Warnings come in two kinds: "judgment" warnings need a decision
# about the spec's content (open questions, vague wording, broken
# traceability, incomplete records), while "display" warnings are
# notes about the written form that only affect how the generated
# pages render (unknown fields, rows outside a table shape, layout
# notes). Judgment warnings print first so they are not buried.
_DISPLAY_MARKERS = ("layout has no binding note", "layout figure is outside assets",
                    "references external resources", "is not a known ",
                    "fall outside the table shape")
def _warn_kind(w):
    return "display" if any(m in w for m in _DISPLAY_MARKERS) else "judgment"
_judgment = [w for w in warnings if _warn_kind(w) == "judgment"]
_display = [w for w in warnings if _warn_kind(w) == "display"]
for w in _judgment: print("WARN (judgment):", w)
for w in _display: print("WARN (display):", w)
for msg in errors: print("ERROR:", msg)
print("RESULT:", "NG" if errors else "OK", f"({len(errors)} errors, {len(warnings)} warnings [judgment {len(_judgment)}, display {len(_display)}])")
sys.exit(1 if errors else 0)

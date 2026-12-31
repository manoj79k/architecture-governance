#!/usr/bin/env python3
"""ADR drift detection for an engineering repo.

Run from the root of the engineering repo:

    python adr_drift.py prepare [--mode diff|full] [--base main] [--config .adr-drift.yml]
    python adr_drift.py report  [--config .adr-drift.yml] [--strict]

prepare  loads the ADR rules from the governance repo, checks the constitution copy, works out which files
         are in scope, runs the deterministic checks (pattern / exists / command) and writes the review queue
         for the agents (llm rules) to .adr-drift/work/.
report   merges the Judge findings (.adr-drift/work/findings/judge-*.json) with the Critic verdicts
         (findings/critic.json), rejects findings whose quoted code is not in the file, counts violations without
         a confirmed verdict as "needs review", scores the drift and writes .adr-drift/adr-drift-report.md + .json.

--strict fails closed: a blocking rule that was skipped, only partly read or never evaluated, an invalid rule, or a
missing or locally edited constitution is a FAIL. CI always uses it.

Waivers in the governance repo (waivers.yml) turn a violation into an accepted exception until they expire.

Exit codes: 0 = pass, 1 = drift above threshold or blocking violation, 2 = setup error.
Requires Python 3.9+ and PyYAML (pip install pyyaml). git is used when available.
"""
import argparse
import copy
import datetime as dt
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys

try:
    import yaml
except ImportError:
    sys.stderr.write("PyYAML is required: pip install pyyaml\n")
    sys.exit(2)

FRONT_MATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)
MARKER = re.compile(r"<!--\s*governance:\s*version=(\S+)\s+sha256=([0-9a-f]{64})\s*-->")
CHECKS = {"pattern", "exists", "command", "llm"}
WEIGHT = {"block": 3, "warn": 1}
COMMENT_PREFIXES = ("//", "/*", "*", "#", "<!--")
MAX_FILE_BYTES = 1_000_000

DEFAULT_CONFIG = {
    "governance": {
        "path": None,              # local clone of the governance repo (relative to this repo or absolute)
        "git": None,               # or a git URL; cloned into ~/.cache/adr-drift/
        "ref": None,               # tag or branch to use with git
        "adr_dir": "adrs",
        "version_file": "VERSION",
        "constitution": "constitution/constitution.md",
    },
    "constitution": ".specify/memory/constitution.md",
    "scope": {
        "mode": "diff",
        "base": "main",
        "include": ["**"],
        "exclude": [
            "**/src/test/**", "**/target/**", "**/build/**", "**/node_modules/**", "**/.git/**",
            ".adr-drift/**", ".claude/**", ".github/**", ".agents/**", ".specify/**",
        ],
    },
    "adrs": {"include": [], "exclude": []},
    "thresholds": {"max_drift_percent": 25, "fail_on_block": True, "fail_on_outdated_constitution": False},
    "rating": {"low": 10, "medium": 25},
    "llm": {"max_files_per_rule": 40},
    "output_dir": ".adr-drift",
}


# ----------------------------------------------------------------------------- helpers

def die(msg):
    sys.stderr.write(f"adr-drift: {msg}\n")
    sys.exit(2)


def deep_merge(base, override):
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def as_list(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def glob_to_regex(pattern):
    """Gitignore-style glob: ** spans directories, * and ? stay inside one path segment."""
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pattern.startswith("**", i):
            out += ".*"
            i += 2
        elif pattern[i] == "*":
            out += "[^/]*"
            i += 1
        elif pattern[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile("^" + out + "$")


_GLOB_CACHE = {}


def matches(path, globs):
    for g in globs:
        rx = _GLOB_CACHE.setdefault(g, glob_to_regex(g))
        if rx.match(path):
            return True
    return False


def run(cmd, cwd, check=False):
    res = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or f"{cmd} failed")
    return res


def git(repo, *args):
    res = run(["git", *args], repo)
    return res.stdout.strip() if res.returncode == 0 else None


def read_text(path):
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return None
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def now_iso():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


# ----------------------------------------------------------------------------- config & governance

def load_config(repo, config_path):
    path = repo / config_path
    if not path.exists():
        die(f"{config_path} not found in {repo}. Copy .adr-drift.yml from the customer-service sample "
            f"to the repo root and set governance.path (or governance.git).")
    user = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return deep_merge(DEFAULT_CONFIG, user)


def resolve_governance(repo, cfg):
    gov = cfg["governance"]
    env_path = os.environ.get("ADR_DRIFT_GOVERNANCE_PATH")
    if env_path:
        root = pathlib.Path(env_path).expanduser()
    elif gov.get("path"):
        root = pathlib.Path(gov["path"]).expanduser()
        root = root if root.is_absolute() else (repo / root)
    elif gov.get("git"):
        name = re.sub(r"[^A-Za-z0-9_.-]+", "_", gov["git"])[-80:]
        root = pathlib.Path.home() / ".cache" / "adr-drift" / name
        try:
            if (root / ".git").exists():
                run(["git", "fetch", "--depth", "1", "origin", gov.get("ref") or "HEAD"], root, check=True)
                run(["git", "checkout", "--force", "FETCH_HEAD"], root, check=True)
            else:
                root.parent.mkdir(parents=True, exist_ok=True)
                cmd = ["git", "clone", "--depth", "1"]
                if gov.get("ref"):
                    cmd += ["--branch", gov["ref"]]
                run(cmd + [gov["git"], str(root)], repo, check=True)
        except (RuntimeError, FileNotFoundError) as exc:
            die(f"could not fetch governance repo {gov['git']}: {exc}")
    else:
        die("set governance.path or governance.git in .adr-drift.yml")
    root = root.resolve()
    if not (root / gov["adr_dir"]).is_dir():
        die(f"governance ADR folder not found: {root / gov['adr_dir']}")
    return root


def load_rules(gov_root, cfg):
    gov = cfg["governance"]
    include, exclude = set(cfg["adrs"]["include"]), set(cfg["adrs"]["exclude"])
    adrs, rules, problems = [], [], []
    for path in sorted((gov_root / gov["adr_dir"]).glob("*.md")):
        m = FRONT_MATTER.match(path.read_text(encoding="utf-8"))
        if not m:
            continue
        try:
            meta = yaml.safe_load(m.group(1)) or {}
        except yaml.YAMLError as exc:
            problems.append(f"{path.name}: invalid YAML front matter ({exc})")
            continue
        adr_id = meta.get("adr")
        if not adr_id:
            problems.append(f"{path.name}: missing 'adr' id")
            continue
        status = meta.get("status", "proposed")
        adrs.append({"adr": adr_id, "title": meta.get("title", ""), "status": status,
                     "file": path.relative_to(gov_root).as_posix()})
        if status != "accepted" or (include and adr_id not in include) or adr_id in exclude:
            continue
        for rule in as_list(meta.get("rules")):
            rid = rule.get("id")
            check = rule.get("check")
            if not rid or not rule.get("statement") or check not in CHECKS:
                problems.append(f"{adr_id}: rule {rid or '?'} needs id, statement and check in {sorted(CHECKS)}")
                continue
            if rule.get("severity") not in WEIGHT:
                problems.append(f"{rid}: severity must be block or warn; treated as warn")
                rule["severity"] = "warn"
            if not as_list(rule.get("scope")):
                problems.append(f"{rid}: no scope; defaulting to all files")
            if check == "pattern" and not (rule.get("forbid") or rule.get("require")):
                problems.append(f"{rid}: pattern rule needs forbid or require")
                continue
            try:
                for rx in as_list(rule.get("forbid")) + as_list(rule.get("require")) + as_list(rule.get("when")) \
                        + as_list(rule.get("contains")):
                    re.compile(rx)
            except re.error as exc:
                problems.append(f"{rid}: invalid regex ({exc})")
                continue
            rule = dict(rule)
            rule.update({"adr": adr_id, "adr_title": meta.get("title", ""),
                         "adr_file": path.relative_to(gov_root).as_posix(),
                         "scope": as_list(rule.get("scope")) or ["**"]})
            rules.append(rule)
    return adrs, rules, problems


def governance_version(gov_root, cfg):
    vf = gov_root / cfg["governance"]["version_file"]
    if vf.exists():
        return vf.read_text().strip()
    return git(gov_root, "describe", "--tags", "--always") or "unknown"


def check_constitution(repo, gov_root, cfg, gov_version):
    """Compare the engineering repo's constitution copy with the governance repo."""
    local = repo / cfg["constitution"]
    gov_file = gov_root / cfg["governance"]["constitution"]
    gov_hash = None
    if gov_file.exists():
        m = MARKER.search(gov_file.read_text(encoding="utf-8").split("\n", 1)[0])
        gov_hash = m.group(2) if m else None
    result = {"path": cfg["constitution"], "governance_version": gov_version}
    if not local.exists():
        return {**result, "status": "missing",
                "detail": f"{cfg['constitution']} not found; sync it from the governance repo."}
    text = local.read_text(encoding="utf-8")
    first, _, rest = text.partition("\n")
    m = MARKER.search(first)
    if not m:
        return {**result, "status": "unmanaged",
                "detail": "No governance marker; this constitution was not generated by the governance repo."}
    version, digest = m.group(1), m.group(2)
    result["local_version"] = version
    if hashlib.sha256(rest.encode("utf-8")).hexdigest() != digest:
        return {**result, "status": "modified", "detail": "Edited locally after it was generated; re-sync it."}
    if version != gov_version or (gov_hash and gov_hash != digest):
        return {**result, "status": "outdated",
                "detail": f"Repo uses v{version}; governance is v{gov_version}. Re-sync before generating code."}
    return {**result, "status": "current", "detail": f"v{version} matches the governance repo."}


# ----------------------------------------------------------------------------- scope

def list_all_files(repo, cfg):
    exclude = cfg["scope"]["exclude"]
    if git(repo, "rev-parse", "--is-inside-work-tree") == "true":
        tracked = (git(repo, "ls-files") or "").splitlines()
        untracked = (git(repo, "ls-files", "--others", "--exclude-standard") or "").splitlines()
        files = tracked + untracked
    else:
        files = []
        for dirpath, dirnames, filenames in os.walk(repo):
            dirnames[:] = [d for d in dirnames if d not in {".git", "node_modules", "target", "build"}]
            for name in filenames:
                files.append((pathlib.Path(dirpath) / name).relative_to(repo).as_posix())
    return sorted({f for f in files if (repo / f).is_file() and not matches(f, exclude)})


def compute_scope(repo, cfg, mode, base):
    scope = cfg["scope"]
    all_files = list_all_files(repo, cfg)
    info = {"mode": mode, "base": None, "merge_base": None, "note": None}
    in_git = git(repo, "rev-parse", "--is-inside-work-tree") == "true"
    if mode == "diff":
        if not in_git:
            info["mode"], info["note"] = "full", "Not a git repo; checked all files instead of the diff."
        else:
            ref = next((r for r in (f"origin/{base}", base) if git(repo, "rev-parse", "--verify", "-q", r)), None)
            merge_base = git(repo, "merge-base", "HEAD", ref) if ref else None
            if not merge_base:
                info["mode"], info["note"] = "full", f"Base branch '{base}' not found; checked all files instead."
            else:
                changed = (git(repo, "diff", "--name-only", "--diff-filter=ACMR", merge_base) or "").splitlines()
                untracked = (git(repo, "ls-files", "--others", "--exclude-standard") or "").splitlines()
                deleted = (git(repo, "diff", "--name-only", "--no-renames", "--diff-filter=D", merge_base) or "").splitlines()
                if any(matches(f, scope["include"]) for f in deleted):
                    # A deletion can break a rule without touching any remaining file (a removed security config or spec).
                    info.update({"mode": "full", "base": ref, "merge_base": merge_base[:12],
                                 "note": "Files were deleted, so the whole repo was checked instead of the diff."})
                    return [f for f in all_files if matches(f, scope["include"])], all_files, info
                candidates = set(changed) | set(untracked)
                info.update({"base": ref, "merge_base": merge_base[:12]})
                files = [f for f in all_files if f in candidates]
                files = [f for f in files if matches(f, scope["include"])]
                return files, all_files, info
    files = [f for f in all_files if matches(f, scope["include"])]
    return files, all_files, info


# ----------------------------------------------------------------------------- deterministic checks

def is_comment(line):
    return line.lstrip().startswith(COMMENT_PREFIXES)


def check_pattern(repo, rule, files):
    findings, checked = [], 0
    forbid = [re.compile(rx) for rx in as_list(rule.get("forbid"))]
    require = [re.compile(rx, re.M) for rx in as_list(rule.get("require"))]
    when = [re.compile(rx, re.M) for rx in as_list(rule.get("when"))]
    skip_comments = rule.get("ignore_comments", True)
    for f in files:
        text = read_text(repo / f)
        if text is None:
            continue
        if when and not any(rx.search(text) for rx in when):
            continue
        checked += 1
        for n, line in enumerate(text.splitlines(), 1):
            if skip_comments and is_comment(line):
                continue
            if any(rx.search(line) for rx in forbid):
                findings.append({"file": f, "line": n, "evidence": line.strip()[:240]})
        if require and not all(rx.search(text) for rx in require):
            findings.append({"file": f, "line": None, "evidence": "required pattern not found in file"})
    return checked, findings


def check_exists(repo, rule, all_files):
    paths = as_list(rule.get("paths"))
    contains = re.compile(rule["contains"]) if rule.get("contains") else None
    hits = [f for f in all_files if matches(f, paths)]
    if contains:
        hits = [f for f in hits if (t := read_text(repo / f)) is not None and contains.search(t)]
    if hits:
        return [], hits
    return [{"file": None, "line": None, "evidence": f"no file matches {', '.join(paths)}"
             + (" with the required content" if contains else "")}], hits


def check_command(repo, rule):
    try:
        res = subprocess.run(rule["command"], cwd=repo, shell=True, capture_output=True, text=True,
                             timeout=int(rule.get("timeout", 600)))
    except subprocess.TimeoutExpired:
        return "skipped", [], "command timed out"
    if res.returncode == 127 or "not found" in (res.stderr or "").lower() and res.returncode != 0 \
            and not res.stdout.strip():
        return "skipped", [], "tool not installed"
    if res.returncode == 0:
        return "compliant", [], None
    tail = "\n".join((res.stdout + res.stderr).strip().splitlines()[-15:])
    return "violated", [{"file": None, "line": None, "evidence": tail[:1500]}], None


# ----------------------------------------------------------------------------- prepare

def cmd_prepare(args):
    repo = pathlib.Path.cwd().resolve()
    cfg = load_config(repo, args.config)
    mode = args.mode or cfg["scope"]["mode"]
    base = args.base or cfg["scope"]["base"]
    out = repo / cfg["output_dir"]
    work = out / "work"
    work.mkdir(parents=True, exist_ok=True)
    for stale in ("agent-findings.json", "deterministic-findings.json", "review-queue.json", "diff.patch"):
        (work / stale).unlink(missing_ok=True)
    findings_dir = work / "findings"
    findings_dir.mkdir(exist_ok=True)
    for stale in findings_dir.glob("*.json"):
        stale.unlink()
    gitignore = out / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text("work/\n")

    gov_root = resolve_governance(repo, cfg)
    gov_version = governance_version(gov_root, cfg)
    adrs, rules, problems = load_rules(gov_root, cfg)
    constitution = check_constitution(repo, gov_root, cfg, gov_version)
    files, all_files, scope_info = compute_scope(repo, cfg, mode, base)

    det_findings, queue, rule_states = [], [], []
    max_files = int(cfg["llm"]["max_files_per_rule"])
    for rule in rules:
        applicable = [f for f in files if matches(f, rule["scope"])]
        state = {k: rule.get(k) for k in ("id", "adr", "adr_title", "adr_file", "statement", "severity", "check")}
        state.update({"files_in_scope": len(applicable), "status": None, "note": None})
        if not applicable:
            state["status"] = "not_applicable"
        elif rule["check"] == "pattern":
            checked, found = check_pattern(repo, rule, applicable)
            state["files_in_scope"] = checked
            state["status"] = "not_applicable" if checked == 0 else ("violated" if found else "compliant")
            for f in found:
                det_findings.append({**f, "rule_id": rule["id"], "source": "pattern",
                                     "message": rule.get("message", rule["statement"]), "fix": rule.get("fix")})
        elif rule["check"] == "exists":
            found, hits = check_exists(repo, rule, all_files)
            state["status"] = "violated" if found else "compliant"
            state["note"] = f"found: {', '.join(hits[:3])}" if hits else None
            for f in found:
                det_findings.append({**f, "rule_id": rule["id"], "source": "exists",
                                     "message": rule.get("message", rule["statement"]), "fix": rule.get("fix")})
        elif rule["check"] == "command":
            status, found, note = check_command(repo, rule)
            state["status"], state["note"] = status, note
            for f in found:
                det_findings.append({**f, "rule_id": rule["id"], "source": "command",
                                     "message": rule.get("message", rule["statement"]), "fix": rule.get("fix")})
        else:  # llm
            state["status"] = "pending_review"
            queue.append({
                "rule_id": rule["id"], "adr": rule["adr"], "adr_title": rule["adr_title"],
                "statement": rule["statement"], "severity": rule["severity"],
                "guidance": " ".join(str(rule.get("guidance", "")).split()),
                "examples": rule.get("examples"), "fix": rule.get("fix"),
                "files": applicable[:max_files], "truncated": len(applicable) > max_files,
            })
            state["truncated"] = len(applicable) > max_files
        rule_states.append(state)

    if scope_info["merge_base"] and files:
        patch = git(repo, "diff", scope_info["merge_base"], "--", *cfg["scope"]["include"])
        if patch:
            (work / "diff.patch").write_text(patch + "\n", encoding="utf-8")

    context = {
        "generated": now_iso(),
        "repo": os.environ.get("ADR_DRIFT_REPO_NAME") or repo.name,
        "branch": git(repo, "rev-parse", "--abbrev-ref", "HEAD"),
        "commit": git(repo, "rev-parse", "--short", "HEAD"),
        "scope": {**scope_info, "files": files},
        "governance": {"root": str(gov_root), "name": gov_root.name, "version": gov_version,
                       "adrs": adrs},
        "constitution": constitution,
        "rule_problems": problems,
        "rules": rule_states,
        "config": {"thresholds": cfg["thresholds"], "rating": cfg["rating"], "output_dir": cfg["output_dir"]},
    }
    (work / "context.json").write_text(json.dumps(context, indent=2), encoding="utf-8")
    (work / "deterministic-findings.json").write_text(json.dumps(det_findings, indent=2), encoding="utf-8")
    (work / "review-queue.json").write_text(json.dumps({"rules": queue}, indent=2), encoding="utf-8")

    accepted = sum(1 for a in adrs if a["status"] == "accepted")
    det_rules = [s for s in rule_states if s["check"] != "llm" and s["status"] in ("compliant", "violated")]
    det_viol = [s for s in det_rules if s["status"] == "violated"]
    print("ADR drift: prepare")
    print(f"  Governance:   {gov_root.name} v{gov_version} ({accepted} accepted ADRs, {len(rules)} rules)")
    print(f"  Constitution: {constitution['status'].upper()} - {constitution['detail']}")
    scope_line = f"diff vs {scope_info['base']} (merge-base {scope_info['merge_base']})" \
        if scope_info["mode"] == "diff" else "full repo"
    print(f"  Scope:        {scope_line}: {len(files)} files")
    if scope_info["note"]:
        print(f"  Note:         {scope_info['note']}")
    print(f"  Deterministic: {len(det_rules)} rules checked, {len(det_viol)} with violations "
          f"({len(det_findings)} findings)")
    for p in problems:
        print(f"  Rule problem: {p}")
    if queue:
        reads = sum(len(q["files"]) for q in queue)
        print(f"  Agent review: {len(queue)} rules, {reads} file reads -> {cfg['output_dir']}/work/review-queue.json")
        if (work / "diff.patch").exists():
            print(f"  Diff for review: {cfg['output_dir']}/work/diff.patch")
        print(f"  Next: Judge subagents -> {cfg['output_dir']}/work/findings/judge-<n>.json, Critic subagent -> "
              f"findings/critic.json, then run: adr_drift.py report")
    else:
        print("  Agent review: nothing to review. Next: run adr_drift.py report")
    return 0


# ----------------------------------------------------------------------------- report

def norm(s):
    return " ".join(str(s).split())


def verify_evidence(repo, ev):
    """Return None when the evidence is real, else the reason it was rejected."""
    f, line, evidence = ev.get("file"), ev.get("line"), ev.get("evidence")
    if not f:
        return None if ev.get("absence") else "no file given (set absence: true for a missing-code finding)"
    path = (repo / f)
    if not path.is_file():
        return f"file not found: {f}"
    if line is None:
        return None if ev.get("absence") else "no line number given"
    text = read_text(path)
    if text is None:
        return "file could not be read"
    lines = text.splitlines()
    try:
        line = int(line)
    except (TypeError, ValueError):
        return "line is not a number"
    if not 1 <= line <= len(lines):
        return f"line {line} is outside the file (1-{len(lines)})"
    if not evidence:
        return "no evidence quoted"
    window = norm(" ".join(lines[max(0, line - 4):line + 3]))
    if norm(evidence) not in window:
        return f"quoted code not found near line {line}"
    return None


def finding_key(item):
    line = item.get("line")
    try:
        line = int(line) if line is not None else None
    except (TypeError, ValueError):
        line = None
    return item.get("rule_id"), item.get("file"), line


def load_agent_output(work):
    """Judge files (findings/judge-*.json, or legacy agent-findings.json) and Critic verdicts (findings/critic.json)."""
    notes, evaluations, verdicts = [], [], {}
    sources = sorted((work / "findings").glob("judge-*.json")) if (work / "findings").is_dir() else []
    if (work / "agent-findings.json").exists():
        sources.append(work / "agent-findings.json")
    for src in sources:
        try:
            data = json.loads(src.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            notes.append(f"{src.name} is not valid JSON ({exc}) and was skipped")
            continue
        items = data.get("evaluations", []) if isinstance(data, dict) else data
        evaluations += [{**ev, "judge_file": src.name} for ev in items if isinstance(ev, dict)]
    critic_file = work / "findings" / "critic.json"
    if critic_file.exists():
        try:
            data = json.loads(critic_file.read_text(encoding="utf-8"))
            for v in data.get("verdicts", []) if isinstance(data, dict) else data:
                verdicts[finding_key(v)] = v
        except json.JSONDecodeError as exc:
            notes.append(f"critic.json is not valid JSON ({exc}); violations count as needs review")
    elif any(ev.get("status") == "violation" and ev.get("judge_file") != "agent-findings.json" for ev in evaluations):
        notes.append("critic.json not found; Judge violations count as needs review until the Critic confirms them")
    return evaluations, verdicts, notes


def load_waivers(gov_root, repo_name):
    """Active waivers for this repo, plus notes about invalid or expired ones."""
    path = pathlib.Path(gov_root) / "waivers.yml"
    if not path.exists():
        return [], []
    active, notes = [], []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    for w in data.get("waivers") or []:
        if w.get("repo") not in (repo_name, "*"):
            continue
        missing = [k for k in ("rule", "owner", "reason", "expires") if not w.get(k)]
        if missing:
            notes.append(f"Waiver for {w.get('rule', '?')} ignored: missing {', '.join(missing)}")
            continue
        try:
            expires = dt.date.fromisoformat(str(w["expires"]))
        except ValueError:
            notes.append(f"Waiver for {w['rule']} ignored: invalid expiry date {w['expires']}")
            continue
        if expires < dt.date.today():
            notes.append(f"Waiver for {w['rule']} expired on {expires}")
            continue
        active.append({**w, "expires": str(expires)})
    return active, notes


def apply_waivers(by_rule, waivers):
    for rid, findings in by_rule.items():
        for f in findings:
            for w in waivers:
                paths = as_list(w.get("paths"))
                if w["rule"] == rid and f["status"] == "violation" \
                        and (not paths or (f.get("file") and matches(f["file"], paths))):
                    f.update({"status": "waived", "waiver": f"{w['owner']} until {w['expires']}: {w['reason']}"})


def cmd_report(args):
    repo = pathlib.Path.cwd().resolve()
    cfg = load_config(repo, args.config)
    out = repo / cfg["output_dir"]
    work = out / "work"
    ctx_file = work / "context.json"
    if not ctx_file.exists():
        die("run 'adr_drift.py prepare' first")
    ctx = json.loads(ctx_file.read_text(encoding="utf-8"))
    det = json.loads((work / "deterministic-findings.json").read_text(encoding="utf-8"))
    queue = json.loads((work / "review-queue.json").read_text(encoding="utf-8"))["rules"]
    queued = {q["rule_id"] for q in queue}

    evaluations, verdicts, agent_notes = load_agent_output(work)
    agent_note = "; ".join(agent_notes) if agent_notes else None
    if queue and not evaluations and not agent_note:
        agent_note = "No Judge findings found; agent-reviewed rules counted as not evaluated."

    accepted, rejected, downgraded = [], [], []
    for ev in evaluations:
        rid, status = ev.get("rule_id"), ev.get("status")
        if rid not in queued:
            rejected.append({**ev, "reason": f"rule {rid} was not in the review queue"})
            continue
        if status not in ("violation", "compliant", "unsure"):
            rejected.append({**ev, "reason": f"status must be violation, compliant or unsure (got {status})"})
            continue
        if status in ("violation", "unsure") and ev.get("file") is not None:
            reason = verify_evidence(repo, ev)
            if reason:
                rejected.append({**ev, "reason": reason})
                continue
        if status == "violation":
            verdict = verdicts.get(finding_key(ev))
            if verdict:
                ev = {**ev, "critic": verdict.get("verdict"), "critic_note": verdict.get("note")}
            if ev.get("critic") == "compliant":
                ev = {**ev, "status": "compliant"}
                downgraded.append(ev)
            elif ev.get("critic") != "confirmed":
                why = "Critic marked it unsure" if ev.get("critic") == "unsure" else "not confirmed by the Critic"
                ev = {**ev, "status": "unsure", "reason": f"{ev.get('reason') or ''} [{why}"
                      + (f": {ev['critic_note']}" if ev.get("critic_note") else "") + "]"}
                downgraded.append(ev)
        accepted.append(ev)

    rules = ctx["rules"]
    waivers, waiver_notes = load_waivers(ctx["governance"]["root"], ctx["repo"])
    by_rule = {}
    for f in det:
        by_rule.setdefault(f["rule_id"], []).append({**f, "status": "violation"})
    for ev in accepted:
        by_rule.setdefault(ev["rule_id"], []).append({**ev, "source": "agent"})
    for r in rules:
        if r["check"] != "llm" or r["status"] != "pending_review":
            continue
        evs = [e for e in by_rule.get(r["id"], []) if e.get("source") == "agent"]
        statuses = {e["status"] for e in evs}
        r["status"] = ("violated" if "violation" in statuses else "unsure" if "unsure" in statuses
                       else "compliant" if "compliant" in statuses else "not_evaluated")

    apply_waivers(by_rule, waivers)
    for r in rules:
        statuses = {f["status"] for f in by_rule.get(r["id"], [])}
        if r["status"] == "violated" and "violation" not in statuses:
            r["status"] = "unsure" if "unsure" in statuses else "waived"

    evaluated = [r for r in rules if r["status"] in ("compliant", "violated", "unsure")]
    w_eval = sum(WEIGHT[r["severity"]] for r in evaluated)
    w_viol = sum(WEIGHT[r["severity"]] for r in evaluated if r["status"] == "violated")
    drift = round(100.0 * w_viol / w_eval, 1) if w_eval else 0.0
    rating_cfg = ctx["config"]["rating"]
    rating = "Low" if drift <= rating_cfg["low"] else "Medium" if drift <= rating_cfg["medium"] else "High"
    th = ctx["config"]["thresholds"]
    block_viol = [r for r in rules if r["status"] == "violated" and r["severity"] == "block"]
    reasons = []
    if th.get("fail_on_block") and block_viol:
        reasons.append(f"{len(block_viol)} blocking rule(s) violated")
    if drift > float(th.get("max_drift_percent", 100)):
        reasons.append(f"drift {drift}% is above the {th['max_drift_percent']}% limit")
    if th.get("fail_on_outdated_constitution") and ctx["constitution"]["status"] != "current":
        reasons.append(f"constitution is {ctx['constitution']['status']}")
    if args.strict:
        gaps = [r["id"] for r in rules if r["severity"] == "block"
                and (r["status"] in ("not_evaluated", "skipped") or r.get("truncated"))]
        if gaps:
            reasons.append(f"blocking rules not fully evaluated: {', '.join(gaps)}")
        if ctx["rule_problems"]:
            reasons.append(f"{len(ctx['rule_problems'])} invalid rule(s) in the governance repo")
        if ctx["constitution"]["status"] in ("missing", "modified", "unmanaged"):
            reasons.append(f"constitution is {ctx['constitution']['status']}")
    result = "FAIL" if reasons else "PASS"

    counts = {s: sum(1 for r in rules if r["status"] == s)
              for s in ("compliant", "violated", "unsure", "waived", "not_evaluated", "not_applicable", "skipped")}
    violations = [f for fs in by_rule.values() for f in fs if f["status"] == "violation"]
    sev = {r["id"]: r["severity"] for r in rules}
    v_block = sum(1 for v in violations if sev.get(v["rule_id"]) == "block")

    history_file = out / "history.jsonl"
    previous = None
    if history_file.exists():
        lines = [l for l in history_file.read_text(encoding="utf-8").splitlines() if l.strip()]
        previous = json.loads(lines[-1]) if lines else None
    summary = {
        "generated": now_iso(), "repo": ctx["repo"], "branch": ctx["branch"], "commit": ctx["commit"],
        "mode": ctx["scope"]["mode"], "governance_version": ctx["governance"]["version"],
        "constitution": ctx["constitution"]["status"], "drift_percent": drift, "rating": rating,
        "result": result, "rules": counts, "violations": len(violations), "blocking_violations": v_block,
    }
    with history_file.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(summary) + "\n")

    report = {"summary": summary, "fail_reasons": reasons, "constitution": ctx["constitution"],
              "scope": ctx["scope"], "rules": rules, "findings": by_rule, "rejected_agent_findings": rejected,
              "downgraded_agent_findings": downgraded, "agent_note": agent_note,
              "rule_problems": ctx["rule_problems"], "waiver_notes": waiver_notes}
    (out / "adr-drift-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (out / "adr-drift-report.md").write_text(render_markdown(ctx, report, previous), encoding="utf-8")

    print(f"ADR drift: {drift}% ({rating}) - {result}"
          + (f" ({'; '.join(reasons)})" if reasons else ""))
    print(f"  Rules: {counts['compliant']} compliant, {counts['violated']} violated, {counts['unsure']} need review, "
          f"{counts['not_evaluated']} not evaluated, {counts['not_applicable']} not applicable")
    print(f"  Violations: {len(violations)} ({v_block} blocking). Constitution: {ctx['constitution']['status']}.")
    if rejected:
        print(f"  Rejected agent findings (evidence not in code): {len(rejected)}")
    if agent_note:
        print(f"  Note: {agent_note}")
    print(f"  Report: {cfg['output_dir']}/adr-drift-report.md")
    return 1 if result == "FAIL" else 0


def md_escape(s):
    return str(s).replace("|", "\\|").replace("\n", " ")


def render_markdown(ctx, report, previous):
    s = report["summary"]
    rules = report["rules"]
    findings = report["findings"]
    scope = ctx["scope"]
    status_word = {"compliant": "Compliant", "violated": "Violated", "unsure": "Needs review", "waived": "Waived",
                   "not_evaluated": "Not evaluated", "not_applicable": "Not applicable", "skipped": "Skipped"}
    lines = ["# ADR Drift Report", ""]
    scope_desc = f"diff vs `{scope['base']}`" if scope["mode"] == "diff" else "full repository"
    lines.append(f"**Repo:** {s['repo']} · **Branch:** {s['branch'] or 'n/a'} · **Commit:** {s['commit'] or 'n/a'} · "
                 f"**Scope:** {scope_desc} ({len(scope['files'])} files) · **Governance:** "
                 f"{ctx['governance']['name']} v{s['governance_version']} · **Generated:** {s['generated']}")
    lines += ["", "## Summary", ""]
    trend = ""
    if previous:
        delta = round(s["drift_percent"] - previous.get("drift_percent", 0), 1)
        trend = f" ({'+' if delta > 0 else ''}{delta} pts vs previous run)"
    lines += [
        "| Drift | Rating | Result | Rules evaluated | Violations (blocking) | Needs review | Constitution |",
        "| --- | --- | --- | --- | --- | --- | --- |",
        f"| **{s['drift_percent']}%**{trend} | {s['rating']} | **{s['result']}** | "
        f"{s['rules']['compliant'] + s['rules']['violated'] + s['rules']['unsure']} | "
        f"{s['violations']} ({s['blocking_violations']}) | {s['rules']['unsure']} | {s['constitution']} |",
        "",
    ]
    if report["fail_reasons"]:
        lines.append("Failed because: " + "; ".join(report["fail_reasons"]) + ".")
        lines.append("")
    lines.append("Drift = weighted share of evaluated rules that are violated (blocking rules weigh 3, warnings 1). "
                 "Rules that need review are not counted as drift until a person decides.")
    lines.append("")
    c = report["constitution"]
    lines += ["## Constitution", "", f"**{c['status'].upper()}** · `{c['path']}` · {c['detail']}", ""]

    lines += ["## Results by rule", "",
              "| ADR | Rule | Severity | Check | Status | Findings |", "| --- | --- | --- | --- | --- | --- |"]
    order = {"violated": 0, "unsure": 1, "not_evaluated": 2, "waived": 3, "compliant": 4, "skipped": 5, "not_applicable": 6}
    for r in sorted(rules, key=lambda r: (order.get(r["status"], 9), r["id"])):
        n = sum(1 for f in findings.get(r["id"], []) if f["status"] == "violation")
        lines.append(f"| {r['adr']} | {r['id']}: {md_escape(r['statement'])} | {r['severity']} | {r['check']} | "
                     f"{status_word.get(r['status'], r['status'])} | {n or ''} |")
    lines.append("")

    viol_rules = [r for r in rules if r["status"] == "violated"]
    if viol_rules:
        lines += ["## Violations", ""]
        for r in sorted(viol_rules, key=lambda r: (r["severity"] != "block", r["id"])):
            lines += [f"### {r['id']} · {r['severity']} · {r['adr_title']}", "", r["statement"], ""]
            for f in findings.get(r["id"], []):
                if f["status"] != "violation":
                    continue
                loc = f"`{f['file']}:{f['line']}`" if f.get("file") and f.get("line") else \
                    (f"`{f['file']}`" if f.get("file") else "repo")
                lines.append(f"- {loc} ({f['source']}): `{md_escape(f.get('evidence', ''))[:200]}`")
                why = f.get("reason") or f.get("message")
                if why:
                    lines.append(f"  - Why: {md_escape(why)}")
                if f.get("suggested_fix") or f.get("fix"):
                    lines.append(f"  - Fix: {md_escape(f.get('suggested_fix') or f.get('fix'))}")
                if f.get("critic_note"):
                    lines.append(f"  - Critic: {md_escape(f['critic_note'])}")
            lines.append("")

    unsure = [f for fs in findings.values() for f in fs if f["status"] == "unsure"]
    if unsure:
        lines += ["## Needs human review", ""]
        for f in unsure:
            loc = f"`{f['file']}:{f['line']}`" if f.get("file") and f.get("line") else (f.get("file") or "repo")
            lines.append(f"- **{f['rule_id']}** {loc}: {md_escape(f.get('reason', ''))}")
        lines.append("")

    waived = [(rid, f) for rid, fs in findings.items() for f in fs if f["status"] == "waived"]
    if waived:
        lines += ["## Waived", ""]
        lines += [f"- **{rid}** `{f.get('file') or 'repo'}`: {md_escape(f['waiver'])}" for rid, f in waived]
        lines.append("")

    dropped = [f for f in report["downgraded_agent_findings"] if f.get("status") == "compliant"]
    if dropped:
        lines += ["## Dropped by the Critic", "",
                  "The Judge reported these, but the Critic's independent check found them compliant.", ""]
        for f in dropped:
            lines.append(f"- **{f['rule_id']}** `{f.get('file')}:{f.get('line')}`: {md_escape(f.get('critic_note') or '')}")
        lines.append("")

    if report["rejected_agent_findings"]:
        lines += ["## Rejected agent findings", "",
                  "These were dropped because the quoted code could not be found where the agent said it was.", ""]
        for f in report["rejected_agent_findings"]:
            lines.append(f"- {f.get('rule_id')} `{f.get('file')}:{f.get('line')}`: {md_escape(f['reason'])}")
        lines.append("")

    notes = []
    if report["agent_note"]:
        notes.append(report["agent_note"])
    if scope.get("note"):
        notes.append(scope["note"])
    notes += report["waiver_notes"]
    notes += [f"Rule problem: {p}" for p in report["rule_problems"]]
    if notes:
        lines += ["## Notes", ""] + [f"- {n}" for n in notes] + [""]
    return "\n".join(lines)


# ----------------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="ADR drift detection")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare", help="load rules, run deterministic checks, write the agent review queue")
    p.add_argument("--mode", choices=["diff", "full"])
    p.add_argument("--base")
    p.add_argument("--config", default=".adr-drift.yml")
    r = sub.add_parser("report", help="validate agent findings, score drift, write the report")
    r.add_argument("--config", default=".adr-drift.yml")
    r.add_argument("--strict", action="store_true", help="fail when a blocking rule could not be evaluated")
    args = ap.parse_args()
    sys.exit(cmd_prepare(args) if args.command == "prepare" else cmd_report(args))


if __name__ == "__main__":
    main()

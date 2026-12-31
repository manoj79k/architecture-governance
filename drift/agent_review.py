#!/usr/bin/env python3
"""Run the Judge and Critic agents in CI with Claude Code.

Run from the engineering repo, between `adr_drift.py prepare` and `adr_drift.py report --strict`.

The agents never see the PR checkout itself. Claude Code loads CLAUDE.md and .claude/ from folders it works in,
so a PR could plant its own instructions there. This script copies only plain source files into a clean review
folder, takes the agents from the governance repo, and allows nothing but reading files in that folder.

If an agent fails or returns invalid JSON twice, its rules stay unevaluated and the strict report fails.

Environment:
    ANTHROPIC_API_KEY or CLAUDE_CODE_OAUTH_TOKEN   how Claude Code signs in; the API key wins if both are set
    DRIFT_MODEL      optional Claude model name
    DRIFT_AGENT_CMD  optional replacement for the claude command, used by the tests. It is called with
                     two arguments, the agent name and the prompt, and prints the reply.
"""
import argparse
import concurrent.futures
import json
import os
import pathlib
import shlex
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
INSTRUCTION_FILES = {"agents.md", "claude.md", "claude.local.md", "gemini.md", "review.md", "skill.md",
                     "copilot-instructions.md"}
MAX_GROUPS = 4
TIMEOUT_SECONDS = 900


def copy_source(repo, target, roots=("src",)):
    """Copy regular files only: no symlinks, no dot folders, no agent instruction files."""
    for root in roots:
        for folder, dirs, files in os.walk(repo / root):
            here = pathlib.Path(folder)
            dirs[:] = [d for d in dirs if not d.startswith(".") and not (here / d).is_symlink()]
            for name in files:
                source = here / name
                lower = name.lower()
                if source.is_symlink() or name.startswith(".") or lower in INSTRUCTION_FILES \
                        or lower.endswith((".agent.md", ".instructions.md", ".prompt.md")):
                    continue
                dest = target / source.relative_to(repo)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, dest)


def group_rules(queue):
    """At most MAX_GROUPS groups of about 3 rules. Rules of one ADR stay together."""
    by_adr = {}
    for rule in queue:
        by_adr.setdefault(rule["adr"], []).append(rule["rule_id"])
    count = min(MAX_GROUPS, max(1, -(-len(queue) // 3)))
    groups = [[] for _ in range(count)]
    for ids in sorted(by_adr.values(), key=len, reverse=True):
        min(groups, key=len).extend(ids)
    return [g for g in groups if g]


def instructions(agent):
    """The agent's instructions from the governance repo, without the front matter."""
    text = (HERE / "agents" / f"{agent}.md").read_text(encoding="utf-8")
    return text.split("---\n", 2)[2].strip()


def command(agent, prompt):
    custom = os.environ.get("DRIFT_AGENT_CMD")
    if custom:
        return [*shlex.split(custom), agent, prompt]
    # --tools leaves only the read tools, --restricted keeps them inside the review folder, and --safe-mode
    # ignores CLAUDE.md, skills, hooks and plugins.
    cmd = ["claude", "-p", prompt, f"--system-prompt={instructions(agent)}", "--output-format=text",
           "--tools=Read,Grep,Glob", "--restricted", "--safe-mode", "--strict-mcp-config",
           "--disable-slash-commands", "--permission-mode=dontAsk", "--no-session-persistence"]
    if os.environ.get("DRIFT_MODEL"):
        cmd.append(f"--model={os.environ['DRIFT_MODEL']}")
    return cmd


def parse_json(text, key):
    """Return the first JSON object in the reply that has a list under `key`."""
    decoder, start = json.JSONDecoder(), text.find("{")
    while start != -1:
        try:
            data, _ = decoder.raw_decode(text, start)
            if isinstance(data, dict) and isinstance(data.get(key), list):
                return data
        except json.JSONDecodeError:
            pass
        start = text.find("{", start + 1)
    raise ValueError(f"no JSON object with '{key}' in the reply")


def ask(agent, prompt, key, review_dir, env, complete):
    """Call an agent, check its reply, and retry once."""
    error = None
    for _ in range(2):
        full = prompt if error is None else f"{prompt}\n\nYour previous reply was rejected: {error}. Reply again."
        try:
            res = subprocess.run(command(agent, full), cwd=review_dir, env=env, capture_output=True, text=True,
                                 timeout=TIMEOUT_SECONDS, stdin=subprocess.DEVNULL)
            if res.returncode != 0:
                raise ValueError(f"exit code {res.returncode}: {(res.stderr or res.stdout).strip()[-400:]}")
            data = parse_json(res.stdout, key)
            missing = complete(data[key])
            if missing:
                raise ValueError(f"nothing returned for {', '.join(missing)}")
            return data
        except (ValueError, subprocess.TimeoutExpired, OSError) as exc:
            error = str(exc)
            print(f"  {agent}: {error}", file=sys.stderr)
    return None


def clean(items):
    """Keep well-formed entries and drop the review folder's code/ prefix from paths."""
    out = []
    for item in items:
        if isinstance(item, dict):
            path = item.get("file")
            if isinstance(path, str) and path.startswith("code/"):
                item = {**item, "file": path[len("code/"):]}
            item.pop("critic", None)       # only the Critic decides this
            out.append(item)
    return out


def main():
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    repo = pathlib.Path.cwd().resolve()
    work = repo / ".adr-drift" / "work"
    queue = json.loads((work / "review-queue.json").read_text(encoding="utf-8"))["rules"]
    if not queue:
        print("Agent review: no rules to judge for this change")
        return 0

    with tempfile.TemporaryDirectory(prefix="drift-", dir=os.environ.get("RUNNER_TEMP")) as tmp:
        review, home = pathlib.Path(tmp) / "review", pathlib.Path(tmp) / "claude-home"
        review.mkdir()
        home.mkdir()
        copy_source(repo, review / "code")
        for name in ("review-queue.json", "diff.patch"):
            if (work / name).is_file():
                shutil.copyfile(work / name, review / name)
        # An unset GitHub secret arrives as an empty string, so drop empty values.
        env = {k: v for k, v in os.environ.items() if v}
        env.update(CLAUDE_CONFIG_DIR=str(home), DISABLE_AUTOUPDATER="1", CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")

        groups = group_rules(queue)
        print(f"Agent review: {len(queue)} rules, {len(groups)} judge(s)")

        def judge(ids):
            return ask("adr-drift-judge", f"Evaluate these rules from review-queue.json: {', '.join(ids)}.",
                       "evaluations", review, env,
                       lambda items: [i for i in ids if i not in {x.get("rule_id") for x in items if isinstance(x, dict)}])

        with concurrent.futures.ThreadPoolExecutor(MAX_GROUPS) as pool:
            replies = list(pool.map(judge, groups))

        findings, violations = work / "findings", []
        findings.mkdir(exist_ok=True)
        for n, (ids, reply) in enumerate(zip(groups, replies), 1):
            if reply is None:
                print(f"  Judge {n} failed; not evaluated: {', '.join(ids)}", file=sys.stderr)
                continue
            items = [x for x in clean(reply["evaluations"]) if x.get("rule_id") in ids]
            violations += [x for x in items if x.get("status") == "violation"]
            (findings / f"judge-{n}.json").write_text(json.dumps({"evaluations": items}, indent=2), encoding="utf-8")

        if violations:
            print(f"Critic: checking {len(violations)} violation(s)")
            (review / "judge-findings.json").write_text(json.dumps({"evaluations": violations}, indent=2),
                                                        encoding="utf-8")

            def unanswered(items):
                seen = {(x.get("rule_id"), str(x.get("file") or "").removeprefix("code/"), str(x.get("line")))
                        for x in items if isinstance(x, dict)}
                return [v["rule_id"] for v in violations
                        if (v["rule_id"], str(v.get("file") or ""), str(v.get("line"))) not in seen]

            reply = ask("adr-drift-critic", "Review every violation in judge-findings.json.", "verdicts", review, env,
                        unanswered)
            if reply is None:
                # Without a verdict, violations would only be "needs review". Remove them so strict mode fails.
                print("  Critic failed; the violated rules count as not evaluated", file=sys.stderr)
                bad = {v["rule_id"] for v in violations}
                for path in findings.glob("judge-*.json"):
                    data = json.loads(path.read_text(encoding="utf-8"))
                    data["evaluations"] = [x for x in data["evaluations"] if x.get("rule_id") not in bad]
                    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
            else:
                (findings / "critic.json").write_text(json.dumps({"verdicts": clean(reply["verdicts"])}, indent=2),
                                                      encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

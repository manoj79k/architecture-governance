---
description: "Check this repo's code against the ADRs in the governance repo and write a drift report. Use after implementation and before opening a pull request."
---

# ADR drift check

User input: $ARGUMENTS

A script does the mechanical checks and the scoring. You do the judgment, in two passes. Run every command from
the repo root. Do not change source code: write only under `.adr-drift/`.

## 1. Prepare

```bash
python3 .specify/extensions/drift/scripts/adr_drift.py prepare
```

- If the user input contains `full`, add `--mode full` to check the whole repo instead of the diff.
- If it contains `base=<branch>`, add `--base <branch>`.
- If PyYAML is missing, ask before running `pip install pyyaml`.
- If the constitution is not CURRENT, say so in the summary.

If the script reports nothing to review, go to step 4.

## 2. Judge

Read `.adr-drift/work/review-queue.json`. For each rule, read its files and any related file the decision depends
on, then apply its `guidance`. Follow `.specify/extensions/drift/references/review-guide.md`. Write
`.adr-drift/work/findings/judge-1.json` in the format from
`.specify/extensions/drift/references/findings-schema.md`. Include an entry for every rule in the queue.

## 3. Critic

Now try to disprove every violation. If you can start a subagent, use one with a fresh context for this pass.
Write `.adr-drift/work/findings/critic.json`. A violation counts only when its verdict is `confirmed`.

## 4. Report

```bash
python3 .specify/extensions/drift/scripts/adr_drift.py report --strict
```

Exit code 1 means the result is FAIL. That is a result, not an error.

## 5. Summary

Tell the user the drift percentage, PASS or FAIL, and the constitution status. List blocking violations first:
rule ID, `file:line`, why, and the fix. Offer to fix them, change code only if the user agrees, then run this
check again.

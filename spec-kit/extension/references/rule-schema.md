# ADR rule schema (for governance repo authors)

Each ADR is a Markdown file in the governance repo's `adrs/` folder with YAML front matter. Only ADRs with
`status: accepted` are checked. Superseded, proposed and deprecated ADRs are ignored.

```yaml
---
adr: ADR-006
title: Request bodies are validated with Bean Validation
status: accepted            # proposed | accepted | superseded | deprecated
date: 2026-02-03
owner: API Governance
supersedes: ADR-00X         # optional
rules:
  - id: ADR-006-R1          # unique, stable: findings and history refer to it
    statement: Every @RequestBody parameter is annotated with @Valid or @Validated.
    severity: block         # block = MUST (fails the check), warn = SHOULD
    scope: ["src/main/java/**/*Controller.java"]   # gitignore-style globs, ** spans folders
    check: pattern          # pattern | exists | command | llm
    forbid: '^(?!.*@Valid).*@RequestBody'
    message: "@RequestBody without @Valid"
    fix: Add @Valid before @RequestBody.
---
```

## Check types

Prefer deterministic checks. Use `llm` only when the rule needs judgment.

| check | Fields | Violation when |
| --- | --- | --- |
| `pattern` | `forbid` (regex or list): checked line by line. `require` (regex or list): checked against the whole file. `when` (optional regex): only files that match it are checked. `ignore_comments` (default true). | A `forbid` regex matches a line, or a `require` regex is missing from a file in scope. |
| `exists` | `paths` (globs, searched across the whole repo). `contains` (optional regex). | No file matches `paths` (with `contains`). Runs only when files in `scope` are part of the run. |
| `command` | `command` (shell), `timeout` (seconds). Use for ArchUnit, Semgrep, Spectral or oasdiff. | The command exits non-zero. Exit 127, or "not found", marks the rule as skipped. |
| `llm` | `guidance` (how to decide), `examples` (`compliant` / `violating`). | The agent's Judge pass finds it and the Critic pass confirms it. |

Regexes use Python syntax. In YAML, put them in single quotes and double any single quote inside.

## Writing good llm rules

- Phrase the `statement` as something you can check in the code, not as an aspiration.
- Put the decision procedure in `guidance`: what to look for, what is compliant, what is a violation, and
  when to answer `unsure`.
- Add one compliant and one violating example. Agents follow examples closely.
- Keep `scope` tight. Every file in scope is a file the agent has to read.

## Versioning

Bump `VERSION` in the governance repo when rules change, then run `tools/generate_constitution.py` and
release a tag. Engineering repos update the preset. The drift check flags repos whose
constitution is outdated or was edited locally.

# architecture-governance

The source of truth for enterprise API standards. Architects own this repo. Engineering repos receive the rules
through Spec Kit, and every pull request is checked against them.

```
adrs/*.md                      decisions with machine-checkable rules    <- edit these
constitution/workflow.partial.md   technology baseline and workflow      <- edit this
waivers.yml                    approved, time-limited exceptions         <- edit this
        |
        |  tools/generate_constitution.py
        v
constitution/                  generated constitution and rules.json
spec-kit/preset/               delivers the constitution to engineering repos
spec-kit/extension/            adds /speckit-drift-check, which runs after /speckit-implement
drift/                         Judge and Critic agents, CI settings and runner
.github/workflows/governance-drift.yml   the pull request gate
```

## Change a rule

1. Edit or add an ADR in `adrs/`. The rule format is in `spec-kit/extension/references/rule-schema.md`.
2. Bump `VERSION`. Then run `python3 tools/generate_constitution.py` and `python3 -m pytest`.
3. Open a pull request. After approval and merge, tag it: `git tag v1.6.0 && git push origin v1.6.0`.
4. Set the `GOVERNANCE_REF` organization variable to the new tag. Engineering repos update their preset.

Only ADRs with `status: accepted` are enforced.

## How the gate decides

| Check | Done by | Can block |
| --- | --- | --- |
| `pattern`, `exists`, `command` | Script | Yes, if severity is `block` |
| `llm` | Claude Judge, then Claude Critic | Yes, if severity is `block`, the quoted code is really in the file, and the Critic confirms it |

The agents run on Claude Code. Each repo the gate checks needs one secret: `ANTHROPIC_API_KEY` or
`CLAUDE_CODE_OAUTH_TOKEN`. The optional `DRIFT_MODEL` variable picks the Claude model.

The gate fails closed: if a blocking rule could not be evaluated, the result is FAIL. A finding the Critic is
unsure about does not block. It is listed as "needs human review".

| ADR | Decision | Status |
| --- | --- | --- |
| 001 | Version APIs with the Accept header | Superseded by 002 |
| 002 | URL path versioning | Accepted |
| 003 | Contract-first with OpenAPI 3 | Accepted |
| 004 | Plural, kebab-case resource URLs | Accepted |
| 005 | Errors as Problem Details | Accepted |
| 006 | Bean Validation on request bodies | Accepted |
| 007 | Paginated collections | Accepted |
| 008 | Idempotency-Key on creates | Accepted |
| 009 | OAuth 2.0, no embedded credentials | Accepted |
| 010 | Layered structure | Accepted (new, review it) |
| 011 | Timeouts and circuit breakers | Accepted (new, review it) |
| 012 | Oracle through Flyway | Accepted (new, review it) |
| 013 | No personal data in logs | Accepted (new, review it) |

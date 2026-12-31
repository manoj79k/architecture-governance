# Findings file formats

All agent output goes under `.adr-drift/work/findings/`. The prepare step empties this folder, so each run starts
clean.

| File | Written by | Content |
| --- | --- | --- |
| `judge-1.json`, `judge-2.json`, ... | One `adr-drift-judge` subagent each | `{"evaluations": [...]}` |
| `critic.json` | The `adr-drift-critic` subagent | `{"verdicts": [...]}` |

The report script also accepts a single legacy file, `.adr-drift/work/agent-findings.json`, in the judge format
with an inline `"critic": "confirmed"` on each confirmed violation. It is used when one agent does both passes.

## Judge evaluations

```json
{
  "evaluations": [
    {
      "rule_id": "ADR-005-R2",
      "status": "violation",
      "file": "src/main/java/com/acme/orders/api/FundOrderController.java",
      "line": 45,
      "evidence": "return ResponseEntity.status(500).body(Map.of(\"error\", e.getMessage()));",
      "reason": "Raw exception message returned in an ad-hoc map instead of ProblemDetail.",
      "suggested_fix": "Remove the try/catch; let the @RestControllerAdvice return ProblemDetail."
    },
    { "rule_id": "ADR-007-R2", "status": "compliant", "reason": "size is capped with @Max(100), default 20." },
    {
      "rule_id": "ADR-003-R2",
      "status": "unsure",
      "file": "src/main/java/com/acme/orders/api/FundOrderController.java",
      "line": 41,
      "evidence": "@GetMapping(\"/{orderId}/status\")",
      "reason": "Spec documents /{id}/status; cannot tell whether the rename is intended."
    }
  ]
}
```

| Field | Required | Meaning |
| --- | --- | --- |
| `rule_id` | always | A rule ID from `review-queue.json`. Any other ID is rejected. |
| `status` | always | `violation`, `compliant` or `unsure`. |
| `file` | violation, unsure | Repo-relative path, as listed in the queue. |
| `line` | violation, unsure | 1-based line of the quoted code. |
| `evidence` | violation, unsure | Code copied exactly from that line. Checked within 3 lines of `line`, and rejected if not found. |
| `absence` | optional | `true` when the problem is something missing. Then `line` and `evidence` may be omitted and `file` may be `null`. |
| `reason` | always | One sentence on why. |
| `suggested_fix` | violation | One sentence on how to fix it. |

## Critic verdicts

```json
{
  "verdicts": [
    {
      "rule_id": "ADR-005-R2",
      "file": "src/main/java/com/acme/orders/api/FundOrderController.java",
      "line": 45,
      "verdict": "confirmed",
      "note": "ApiExceptionHandler exists, but the local catch returns before the advice can handle it."
    }
  ]
}
```

Verdicts match violations on `rule_id` + `file` + `line`. The possible verdicts:

- **`confirmed`:** the violation counts as drift.
- **`compliant`:** the violation is dropped, and the note is kept in the report.
- **`unsure`:** the violation moves to "needs human review".

A violation with no matching verdict also goes to "needs human review".

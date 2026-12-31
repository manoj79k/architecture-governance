---
adr: ADR-004
title: Resource-oriented URLs with plural, kebab-case nouns
status: accepted
date: 2026-01-20
owner: API Governance
rules:
  - id: ADR-004-R1
    statement: URL paths name resources, not actions; no verbs such as get, create, update or delete in paths.
    severity: warn
    scope: ["src/main/java/**/*Controller.java"]
    check: pattern
    forbid: '(?i)@(Get|Post|Put|Patch|Delete|Request)Mapping\([^)]*"[^"]*/(get|create|update|delete|fetch|add|remove|save)[a-z]*'
    message: Verb in URL path; the HTTP method should carry the action.
    fix: Use the resource noun and the HTTP method, for example POST /api/v1/orders instead of /api/v1/createOrder.
  - id: ADR-004-R2
    statement: Collection resources use plural nouns in kebab-case (for example /fund-orders, not /fundOrder or /fund_orders).
    severity: warn
    scope: ["src/main/java/**/*Controller.java"]
    check: llm
    guidance: >
      Check each literal path segment (ignore {pathVariables}). Violation for singular collection names,
      camelCase or snake_case segments. Report one finding per offending mapping.
---

# ADR-004: Resource-oriented URLs with plural, kebab-case nouns

## Decision

Paths identify resources; HTTP methods carry the action. Collections are plural, kebab-case nouns.

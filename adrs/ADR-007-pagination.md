---
adr: ADR-007
title: Collection endpoints are paginated
status: accepted
date: 2026-02-10
owner: API Governance
rules:
  - id: ADR-007-R1
    statement: Collection endpoints do not return unbounded lists.
    severity: warn
    scope: ["src/main/java/**/*Controller.java"]
    check: pattern
    forbid: 'ResponseEntity<\s*List<|public\s+List<'
    message: Controller returns an unbounded List.
    fix: Return a page (Page<T> or a page DTO with items, page, size, total) and accept page and size parameters.
  - id: ADR-007-R2
    statement: Page size has a default and a maximum of 100.
    severity: warn
    scope: ["src/main/java/**/*Controller.java"]
    check: llm
    guidance: >
      For each paginated endpoint, check that size (or limit) has a default and is capped at 100,
      for example @Max(100) or an explicit Math.min. Violation if a client can request any size.
---

# ADR-007: Collection endpoints are paginated

## Decision

Collections are always paginated (page/size or cursor). Default size 20, maximum 100.

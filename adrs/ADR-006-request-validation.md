---
adr: ADR-006
title: Request bodies are validated with Bean Validation
status: accepted
date: 2026-02-03
owner: API Governance
rules:
  - id: ADR-006-R1
    statement: Every @RequestBody parameter is annotated with @Valid or @Validated.
    severity: block
    scope: ["src/main/java/**/*Controller.java"]
    check: pattern
    forbid: '^(?!.*@Valid).*@RequestBody'
    message: "@RequestBody without @Valid: the request is not validated."
    fix: Add @Valid before @RequestBody and constraint annotations (@NotNull, @Size, ...) on the DTO.
---

# ADR-006: Request bodies are validated with Bean Validation

## Decision

Validation happens at the API edge with Jakarta Bean Validation; invalid requests return 400 Problem Details.

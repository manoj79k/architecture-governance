---
adr: ADR-001
title: Version APIs with the Accept header
status: superseded
superseded_by: ADR-002
date: 2023-04-02
owner: API Governance
rules:
  - id: ADR-001-R1
    statement: API versions are selected with a vendor media type in the Accept header.
    severity: warn
    scope: ["src/main/java/**/*Controller.java"]
    check: pattern
    require: 'produces\s*=\s*"application/vnd\.'
    message: Controller does not declare a versioned vendor media type.
---

# ADR-001: Version APIs with the Accept header

Superseded by ADR-002 (URL path versioning). Kept for history. Superseded ADRs are never checked.

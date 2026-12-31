---
adr: ADR-002
title: Public REST APIs are versioned in the URL path
status: accepted
date: 2026-01-15
supersedes: ADR-001
owner: API Governance
rules:
  - id: ADR-002-R1
    statement: Every REST controller declares a class-level base path that starts with /api/v{n}/.
    severity: block
    scope: ["src/main/java/**/*Controller.java"]
    check: pattern
    require: '@RequestMapping\(\s*(value\s*=\s*|path\s*=\s*)?"/api/v\d+/'
    message: Controller has no versioned /api/v{n}/ base path.
    fix: Add @RequestMapping("/api/v1/<resource>") at class level.
  - id: ADR-002-R2
    statement: Breaking changes ship under a new major version path; existing versions keep their request and response contracts.
    severity: warn
    scope: ["src/main/java/**/*Controller.java", "src/main/java/**/dto/**/*.java"]
    check: llm
    guidance: >
      Look for removed or renamed fields in request/response DTOs, changed HTTP methods,
      or changed paths under an existing /api/v{n}/ prefix. Compliant if breaking changes
      are introduced under a new version (for example /api/v2/) and v1 is left intact.
      If you cannot see the previous version of the contract (git diff), mark it unsure.
---

# ADR-002: Public REST APIs are versioned in the URL path

## Context

Header-based versioning (ADR-001) was applied inconsistently and was hard to route at the gateway.

## Decision

All public REST APIs carry the major version in the URL path: `/api/v{n}/...`.
A breaking change creates a new major version; the old version stays until its consumers migrate.

## Consequences

- Gateway routing and monitoring can key on the path.
- Teams keep two versions alive during migrations.

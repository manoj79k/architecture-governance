---
adr: ADR-003
title: APIs are contract-first with OpenAPI 3
status: accepted
date: 2026-01-20
owner: API Governance
rules:
  - id: ADR-003-R1
    statement: Every service that exposes REST endpoints has an OpenAPI 3 specification in the repo.
    severity: block
    scope: ["src/main/java/**/*Controller.java"]
    check: exists
    paths: ["src/main/resources/openapi/*.yaml", "src/main/resources/openapi/*.yml", "api/openapi.yaml", "openapi.yaml"]
    contains: '(?m)^openapi:\s*["'']?3\.'
    message: No OpenAPI 3 specification found for this service.
    fix: Add src/main/resources/openapi/<service>.yaml and generate or validate controllers from it.
  - id: ADR-003-R2
    statement: Implemented endpoints match the OpenAPI contract (paths, methods, path parameters, documented response codes).
    severity: block
    scope: ["src/main/java/**/*Controller.java", "src/main/resources/openapi/*.y*ml"]
    check: llm
    guidance: >
      Build two lists: (1) every endpoint in the controllers (HTTP method + full path, including the
      class-level base path), and (2) every operation in the OpenAPI file. Violation for an endpoint that is
      not in the spec, a spec operation with a different method or path parameter names, or a status code the
      controller returns that the spec does not document. Report each mismatch as its own finding.
---

# ADR-003: APIs are contract-first with OpenAPI 3

## Decision

The OpenAPI document is the source of truth for each API. It is reviewed before implementation,
published to the API catalog, and implementations must match it.

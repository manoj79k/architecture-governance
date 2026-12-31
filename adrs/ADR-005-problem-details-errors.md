---
adr: ADR-005
title: Errors are returned as RFC 9457 Problem Details
status: accepted
date: 2026-02-03
owner: API Governance
rules:
  - id: ADR-005-R1
    statement: Stack traces are never printed or returned to clients.
    severity: block
    scope: ["src/main/java/**/*.java"]
    check: pattern
    forbid: 'printStackTrace\(|getStackTrace\('
    message: Stack trace printed or exposed.
    fix: Log through the logger with a correlation ID and return a Problem Details response.
  - id: ADR-005-R2
    statement: Error responses use application/problem+json (Spring ProblemDetail) from a central @RestControllerAdvice; raw exception messages are not returned to clients.
    severity: block
    scope: ["src/main/java/**/*.java"]
    check: llm
    guidance: >
      Look at exception handling in controllers and advice classes. Compliant if errors are mapped in a
      @RestControllerAdvice that returns ProblemDetail (or ErrorResponse) with type, title, status and detail.
      Violation if a controller catches exceptions and returns e.getMessage(), a custom ad-hoc error map,
      or a 500 with internal details. Missing advice class for a service with controllers is a violation.
---

# ADR-005: Errors are returned as RFC 9457 Problem Details

## Decision

All error responses follow RFC 9457 (application/problem+json). Exceptions are translated centrally;
clients never see stack traces or internal messages.

---
adr: ADR-013
title: Logs are structured and contain no personal data
status: accepted
date: 2026-12-30
owner: Security Architecture
rules:
  - id: ADR-013-R1
    statement: Code logs through SLF4J, never System.out or System.err.
    severity: block
    scope: ["src/main/java/**/*.java"]
    check: pattern
    forbid: 'System\.(out|err)\.'
    message: Console output instead of a logger.
    fix: Use an SLF4J logger.
  - id: ADR-013-R2
    statement: Personal data (name, email, phone, address, date of birth) and credentials are never written to logs.
    severity: block
    scope: ["src/main/java/**/*.java"]
    check: llm
    guidance: >
      Check every log statement, including exceptions and whole objects passed as arguments. Violation if it logs
      personal data directly, or logs a request, DTO, entity or record whose toString() includes personal data.
      Logging generated ids, status codes and counts is compliant.
---

# ADR-013: Logs are structured and contain no personal data

## Context

Logs are copied to many systems and kept for a long time, so personal data in them is hard to remove.

## Decision

Services log through SLF4J and identify customers by generated id only.

## Consequences

- Support staff look up customers by id instead of searching logs by email.

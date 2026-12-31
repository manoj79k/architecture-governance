---
adr: ADR-008
title: Create operations accept an Idempotency-Key header
status: accepted
date: 2026-03-01
owner: API Governance
rules:
  - id: ADR-008-R1
    statement: Controllers with POST endpoints accept an Idempotency-Key request header.
    severity: warn
    scope: ["src/main/java/**/*Controller.java"]
    check: pattern
    when: '@PostMapping'
    require: 'Idempotency-Key'
    message: POST endpoint without an Idempotency-Key header.
    fix: Add @RequestHeader("Idempotency-Key") String idempotencyKey to create operations.
  - id: ADR-008-R2
    statement: For orders, payments and transactions, the Idempotency-Key is required and honored; a retry with the same key returns the original result without creating a duplicate.
    severity: block
    scope: ["src/main/java/**/*Controller.java", "src/main/java/**/service/**/*.java"]
    check: llm
    guidance: >
      Follow each POST that creates an order, payment or transaction into its service.
      Compliant if the key is required and stored with the result, and a repeated key returns the stored
      result (or 409 for a different payload). Violation if the header is optional, ignored, or only logged.
---

# ADR-008: Create operations accept an Idempotency-Key header

## Decision

Clients retry. Create operations must be safe to retry, so they take an Idempotency-Key and replay the
original response for a repeated key.

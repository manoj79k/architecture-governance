---
adr: ADR-009
title: APIs are secured with OAuth 2.0 and never embed credentials
status: accepted
date: 2026-03-15
owner: Security Architecture
rules:
  - id: ADR-009-R1
    statement: Credentials, keys and tokens are never hardcoded; they come from the secrets manager or the environment.
    severity: block
    scope: ["src/**"]
    check: pattern
    forbid: '(?i)(password|passwd|secret|api[_-]?key|token)\s*[=:]\s*"[^"$\{][^"]*"'
    message: Possible hardcoded credential.
    fix: Read the value from AWS Secrets Manager or an environment variable.
  - id: ADR-009-R2
    statement: Every endpoint requires an authenticated OAuth 2.0 bearer token; permitAll is allowed only for health and API docs; write operations require a scope or role.
    severity: block
    scope: ["src/main/java/**/*.java"]
    check: llm
    guidance: >
      Read the SecurityFilterChain configuration and the controllers. Violation if permitAll covers anything
      other than actuator health/info or OpenAPI docs, if there is no resource-server (JWT) configuration,
      or if POST/PUT/PATCH/DELETE endpoints have no scope or role check (@PreAuthorize or requestMatchers).
---

# ADR-009: APIs are secured with OAuth 2.0 and never embed credentials

## Decision

APIs are OAuth 2.0 resource servers validating JWTs. Secrets live in AWS Secrets Manager.

---
adr: ADR-011
title: Remote calls are bounded and fail fast
status: accepted
date: 2026-12-30
owner: Enterprise Architecture
rules:
  - id: ADR-011-R1
    statement: HTTP clients are never created with default (unbounded) settings.
    severity: block
    scope: ["src/main/java/**/*.java"]
    check: pattern
    forbid: 'new\s+RestTemplate\(\s*\)|RestClient\.create\(|WebClient\.create\(|HttpClient\.newHttpClient\('
    message: HTTP client created without explicit timeouts.
    fix: Build the client in a configuration class with connect and read timeouts.
  - id: ADR-011-R2
    statement: Every call to another service has a connect timeout, a read timeout and a circuit breaker; retries are limited and used only for idempotent calls.
    severity: block
    scope: ["src/main/java/**/client/**/*.java", "src/main/java/**/*Client.java"]
    check: llm
    guidance: >
      For each outbound HTTP or messaging call, find its timeouts (client configuration or properties) and its
      circuit breaker (for example Resilience4j @CircuitBreaker). Violation if either is missing, if retries are
      unlimited, or if a non-idempotent call is retried without an idempotency key. If the settings live in a
      shared library you cannot see, answer unsure.
  - id: ADR-011-R3
    statement: The database connection pool sets a connection timeout, so requests fail fast when the pool is exhausted.
    severity: warn
    scope: ["src/main/resources/application.yml", "src/main/resources/application.yaml"]
    check: pattern
    require: 'connection-timeout:\s*\S+'
    message: No connection-timeout for the database pool.
    fix: Set spring.datasource.hikari.connection-timeout, for example 2000 (ms).
---

# ADR-011: Remote calls are bounded and fail fast

## Context

One slow dependency can exhaust threads and take down a tier 0 service.

## Decision

Every remote call has a timeout and a circuit breaker. Retries use backoff, have a limit, and apply only to
idempotent calls. Waiting for a database connection is bounded too.

## Consequences

- A failing dependency degrades one feature instead of the whole service.
- Teams must choose and tune timeout values per dependency.

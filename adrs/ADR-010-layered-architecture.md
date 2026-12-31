---
adr: ADR-010
title: Services use a layered structure (api, service, repository)
status: accepted
date: 2026-12-30
owner: Enterprise Architecture
rules:
  - id: ADR-010-R1
    statement: Controllers call services only; they never import repositories or JPA entities.
    severity: block
    scope: ["src/main/java/**/*Controller.java"]
    check: pattern
    forbid: '^\s*import\s+(?!org\.springframework\.http\.)[\w.]+(Repository|Entity)\s*;|^\s*import\s+[\w.]+\.(repository|entity)\.'
    message: Controller depends on the persistence layer.
    fix: Move the call into a service and return a DTO.
  - id: ADR-010-R2
    statement: API request and response types are DTOs without persistence annotations.
    severity: block
    scope: ["src/main/java/**/dto/**/*.java"]
    check: pattern
    forbid: 'jakarta\.persistence|@Entity\b|@Table\b'
    message: Persistence annotation in an API type.
    fix: Keep the JPA entity in the repository package and map it to a DTO in the service.
  - id: ADR-010-R3
    statement: Controllers contain no business logic; they map HTTP to one service call and the result back to HTTP.
    severity: warn
    scope: ["src/main/java/**/*Controller.java"]
    check: llm
    guidance: >
      Compliant if each handler validates input through annotations, calls a service, and builds the response
      (status, Location header, body). Violation if a handler makes business decisions, for example duplicate
      checks, status transitions, calculations or multi-step orchestration.
---

# ADR-010: Services use a layered structure (api, service, repository)

## Context

Generated code tends to put everything in the controller, which makes rules hard to test and reuse.

## Decision

Each service has an `api` layer (controllers, DTOs, error advice), a `service` layer (business rules) and a
`repository` layer (JPA entities, repositories). Dependencies point one way: api to service to repository.

## Consequences

- Business rules can be unit tested without HTTP or a database.
- A small mapping step exists between entities and DTOs.

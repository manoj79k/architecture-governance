---
adr: ADR-012
title: Oracle schemas change only through Flyway migrations
status: accepted
date: 2026-12-30
owner: Data Architecture
rules:
  - id: ADR-012-R1
    statement: A service with JPA entities has versioned Flyway migrations in the repo.
    severity: block
    scope: ["src/main/java/**/*Entity.java", "src/main/java/**/*Repository.java"]
    check: exists
    paths: ["src/main/resources/db/migration/V*__*.sql"]
    message: No Flyway migration found for this service.
    fix: Add src/main/resources/db/migration/V1__<description>.sql.
  - id: ADR-012-R2
    statement: Hibernate never creates or alters the schema.
    severity: block
    scope: ["src/main/resources/application*.yml", "src/main/resources/application*.yaml", "src/main/resources/application*.properties"]
    check: pattern
    forbid: '(ddl-auto|hbm2ddl\.auto)\s*[:=]\s*["'']?(create|create-drop|update)\b'
    message: Hibernate is allowed to change the schema.
    fix: Set spring.jpa.hibernate.ddl-auto to validate and add a Flyway migration.
  - id: ADR-012-R3
    statement: Entities match the migrations, and every uniqueness rule in the code is also a database constraint.
    severity: block
    scope: ["src/main/java/**/*Entity.java", "src/main/java/**/service/**/*.java", "src/main/resources/db/migration/*.sql"]
    check: llm
    guidance: >
      Compare each entity's table, columns, lengths and nullability with the migrations. Then list the uniqueness
      checks in services (existsBy..., findBy... before save). Violation for a mapped column that no migration
      creates, or for a uniqueness check with no matching UNIQUE constraint, because two concurrent requests can
      both pass the check.
---

# ADR-012: Oracle schemas change only through Flyway migrations

## Context

Schema changes made by Hibernate or by hand cannot be reviewed, repeated or rolled forward safely.

## Decision

Oracle is the system of record. Every schema change is a reviewed, versioned Flyway migration in the service
repo, and Hibernate only validates the schema. The database enforces uniqueness, not only the code.

## Consequences

- Each environment reaches the same schema the same way.
- A released migration is never edited; a fix is a new migration.

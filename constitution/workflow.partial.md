## Technology Baseline

- Java 21, Spring Boot 4.x, Maven.
- Oracle Database with Flyway migrations.
- OAuth 2.0 resource server with JWT.

## Development Workflow

- Work follows Spec Kit: specify, clarify, plan, tasks, analyze, implement, converge.
- Every plan has a Constitution Check that lists each applicable rule ID as pass, fail or exception.
- Tasks that satisfy a rule name its ID, for example `(ADR-008-R2)`.
- Every feature has unit tests for business rules and API tests for each documented response code.
- `/speckit-drift-check` runs after implementation. Blocking findings are fixed before the pull request opens.
- An exception needs a waiver in the governance repo (`waivers.yml`) with an owner, a reason and an expiry date.

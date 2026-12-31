# Review guide: Judge and Critic

## Judge pass

Work rule by rule, not file by file. It keeps one standard in mind at a time and gives more consistent
verdicts.

1. Restate the rule to yourself as a yes/no question about the code. Example for ADR-005-R2: "Can any
   error response reach the client without going through a ProblemDetail advice?"
2. Find the relevant code first (annotations, method names, config keys), then read the surrounding method.
3. Decide using the rule's `guidance`. Guidance wins over your general preferences. If the ADR allows an
   exception (for example permitAll for health endpoints), do not flag it.
4. Quote the single most telling line as `evidence`, copied exactly.

What counts as a violation:

- The code clearly does what the rule forbids, or clearly lacks what it requires, in production code.
- A required element is missing everywhere it should be (use `"absence": true`).

What is not a violation:

- Test code, generated code or examples, unless the rule says otherwise.
- A pattern that looks wrong but is handled by another component you can see (a filter, an advice class,
  a base class or a shared library call).
- Style differences that the rule does not mention.

Use `unsure` when:

- The answer depends on code outside the repo (a shared library or the gateway config).
- The rule is about a change ("breaking change") and you cannot see the previous version. Use
  `.adr-drift/work/diff.patch` when it exists.

## Critic pass

Your job is to disprove each violation. Assume the Judge was too eager.

For each violation, ask:

1. Is the quoted line in the file at that line number, and does it mean what the Judge says?
2. Is there a mechanism elsewhere that makes it compliant? Search for it before confirming.
3. Is this production code in scope of the rule?
4. Would an experienced reviewer on this team agree, and does the fix make sense?

- **All four hold:** set `"critic": "confirmed"`.
- **Any one fails:** change `status` to `compliant` (with the reason) or `unsure` (with what is missing), and
  explain in `critic_note`.

## Examples

ADR-006-R1 is a pattern rule, so the script checks it. If you notice one it missed, mention it to the user.
Don't add it to agent findings.

ADR-008-R2 (Idempotency-Key honored):

- **Violation:** `@RequestHeader(value = "Idempotency-Key", required = false) String key` and the service never
  reads `key`. Evidence is the header line. Reason: the key is optional and ignored.
- **Compliant:** the key is required, the service looks up `idempotencyStore.find(key)` and returns the stored
  response.

ADR-009-R2 (endpoint security):

- **Violation:** `.requestMatchers("/api/**").permitAll()`
- **Compliant:** `.requestMatchers("/actuator/health", "/v3/api-docs/**").permitAll()` with
  `.anyRequest().authenticated()` and `oauth2ResourceServer(jwt)`.

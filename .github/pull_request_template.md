<!-- One outcome per pull request. Report only what you ran: write NOT RUN for the rest, never a guess.
     A security fix goes through SECURITY.md first. -->

## Change

<!-- What a user gets, why it is needed, and the issue it closes. -->

## Verification

<!-- `headron verify --receipt out.json`, on the head commit. A reviewer checks the attached file with
     `headron receipt verify out.json --expect-id <id> --expect-verdict PASS`. -->

- Verdict: <!-- PASS, FAIL or NOT RUN, and each gate that is not PASS -->
- Receipt id:
- Checked by hand: <!-- command + exit code, or NOT RUN -->
- CI result: <!-- head SHA and required checks, or NOT RUN -->

## Breakage review

<!-- Tick what you checked. Explain any left open. -->

- [ ] API, schema and ABI compatibility
- [ ] Timeouts, retries and cancellation are bounded
- [ ] State ownership and mutation are explicit
- [ ] Dependencies and lockfiles reviewed; no unintended generated files
- [ ] A new rule ships a seeded defect that proves it fires
- [ ] A high-impact change has a rollback

## AI assistance

<!-- The model or agent that wrote or checked this, and what a person reviewed. "None" is an answer. -->

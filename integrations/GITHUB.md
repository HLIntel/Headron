# GitHub as a control plane

## Surface selection — the narrowest one that can finish the task

| surface    | best use                                                         |
| ---------- | ---------------------------------------------------------------- |
| `git`      | local history, branches, worktrees, diff                         |
| `gh`       | interactive and scripted repository work                         |
| REST API   | deterministic single-resource operations                         |
| GraphQL    | related nodes in one request, with bounded pagination and depth  |
| GitHub App | least-privilege, installation-scoped service integration         |
| Actions    | CI and policy execution                                          |
| Webhooks   | event ingress — **and see below: this repository declares zero** |
| GitHub MCP | model-accessible capabilities, narrowed per task                 |
| rulesets   | enforced repository policy                                       |

`inspect -> narrow capability -> execute -> verify -> record`

## GitHub App — Headron as an actor on every pull request

### About
> Headron is an AI agent infrastructure and software verification platform built to help developers and enterprises execute complex workflows with greater speed, efficiency, and confidence. Connect AI agents, GitHub repositories, and development tools through an adaptive system that optimizes context and token usage, coordinates tasks, enforces execution controls, and verifies changes with traceable evidence. From automated code review to enterprise-scale AI orchestration, Headron is building the foundation for more capable, reliable, and autonomous AI systems.

### Redirect, Callback & Webhook URLs
- **Setup URL (Install redirect):** `https://headron.tech/github/setup`, with Redirect on update on
- **Callback URL:** blank; the App does not use user authorization
- **Webhook URL:** `https://headron.tech/github/webhook`, active, SSL verification on
- **Install link:** `https://headron.tech/github/install`

The setup return binds an installation to a Headron account only after the hosted site checks it
with GitHub: the visitor must be signed in with GitHub and be the installation's owner. The
`installation_id` in the return URL is never trusted. Organization installs bind only for an active
organization admin, which needs the App's Members: read permission.

For a webhook-free integration, a repository can call the reusable workflow described in
[CONSUMING.md](../docs/CONSUMING.md#as-a-reusable-workflow-in-your-ci). It runs in the calling
repository's Actions environment, requests read-only contents access, and reports routes and required
gates. It does not run those gates, and its success is not a verification verdict. The caller controls
its workflow and should review its runner, logs, dependencies, and permissions; this path does not
require installation of the App or the App host.

The companion `atlas.yaml/companions/github_app` is ONE module, `scripts/githubapp.py`, around one
verdict function. `python scripts/githubapp.py --base <sha> [--head HEAD] [--json]` is that function run
locally; the service runs the same `build_report` over a checkout of each head, so a check run on GitHub
and a local run over the same SHAs cannot disagree. Its webhook, auth and conclusion mapping were
harvested from the App's first, out-of-repository webhook and keep its wire behaviour.

| entry point                 | job                                                                                                                                      |
| --------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| `githubapp.py serve <port>` | `POST /github/webhook` (signature first, enqueue, answer within GitHub's 10 s), `GET /health`, and a worker thread that drains the queue |
| `githubapp.py drain`        | run every queued job once and exit — for a host that prefers a timer to the thread                                                       |
| `githubapp.py --base <sha>` | the verdict alone, no GitHub                                                                                                             |

### Sequence

1. **Delivery.** A `pull_request` `opened`/`synchronize`/`reopened`, or `edited` when its base moved, a
   `check_suite` `requested`/`rerequested`, or a `check_run` `rerequested` on `Headron verify` arrives. An
   unsigned, wrongly signed, or secret-less delivery is `401` before the body is parsed
   (`X-Hub-Signature-256`, HMAC-SHA256, `hmac.compare_digest`).
2. **Queue.** The job `{repo, clone_url, head_sha, base_sha, pr, installation_id, owner}` goes to
   `pending/`, keyed by (repo, head SHA, base SHA): the pull request and its check suite for the same push,
   or a redelivery, verify once (`200`, not `202`), and a pull request moved to another base verifies again.
   A rerequest re-queues a finished head. A queue that stays locked answers `503`. `installation` and
   `installation_repositories` append to `installations.jsonl`.
3. **Claim.** Under one lock the worker stamps the newest ready job with its own token and moves it to
   `running/` by atomic rename. Older waiting jobs of the same pull request end NOT RUN, and one for this
   same commit hands over its check run, so a late neutral never covers the newer verdict; no other job is
   touched. A worker that dies leaves its job to lease recovery, three failures end it NOT RUN, and a worker
   past its lease posts nothing. An unreadable record moves to `bad/` and the queue goes on.
4. **Token.** App JWT (RS256 by `openssl`, `iat` -60 s, `exp` +540 s, `iss` = App id) →
   `POST /app/installations/{id}/access_tokens`, for the installation that sent the event.
5. **Check run starts.** `POST /repos/{repo}/check-runs` `{name: "Headron verify", head_sha, status: in_progress}`.
6. **Allowlist.** Verify runs the graded repository's own gates, so a head is code this host executes:
   only when the repository's owner AND the head's owner are in `HEADRON_APP_RUN_OWNERS`. A fork's PR or
   an unlisted installation gets a neutral NOT RUN that says why, never a silent skip. Neutral is not a block:
   GitHub's branch protection counts a neutral required check as passing, so such a head needs a reviewer.
7. **Verify.** Full-history fetch of head, base and the default branch (a shallow one fails the contract
   gate; the token reaches git as an http header through env — never argv, never `.git/config`), detach at
   head, install the head's hash lock into an environment of this job's own, then
   `build_report(base, head, tree)`: `scripts/verify.py --json --fresh --base <sha>`. An atlas head is judged
   by the DEFAULT BRANCH's `verify.py` and gate list, so a pull request cannot pass by editing either. A
   repository whose default branch carries no verifier is a consumer, judged by the installed one.
   `atlas.yaml` and `scripts/verify.py` together say which of the two it is, so a head that adds or deletes
   one and changes that answer is a FAIL; land it by hand. The gate scripts, the hash lock and a consumer's
   `.atlas.yaml` are still read from the head, so a diff to one needs a reviewer. A repository that never had
   `atlas.yaml` is NOT RUN.
8. **Check run completes.** A fresh token (a long suite outlives the first one's hour). Each FAIL /
   NOT RUN gate on a changed file becomes an annotation, sent in batches of 50 (GitHub's cap; later
   PATCHes append); the last PATCH carries `status: completed` and `conclusion`: `success` only when
   verify exited 0 AND measured a PASS; `failure` on any FAIL or a non-0/2 exit; otherwise `neutral`.
9. **Timeline.** A head not cleared to merge appends a `refusal` row to `timeline.jsonl`: what (repo,
   PR, SHAs, event), why (each blocked gate, path, verdict, failure text), and which guard covers it
   (the gate id plus any `agent_failure_modes` ledger id whose signature matches). A later
   `pull_request` `closed` with `merged: true` on a refused head appends an `override` row naming who
   merged it.

Proof, offline: `githubapp_test.py` (run by the seeded suite) drives a recorded `pull_request` fixture
through signature → queue → a real `git` fetch → `build_report` → a fake GitHub transport → timeline,
then the merged fixture to an override row; the signature check and the conclusion mapping are each
seeded wrong and must be caught. Only the gate run inside verify is canned there — verify's own suite proves it.

### Configuration (environment only; nothing secret is tracked)

`HEADRON_GITHUB_APP_ID`, `HEADRON_GITHUB_APP_PRIVATE_KEY_B64` (the PEM, base64), `HEADRON_GITHUB_APP_WEBHOOK_SECRET`
— `serve` refuses to start without all three — and `HEADRON_APP_RUN_OWNERS` (comma list; empty runs
nothing). Optional: `HEADRON_GITHUB_APP_STATE` (queue + timeline directory, default
`$XDG_STATE_HOME/headron-github-app`), `HEADRON_GITHUB_API` for Enterprise Server. The service binds
`127.0.0.1` on the port the host assigns; TLS and the public URL belong to the proxy in front of it.
App permissions: Checks read & write, Contents read, Pull requests read, Metadata read; events:
Pull request, Check suite, Check run, Installation.

The allowlist is not a sandbox. A permitted head and its dependencies execute on the service host;
they can access files, network and credentials available to that operating-system user. The App removes
its configured credentials from the verifier and dependency-install environment, but that does not
isolate the process or protect other host secrets. Use a disposable, isolated runner for untrusted code;
do not enable outside owners on the existing host. Checks and annotations are written to GitHub and can
contain diagnostic output; review that output and its retention before using private repositories.

### Live controls & receipt comments

- **Required check.** `Headron verify` is an optional evidence publisher, not a required merge check;
  [config/github-controls.json](../config/github-controls.json) declares the repository's controls.
  A refusal is advice unless a repository separately requires the check.
- **HEADRON REPORT comment.** Active. Posted and updated via `post_pr_comment` in `scripts/githubreceipt.py`,
  providing traceable receipt evidence on pull requests.
- **Cryptographic base receipt binding.** Active. Validates incoming PR head and base SHAs against signed receipts.
- **Next, out of scope here:** org/team policy packs, OAuth roles, and the dashboard over `timeline.jsonl`.

The App's webhook is configured on the App, not on a repository, so the "webhooks declared as zero"
control below still holds for every repository.

## What is policy here, and where it lives

**Executable policy belongs in rulesets, Actions permissions and scanning — but the declaration
belongs in Git.** This repository states every control it expects in
[config/github-controls.json](../config/github-controls.json) and compares it to the live API with
`python scripts/ghaudit.py`, which exits non-zero on a difference and refuses rather than reporting
when it cannot reach the API. Three facts that are easy to get wrong from prose alone:

- **Actions are pinned to a commit SHA, unconditionally.** Not "where appropriate": `@v4` on
  `codeql-action` and `@v5` on `dependency-review-action` were release BRANCHES, so "pinned to v4"
  meant "whatever that branch points at today". The release tag rides in a trailing comment so
  Dependabot still maintains the pin.
- **Webhooks are declared as zero, and checked in both directions.** A webhook is an outbound data
  path; one added through the UI and recorded nowhere is a finding here, not a feature.
- **Review requirements are a recorded NON-control.** `required_approving_review_count` is 0 and
  `require_code_owner_review` is false, because a solo maintainer cannot approve their own pull
  request — making it required would make the bypass load-bearing instead of optional.
  [docs/CERTIFICATION.md](../docs/CERTIFICATION.md) records that as structural, with what it costs
  on the Scorecard branch-protection check.

## Capability bands for an agent

`read -> branch -> commit -> PR -> merge -> release/admin`

A coding agent gets the lowest band that completes the task. **Do not bundle merge, release or
admin into an ordinary coding tool**, and treat every GitHub MCP action as privileged: narrow the
imported surface and review the side effects before enabling it.

## API hygiene

Bound pagination. Select fields explicitly where the API supports it. Cache stable, non-sensitive
metadata only — never a secret and never permission-sensitive state. Handle rate limits as a
declared policy rather than a retry loop, and keep destructive operations behind explicit approval.

Official: https://docs.github.com/ · https://cli.github.com/manual/

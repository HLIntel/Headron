# Product boundary and package architecture

**Repository contract: v3.70.0**

Headron is three products. One is open source; two are commercial.

| Product | What it is | Licence | Its job |
|---|---|---|---|
| **Headron** | The language, SDK, CLI, verification and developer tools in this repository | Open source, MIT | Adoption |
| **Headron Cloud** | The workspace, connected agents, orchestration and hosted services | Commercial | Revenue |
| **Headron Mind** | Context, reasoning and computation, through an API and MCP | Commercial | Intelligence |

## Which side a part is on

- **It states, checks or proves: Headron, open.** Writing a contract, running a check, verifying a receipt or a bundle,
  the published file formats, and the clients that call a hosted service. Nobody has to trust a proof they cannot check
  themselves.
- **It works out what to do next as a service: Headron Mind.** Hosted planning, context and reasoning.
- **It runs work for a team: Headron Cloud.** Accounts, shared history, connected apps and hosted agents.

Headron keeps its own local planning, such as `route_context`, `plan_file_steps` and the `headron mind` commands. They
read a repository's declared rules and answer from them, with no account or key. Headron Mind, the product, is the
hosted service.

No local check or proof depends on Cloud or Mind. The [public site](https://headron.tech/) lists what is available today
and its price; a plan described here is not evidence that it is.

## The five-step loop

Engineering workflows follow a deterministic loop:

1. **Task:** analyze change intent, class, and affected paths.
2. **Contract:** resolve obligations, required gates, and invariants.
3. **Execution:** run hermetic checks non-interactively.
4. **Proof:** record exact statuses (`PASS`, `FAIL`, `NOT RUN`, `REUSED`).
5. **Receipt:** seal immutable evidence bound to the source tree.

## Keyless onboarding architecture

To eliminate onboarding friction, users connect through scoped, revocable authorization rather than manual API key pasting:

- **Interactive agents and IDEs:** OAuth 2.1 with PKCE generates short-lived session tokens. Agent tools receive no raw secret parameters.
- **GitHub repositories:** GitHub App single-click installation mints scoped, short-lived installation tokens for pull request checks.
- **Headless CLI:** browser single sign-on or device authorization flow establishes authenticated sessions.
- **Automated CI/CD:** scoped API keys remain available for unattended services and external pipelines.
- **Public discovery:** anonymous read-only MCP queries explore documentation and catalog routes without authentication.

## Data and integration boundary

Public contracts and client integrations should remain usable independently of private services. Local project files, agent credentials, and receipts remain under the user's control. Account identity, subscriptions, and service entitlement belong to their respective hosted services.

A hosted service must describe the data it receives and its handling before customers rely on it. Checkout, key issuance, and entitlement enforcement require end-to-end verification before their behavior can be assumed.

Private product code and operations must not be required to run the public core or its verification. Shared formats and compatibility should be tested across their owning implementations.

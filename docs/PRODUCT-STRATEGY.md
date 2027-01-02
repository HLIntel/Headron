# What is open and what is hosted

**Repository contract: v3.71.0**

Headron answers one question about a code change: what was checked, and what was not? The part that
answers it is open source and complete by itself. The hosted products add a workspace and shared
services around it.

## Which side a part is on

| Part | Side | What it does |
| --- | --- | --- |
| [Headron Core](../README.md) | open, MIT | Plans the checks a change owes, runs them and writes the receipt: CLI, local MCP server, `.headron` language, Python interface, GitHub Action and receipt formats. |
| [Headronist](../integrations/headronist/README.md) | open, MIT | Measures an interface for design mistakes and gives agents design rules to build from. |
| [Obsidian integration](../integrations/obsidian/README.md) | open, MIT | Checks receipts, tasks and bundles inside Obsidian. |
| [Headron Studio](https://headron.tech/studio) | hosted | The workspace: connected agents, shared runs and accounts. |
| [Headron Mind](https://headron.tech/mind) | hosted | Context, reasoning and computation through an API and MCP. |

See [pricing](https://headron.tech/pricing) for what each hosted plan includes today.

## What never needs an account

- Planning the checks for a change, running them and reading every result.
- Writing a receipt, and checking one that somebody else wrote.
- Blocking a merge in your own CI.
- Building and selling your own product on Core, under the license.

None of these calls a model or sends your code to Headron. A tool you configure as a check, such as a dependency audit, may
use the network itself.

## When you connect a hosted product

Each hosted connection must say what data leaves your machine and what access it needs. Use sign-in that you can
revoke for people and agents, and a key with limited access for unattended jobs.

## From request to receipt

1. **Plan:** read the request and the files it touches, and name the checks it owes.
2. **Run:** run each check and keep its own result: `PASS`, `FAIL`, `NOT RUN` or `REUSED`.
3. **Prove:** write a receipt tied to that exact state of the files.
4. **Review:** a person or CI checks the receipt. An intact receipt does not say who ran the checks.

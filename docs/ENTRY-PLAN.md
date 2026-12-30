# Entry and merge plan

Goal: an agent enters through a short, generated front, finds the gates for its change, and
reports a verdict without weakening verification. `llms.txt` is the entry for a bare model;
`AGENTS.md` and `.agent/bootstrap.json` are generated from the contract. The context policy
measures the entry path, and the contract check enforces its budget.

For a change, use the route and gates named by the entry. The full done set is declared in
`atlas.yaml/verification_policy` and run by `python scripts/verify.py`. The merge command
`python scripts/branchstate.py --land` prepares a clean checkout, runs its gates, pushes,
opens a pull request and arms auto-merge. Required checks must still pass before a merge.
For a reviewable, unmerged handoff, `python scripts/branchstate.py --publish-draft` runs the fast
gates, pushes the verified commit and opens a draft pull request without enabling auto-merge.
The full done set remains required before that draft is ready to merge.

## Open design work

- A cheaper local path for documentation-only changes needs an instrument that proves the
  selected scope is sufficient. Full verification remains required for a merge.

The plugin manifests and read-only MCP server have their own contracts; changes to them need
their own routes and verification. This plan does not establish that a hosted verifier is
healthy or that every client can connect.

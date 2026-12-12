# Execution and verification boundary

Headron provides a verification boundary for systems that execute tasks. An executor can propose
changes and collect evidence; Headron evaluates the declared checks and records their results.
The executor must not treat its own claim of success as a verification result.

Receipts record checks and their verdicts. A consumer should verify the receipt and interpret its
scope before using it as evidence. Receipt integrity alone does not establish who ran the checks,
whether the checks cover every relevant risk, or whether an outcome remains valid after inputs change.

The public receipt format and verification requirements are defined in [SPEC.md](SPEC.md). Use the
repository's verification commands to establish which checks actually ran; an unrun check is not a
pass. Independent executors and receipt readers are responsible for checking their own compatibility
with that contract.

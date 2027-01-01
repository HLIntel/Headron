# What a change must keep

`prove` in a [`.headron` program](HEADRON-LANGUAGE.md) also takes change invariants: what must survive the edit,
judged from the commit the task starts at.

```
prove {
  change.tests_keep_strength
  change.callers_follow
}
```

Each is an obligation of its own. The run that closes the task judges it on the closed commit and writes the answer
into the `.ron`: the base, the files read and every finding. Verifying refuses a bundle that drops one or judges it
from another commit. Try one alone with `headron mind --micro change.callers_follow <base>`.

A named invariant is stricter than `headron mind --micro change.verify`, which only advises. A `Weakens:` commit trailer
does not satisfy it, because whoever makes the change writes the trailer. Changed code in a language the rule does not
read leaves it open, and only a person can close that task. The rules read Python, JavaScript and TypeScript;
`callers_follow` reads Python only, and `data_survives` reads SQL and Python migrations.

Five invariants cover what people outside the change rely on:

| name | refuses | does not prove |
|---|---|---|
| `change.api_stays_compatible` | a published name, path, field or value that is gone or newly demanded | that what stays behaves the same |
| `change.permissions_hold` | a wider permission, or fewer access checks | that the checks left are the right ones |
| `change.checks_keep_running` | a GitHub workflow that stops running on pull requests, or on some of their files; a step whose failure is now ignored; a test command, a scanner or its configuration removed | that the checks left are enough, or that a new command replaces the test it stands beside |
| `change.accessibility_holds` | an image with no text, blocked zoom, hidden focus, a click-only element | contrast, reading order, how it sounds |
| `change.design_tokens_resolve` | a CSS variable used and defined nowhere | that the page looks right |

`change.verify` leaves out `api_stays_compatible`, because no file says which names a stranger uses. Name it when they do.
Each named invariant is a check of its own, and the final answer needs all of them.

Two promises are refused when the program is checked, because reading a change cannot decide them: `change.speed_holds`
needs both versions measured on one machine, and `change.numbers_hold` needs both run on the same inputs.

A finding carries a `fix` only when exactly one edit repairs it, such as the new name of a renamed function. An edit that
would weaken a test or a check is never offered.

## Would the tests notice?

`headron mind --micro change.faults [base] [seconds]` plants one fault on each changed line of Python, one at a time, in a
copy of the tree, and runs the tests that load the file. It answers with each fault no test noticed and the share that
was. The default budget is 60 seconds, and it says how many faults it did not reach. A missed fault is a question, not a
defect: some changes make no difference a caller can see. It advises, so no program can name it under `prove`.

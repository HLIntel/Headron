# Design intent

A design-intent record keeps what a piece of work is for, and why each design choice was made, in one portable JSON file. Contract: [design-intent.v1](../contracts/design-intent.v1.schema.json).

```bash
python -m headronist.design_intent < intent.json
```

Exit 0 means the record is well formed. Exit 2 means it was refused, with the reason on stdout. Nothing is rendered or fetched, and no linked check is run.

```json
{
  "version": "1",
  "brief": {
    "purpose": "Explain the product to a first-time visitor",
    "audience": "Developers evaluating a tool",
    "constraints": {"theme": "dark"},
    "references": [{"sourceId": "ref-1", "type": "screenshot"}]
  },
  "decisions": [
    {"dimension": "layout", "claim": "Single column", "classification": "observed",
     "sourceId": "ref-1", "checks": ["no-horizontal-overflow"]}
  ]
}
```

## Brief

`purpose` and `audience` are required. `constraints` takes the same keys as [intake](INTAKE.md). `references` takes the input types and limit from [reference-profile.v1](../contracts/reference-profile.v1.json); each needs a unique `sourceId` and may keep its `location`.

## Decisions

`dimension` is `layout`, `hierarchy`, `typography`, `color` or `assets`. `confidence` (`high`, `medium`, `low`) is optional.

| `classification` | Meaning | `sourceId` |
|---|---|---|
| `observed` | Seen directly in a reference | Required |
| `inferred` | Concluded, not seen | Optional |
| `user-specified` | The user asked for it | Not allowed |

`checks` links a decision to ids that intake and the static surface gate already use; the schema lists them. A link records which check applies. It is not a result.

The schema cannot confirm that a `sourceId` names a listed reference, or that reference ids are unique. The Python validator does both.

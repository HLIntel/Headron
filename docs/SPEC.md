# Headron receipt specification 0.2

How to read a Headron receipt and decide whether it is intact, using only this document.
Contract v3.66.1. A receipt carrying `schema` 1 or 2 is covered, of kind `headron.receipt` or
`headron.computation_receipt`.

MUST, MUST NOT, SHOULD and MAY carry their usual requirement meanings.

Companion files: the [JSON Schema](../tools/receipt.schema.json), the
[conformance vectors](../scripts/receiptvectors.py) and the
[reference verifier](../scripts/receipt.py). Where they disagree with this document, that is a defect
to report; none of them silently wins.

A receipt of kind `headron.receipt` records one verify run; a receipt of kind
`headron.computation_receipt` records one program's status. Both are covered below.

## States and verdict

A check ends in one state. `NOT RUN`, `SKIP` and `FAIL` are never a pass.

| State | Meaning |
|---|---|
| `PASS` | the check ran and held |
| `FAIL` | the check ran and did not hold |
| `NOT RUN` | the check was required and did not run |
| `SKIP` | the check was set aside, and is counted apart |

The receipt's `verdict` is derived from its check states, in this order:

1. `FAIL` if any check is `FAIL`.
2. Otherwise `NOT RUN` if any check is `NOT RUN` or `SKIP`, or there are no checks.
3. Otherwise `PASS`.

## Fields

A receipt is one JSON object. Every object below is closed: a field not listed MUST be refused.
A digest is a SHA-256 written as lowercase hexadecimal. A commit is a lowercase hexadecimal object
name of 40 or 64 characters.

### receipt

| Field | Presence | Value |
|---|---|---|
| `schema` | required | the integer 1 or 2 |
| `kind` | required | the string `headron.receipt` |
| `receipt_id` | required | digest of the receipt, see [Digests](#digests) |
| `base_commit` | required | commit the policy was read from, or null |
| `policy` | required | a [policy](#policy) object |
| `input_digest` | required | digest of the tree the checks ran over |
| `checks` | required | array of [check](#check) objects, possibly empty |
| `counts` | required | a [counts](#counts) object |
| `verdict` | required | `PASS`, `FAIL` or `NOT RUN` |
| `repo` | optional | string or null |
| `branch` | optional | string or null |
| `head_commit` | optional | commit or null |
| `diff_summary` | optional | string |
| `failure_ids` | optional | array of strings |
| `files_touched` | optional | array of [file](#file) objects |

### policy

| Field | Presence | Value |
|---|---|---|
| `source` | required | the string `base`: a policy is never read from the change under test |
| `digest` | required | digest of that policy, or null when no base was read |

### check

| Field | Presence | Value |
|---|---|---|
| `id` | required | non-empty string |
| `state` | required | one of the [states](#states-and-verdict) |
| `name` | optional | string |
| `why` | optional | string; a producer SHOULD give it for any state other than `PASS` |
| `duration_ms` | optional | non-negative integer |
| `evidence_digest` | schema 2 | digest of this check; MUST be present in schema 2 and absent in schema 1 |

### counts

| Field | Presence | Value |
|---|---|---|
| `PASS` | required | number of checks in this state |
| `FAIL` | required | number of checks in this state |
| `NOT RUN` | required | number of checks in this state |
| `SKIP` | required | number of checks in this state |

### file

| Field | Presence | Value |
|---|---|---|
| `path` | required | non-empty string |
| `change_class` | optional | string |
| `lines_added` | optional | non-negative integer |
| `lines_removed` | optional | non-negative integer |

## Numbers

A producer MUST write every number as an integer, with no fraction and no exponent, no larger than
2^53 − 1. A verifier's answer for any other spelling, such as `2.0`, is not defined: parsers disagree
about whether it differs from `2`, and therefore about the digest. The reference verifier accepts some
such receipts that another verifier may refuse.

## Digests

Every digest this document defines is SHA-256 over the **canonical bytes** of a JSON value:

- Object members are ordered by name, comparing code points. Names are compared before escaping.
- There is no whitespace. Members and array items are separated by `,`, a name and its value by `:`.
- In strings, `"` and `\` are written `\"` and `\\`. U+0008, U+0009, U+000A, U+000C and U+000D are
  written `\b`, `\t`, `\n`, `\f` and `\r`.
- Every other character outside U+0020 to U+007E, including U+007F, is written `\uxxxx` with lowercase
  hexadecimal. A character above U+FFFF is written as its UTF-16 surrogate pair, each half escaped.
- `/` is not escaped.
- Integers are written in decimal. `true`, `false` and `null` are written as such.

The result is pure ASCII.

`receipt_id` is the digest of the receipt object with the `receipt_id` member removed.

`evidence_digest` (schema 2) is the digest of this object:

```json
{"check": {}, "input_digest": "", "policy_digest": null, "position": 0}
```

- `check`: the check without its `duration_ms` and `evidence_digest` members.
- `input_digest`: the receipt's `input_digest`.
- `policy_digest`: the receipt's `policy.digest`, including null.
- `position`: the check's index in `checks`, counting from 0.

So a check that is edited, reordered or copied from another receipt no longer matches, and a change of
timing alone does not move the digest.

How `input_digest` and `policy.digest` are computed from a repository is not part of this version. A
verifier treats both as opaque values.

## Verifying

A receipt is **intact** when no rule below refuses it. A verifier MUST refuse on any one of them, and
MAY stop at the first. The name in the first column is how the
[conformance vectors](#conformance) label a refusal.

| Rule | Refuse when |
|---|---|
| `parse` | the input is longer than 4194304 bytes, is not UTF-8 JSON, starts with a byte order mark, repeats a member name in any object, contains `NaN` or `Infinity` or a number too large for a 64-bit float, or is not an object |
| `shape` | a field is missing, unlisted, or holds a value its table does not allow |
| `id` | `receipt_id` is not the digest of the rest |
| `counts` | `counts` disagrees with the check states |
| `verdict` | `verdict` is not the one [derived](#states-and-verdict) from the check states |
| `evidence` | schema 2, and any `evidence_digest` does not match |
| `unpinned` | `verdict` is `PASS` and `policy.digest` or `base_commit` is null |

## Check-pattern retrieval

Run `headron receipt features <file>` to emit a compact JSON record for an intact receipt.
The `headron.check_histogram.v1` encoding starts with an array of 64 zeroes. For each check,
hash the canonical JSON array `[id, state]` with SHA-256 and increment the bin at the first
digest byte modulo 64. This preserves multiplicity and ignores check order, timing and prose.
Readers can rank similar runs by comparing their vectors. Bins can collide. Use the receipt
ID to retrieve the full evidence and its explicit verdict when deciding an outcome.
A legacy computation receipt carries an all-zero vector and a null verdict because its checks
have no defined shape. A refused input exits with a failure and emits no vector.

## Computation receipts

A computation receipt records the status of one program run. It is a JSON object of `kind`
`headron.computation_receipt` and carries `schema` 1 or 2. The canonical bytes of [Digests](#digests)
and the `receipt_id` rule are the same as for an execution receipt. A verifier treats `input_digest`,
`output_digest` and every `evidence_refs` entry as opaque values.

### computation_receipt

| Field | Presence | Value |
|---|---|---|
| `schema` | required | the integer 1 or 2 |
| `kind` | required | the string `headron.computation_receipt` |
| `receipt_id` | required | digest of the receipt, see [Digests](#digests) |
| `program` | required | non-empty string naming the program |
| `version` | required | non-empty string naming the program's version |
| `status` | required | one of `ok`, `unknown`, `refused`, `error` |
| `provenance` | schema 2 | `fresh` when the program ran, `reused` when the answer came from a cache; MUST be present in schema 2 and absent in schema 1 |
| `input_digest` | required | digest of the inputs |
| `output_digest` | required | digest of the outputs, or null when there are none; MUST be non-null when `status` is `ok` |
| `verification` | required | a [computation verification](#computation-verification) object in schema 2, re-derived from its checks; an object in schema 1, not inspected |
| `evidence_refs` | required | array of strings; MAY be empty |

### computation verification

| Field | Presence | Value |
|---|---|---|
| `verdict` | required | `PASS`, `FAIL` or `NOT RUN`, derived from `checks` as [above](#states-and-verdict) |
| `checks` | required | non-empty array of [check](#check) objects; a computation check carries no `evidence_digest`, at either schema |

A schema 1 computation receipt predates `provenance` and is verified on shape and `receipt_id` alone:
`verification` MUST be an object, and its members are not inspected. A schema 2 receipt's verdict and
status are re-derived from its checks, so a `receipt_id` recomputed over a contradiction no longer
verifies.

### Verifying a computation receipt

The [parse](#verifying) and `receipt_id` rules are the execution receipt's. The rest:

| Rule | Refuse when |
|---|---|
| `shape` | a field is missing, unlisted, or holds a value its table does not allow; a schema 2 receipt lacks `provenance`, or a schema 1 receipt carries it |
| `verdict` | schema 2, and `verification.verdict` is not the one derived from its `checks` |
| `status` | schema 2, and `status` is `ok` while the derived verdict is not `PASS`, or the derived verdict is `PASS` while `status` is not `ok` |

## Exports

[receiptexport.py](../scripts/receiptexport.py) turns an intact execution receipt into an in-toto
Statement v1 or a SARIF 2.1.0 log, and refuses one that is not intact. The Statement's `predicateType` is
this page, its `predicate` is the receipt, and its subject is `head_commit`, else `base_commit`, as a
`gitCommit` digest. SARIF has one result per check that is not `PASS`: `FAIL` is `error`, `NOT RUN` is
`warning`, `SKIP` is `note`. A check id of the form `gate:path` locates its result at that relative path.
Neither export is signed.

## Conformance

[The vector generator](../scripts/receiptvectors.py) writes a JSON list of cases:

```bash
python scripts/receiptvectors.py > receipt.vectors.json
```

Each has a `name`, the
receipt as a string in `text` (a string, so that input no JSON writer would emit can be carried), and
`expect`: `intact`, or the rule that refuses it. Encode `text` as UTF-8 and verify those bytes.

A conforming verifier accepts every `intact` case and refuses every other. Reporting the same rule
name is not required. The oversize input is left out of the file; test it by padding any receipt.

## What an intact receipt does not prove

- **Who wrote it.** `receipt_id` is not a signature: whoever edits a receipt can recompute it. A detached
  SSH signature over the receipt's exact bytes, under the namespace `headron-receipt`, ties them to a key
  the reader trusts. It does not change the receipt.
- **That the checks ran.** A signer can sign a false receipt.
- **That the digests are true.** Matching `input_digest` to a tree, or `policy.digest` to `base_commit`,
  needs the repository.
- **That nothing was left out.** Whether every check the policy requires is listed needs the policy.
- **That the code is correct.** `PASS` says the listed checks held, and nothing beyond what they test.

## What an intact computation receipt does not prove

- **That the program ran.** `provenance` `reused` says the answer came from a cache; `fresh` is the
  producer's claim.
- **That the inputs are the ones the program read.** `input_digest` is the digest of the declared
  inputs, not of what the program touched.
- **That the status is true.** A schema 2 status is derived from the receipt's own checks, and those
  checks are the producer's record.

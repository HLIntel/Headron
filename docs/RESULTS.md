# Recorded results

Each table is one record, read on its own contract version and task set. Rows are listed
alphabetically, never ranked; a rate is never summed across records. Tests that Headron's own rules do
not score, the one it lost included, are on the [landing page](../README.md#recorded-results).

## Headron's own tests

<!-- BEGIN generated: own-tests (python scripts/atlas.py index --write) -->
Each row is on its own contract. Bench and screen rows measure delivery, not skill:
this repo declares the answers, and only tasks both arms answered count.

<!-- prettier-ignore -->
| Experiment | Result |
| :--- | :--- |
| Enforcement | **31/31** introduced breaks refused across 20 tested toolchains · **1111** declared planted cases |
| Routing experiment | 89% fewer prompt tokens than whole-tree; 50% fewer than unassisted |
| Task bench, 3 Claude models (contract 2.29.0) | Headron 137/138; blind 78/138 |
| OpenAI screen, 9 model runs (contract 3.66.1, 21 tasks) | Headron 173/174; blind 83/174 |
| Free-model screen, 18 model runs (contract 3.63.0, 22 tasks) | Headron 115/138; blind 58/138 |

Entry context: ~1,560 tokens. [Records](../benchmarks/).
<!-- END generated: own-tests -->

## Per model

<!-- BEGIN generated: model-details (python scripts/atlas.py index --write) -->
Routing questions (unassisted vs scoped prompt):

| Model | Contract | Unassisted | Scoped | Tokens/question |
| :--- | :--- | :--- | :--- | :--- |
| `claude-cli:haiku` | 3.49.0 | 30/76 | 76/76 | 151 → 62 |
| `claude-cli:opus` | 3.49.0 | 31/76 | 76/76 | 204 → 92 |
| `claude-cli:sonnet` | 3.49.0 | 30/76 | 76/76 | 202 → 92 |
| `cloudflare:@cf/meta/llama-3.3-70b-instruct-fp8-fast` | 2.28.0 | 23/39 | 38/39 | 170 → 94 |
| `cloudflare:@cf/mistralai/mistral-small-3.1-24b-instruct` | 2.28.0 | 24/39 | 38/39 | 143 → 65 |
| `cloudflare:@cf/qwen/qwen2.5-coder-32b-instruct` | 2.28.0 | 29/39 | 38/39 | 164 → 88 |
| `groq:openai/gpt-oss-120b` | 2.28.0 | 30/39 | 38/39 | 205 → 129 |
| `ollama:gemma4:31b-cloud` | 2.28.0 | 29/39 | 39/39 | 150 → 72 |

Task bench (blind vs with Headron, by kind):

| Model | Contract | Kind | Blind | With Headron |
| :--- | :--- | :--- | :--- | :--- |
| `claude-cli:haiku` | 2.29.0 | diagnose | 18/28 | 27/28 |
| `claude-cli:haiku` | 2.29.0 | hygiene | 4/10 | 10/10 |
| `claude-cli:haiku` | 2.29.0 | plan | 0/8 | 8/8 |
| `claude-cli:opus` | 2.29.0 | diagnose | 26/28 | 28/28 |
| `claude-cli:opus` | 2.29.0 | hygiene | 6/10 | 10/10 |
| `claude-cli:opus` | 2.29.0 | plan | 1/8 | 8/8 |
| `claude-cli:sonnet` | 2.29.0 | diagnose | 16/28 | 28/28 |
| `claude-cli:sonnet` | 2.29.0 | hygiene | 6/10 | 10/10 |
| `claude-cli:sonnet` | 2.29.0 | plan | 1/8 | 8/8 |

OpenAI screen (paired tasks only; tokens are the model's whole run):

| Model | Paired | Blind | With Headron | Tokens blind / Headron |
| :--- | :--- | :--- | :--- | :--- |
| `openai:gpt-5.4-mini` | 20 | 11 | 20 | 8,420 / 29,417 |
| `openai:gpt-5.4-nano` | 16 | 9 | 16 | 6,043 / 29,417 |
| `openai:gpt-5.6-luna` | 17 | 11 | 17 | 7,501 / 29,417 |
| `openai:gpt-5.6-sol` | 20 | 8 | 20 | 8,418 / 29,417 |
| `openai:gpt-5.6-terra` | 21 | 10 | 21 | 8,724 / 29,417 |
| `openai:gpt-6-luna` | 17 | 7 | 17 | 7,501 / 29,417 |
| `openai:gpt-6.1-terra` | 21 | 8 | 20 | 8,724 / 29,417 |
| `openai:gpt-6.2-sol` | 21 | 10 | 21 | 8,724 / 29,417 |
| `openai:gpt-6.3-astra` | 21 | 9 | 21 | 8,724 / 29,417 |

Free-model screen (paired tasks only; tokens are the model's whole run):

| Model | Paired | Blind | With Headron | Tokens blind / Headron |
| :--- | :--- | :--- | :--- | :--- |
| `gemini:models/gemini-3-flash-preview` | 11 | 3 | 3 | 12,352 / 36,916 |
| `gemini:models/gemini-3.1-flash-lite` | 22 | 8 | 22 | 13,378 / 38,231 |
| `gemini:models/gemini-3.1-flash-lite-preview` | 22 | 8 | 22 | 13,378 / 38,231 |
| `gemini:models/gemini-3.5-flash-lite` | 18 | 8 | 16 | 13,378 / 38,231 |
| `gemini:models/gemini-flash-lite-latest` | 18 | 9 | 17 | 13,378 / 38,231 |
| `gemini:models/gemini-robotics-er-2-preview` | 12 | 1 | 6 | 12,798 / 37,183 |
| `groq:allam-2-7b` | 8 | 1 | 2 | 15,149 / 3,320 |
| `groq:openai/gpt-oss-120b` | 13 | 9 | 13 | 5,822 / 36,171 |
| `groq:openai/gpt-oss-20b` | 1 | 0 | 1 | 133 / 29,245 |
| `groq:openai/gpt-oss-safeguard-20b` | 0 | 0 | 0 | 1,476 / no arm |
| `groq:qwen/qwen3.8-27b` | 2 | 2 | 2 | 4,266 / 12,884 |
| `kilo:baidu/ernie-5.5-flash-preview:free` | 3 | 3 | 3 | 4,486 / 34,149 |
| `kilo:cohere/north-mini-code:free` | 0 | 0 | 0 | 114 / 6,963 |
| `kilo:dots-studio/dots-3-note-preview:free` | 0 | 0 | 0 | no arm / 12,895 |
| `kilo:nvidia/nemotron-3-ultra-550b-a55b:free` | 1 | 0 | 1 | 1,761 / 6,840 |
| `kilo:nvidia/nemotron-3.5-super-vl:free` | 0 | 0 | 0 | no arm / 21,796 |
| `kilo:particle-ai/particle-1:free` | 6 | 5 | 6 | 7,581 / 38,439 |
| `openrouter:inclusionai/ling-3.2-flash:free` | 1 | 1 | 1 | 1,499 / 28,438 |

2,300 graded answers across these records (a count, not a score).
<!-- END generated: model-details -->

## Field history

<!-- BEGIN generated: field-history (python scripts/atlas.py index --write) -->
<!-- prettier-ignore -->
| Field evidence | Owner-operated history |
| :--- | :--- |
| Recorded checks | **41,749** · 26,569 PASS, 1,528 REUSED, 2,096 FAIL, 11,556 NOT RUN |
| Verification runs | **2,151** · 532 clean, 1,067 failed, 552 incomplete |
| Coverage | 552 stopped with an unrun check. 274 of those runs ran no check. 0 reported clean despite a failed or unrun check |
| Operations | **1,022** recorded landings · **1,285** refusals |

These records include past failures and incomplete runs. They measure neither current reliability nor customer usage.

[Verification ledger totals](../benchmarks/field-latest.json).
<!-- END generated: field-history -->

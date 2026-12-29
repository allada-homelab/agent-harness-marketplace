# Decision model reference (the local decision model via `decide`)

The model reads a **record** (`state`) once and answers **typed questions** about it, branching every
question from that one read, and returns a probability for every option. It is a classifier, not a chat model: it cannot
explain, count beyond its options, or say "I don't know" unless you give it that option.

**Measured on:** NVIDIA Nemotron 3.5 Decision 8B (NVFP4), behind `decision-default` on 2026-12-29. The
responses here are its real answers to made-up records, rounded to three decimals. The model behind the
route has changed before; the live test in the module's `test/` fails when the behaviour below no longer holds.

## The three question types

| Type | Asks | `criteria` | Answer fields |
|---|---|---|---|
| `choice` | Pick one of named options | Object `{option: description}`; 2–255 options; a `null` description uses the option name | `choice`, `probabilities` per option, `confidence` |
| `noul` | Probability that a statement is true | Optional object `{"true": desc, "false": desc}`; other keys are refused | `noul` = P(true), `probabilities`, `confidence`; with `threshold`, also `decision` (bool) |
| `score` | A level on an ordered scale | Ordered array of 2 or more level descriptions, lowest first | `score` (expected level, 0..n−1), `legend`, `probabilities`, `confidence` |

`type` is required by the tool.
`confidence` is the highest of the `probabilities`: 1 = certain, and 0.5 is a coin flip between two options.

### choice — pick one

```json
{"type": "choice", "instructions": ["Route the ticket.", "Payments owns checkout; Web owns page rendering."],
 "criteria": {"payments": "Payments team", "web": "Web team", "infra": "Infrastructure"}}
```
→ `{"type": "choice", "choice": "payments", "probabilities": {"payments": 0.999, "web": 0.001, "infra": 0.001}, "confidence": 0.999}`

Write option descriptions that are mutually exclusive and cover the space; add an explicit
`"none": "None of the above"` option when "none" is possible, or the model must pick something.

**Two options are judged like a yes/no.** The answer is marked `low_confidence` when its highest probability
is under 0.801; with three or more options, when `confidence` is under 0.5. For "The coin was tossed; nobody
looked at it." the question "Which side is up?" came back `heads` at 0.706, marked. Add a `not_stated` option
when the record may not say.

### noul — yes/no as a probability

```json
{"type": "noul", "instructions": "Customers cannot complete purchases.",
 "criteria": {"true": "purchases blocked", "false": "purchases work"}, "threshold": 0.9}
```
→ `{"type": "noul", "noul": 0.999, "probabilities": {"yes": 0.999, "no": 0.001}, "confidence": 0.999, "threshold": 0.9, "decision": true}`

Phrase `instructions` as a **statement** to be judged true or false. Use the value and the `floored`
flag. `threshold`/`decision` is computed by the tool, not the model.

**When the record may not contain the answer, don't ask a `noul`.** A statement the record says nothing
about comes back as a confident "no", and nothing marks it:

```json
{"type": "noul", "instructions": "The reporter is left-handed.", "threshold": 0.5}
```
→ `{"type": "noul", "noul": 0.022, "probabilities": {"yes": 0.022, "no": 0.978}, "confidence": 0.978, "threshold": 0.5, "decision": false}`

So an unmarked "no" can mean "no" or "the record does not say". A `choice` with a `not_stated` option tells
them apart. The same record and statement:

```json
{"type": "choice", "instructions": "The reporter is left-handed.",
 "criteria": {"yes": "The record says so", "no": "The record says it is not so", "not_stated": "The record does not say"}}
```
→ `{"type": "choice", "choice": "not_stated", "probabilities": {"yes": 0.001, "no": 0.001, "not_stated": 0.998}, "confidence": 0.998}`

| 11 made-up records, one statement each | `noul` | `choice` with `not_stated` |
|---|---|---|
| The record does not say (7) | P(true) 0.006 to 0.090: "no" in all 7, none marked | `not_stated` in all 7 |
| The record says yes (2) or no (2) | right in all 4 | right in all 4 |

**Near coin flips.** Any `noul` with P between 0.199 and 0.801 is marked `"floored": true`. That is **not**
"no": it is no decision.

### score — ordinal level

```json
{"type": "score", "instructions": "How urgent is this ticket?", "criteria": ["Low", "Medium", "High"]}
```
→ `{"type": "score", "score": 1.998, "legend": {"0": "Low", "1": "Medium", "2": "High"}, "probabilities": {"0": 0.001, "1": 0.001, "2": 0.999}, "confidence": 0.999}`

`score` is an expected value (1.5 would sit between Medium and High); report the most probable level
from `probabilities` unless a continuous value is what the user wants.

## The record (`state`)

- A string is sent verbatim; any JSON value is sent as compact JSON. Prefer labelled JSON fields
  over prose when the record has structure.
- `instructions` may be a string, an object or an array (lines); empty → "Answer the question below."
- **32K limit.** A prompt (the record plus one question, and about 130 tokens of template) over 32,768
  tokens is rejected, not cut: the item comes back `status: invalid` with `prompt tokens exceed
  max_model_len`. Extract the relevant part first (`pi-run` can do this), or split the record.

## Images

The model that runs now takes none: an item with an image comes back `status: invalid` with `this model
does not take image inputs`. Describe the image in the record yourself, or decide on it yourself.

## Batching

- One `decide` call, all records, ≤ 128 questions in total; split larger jobs into several calls.
- Put all questions about one record in **one item**: the record is read once for all of them.
  Cost grows with questions: about 30 ms for 1, 150 ms for 16 and 530 ms for 64 on a short record.
- A record near the limit takes about 7 s for each read. Questions that no longer fit beside it in one read
  get a read of their own: five long ones took 33 s. The tool's time limit grows with the records and questions.
- Items run 8 at a time; one bad item never fails the others.

## Result flags → what to do

| Flag | Meaning | Do |
|---|---|---|
| `floored: true` (noul) | Near coin flip (P between 0.199 and 0.801) | No decision — decide yourself or report undecided |
| `low_confidence: true` (choice/score) | Two options: the highest probability is under 0.801. Three or more, or a score: `confidence` under 0.5 | No decision |
| `possibly_truncated: true` (item) | The record may have been cut. The server that runs now never cuts one; this shows only on a long item while the tool cannot read its `/health` | Resend that item once the server is up |
| no flag on a `noul` "no" | "No", or the record does not say | Ask a `choice` with `not_stated` when the record may not say |
| `status: invalid` | Question malformed or record too long (exact reason in `error`) | Fix the question and resend that item |
| `status: error` | Model or network failure | Report it; do not silently substitute |

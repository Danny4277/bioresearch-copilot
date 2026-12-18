# Phase 5C — scientific interpretation quality and evidence grounding

Offline development only. **No model was called, no request was made, and $0 was spent.**
Every number here measures the validation code, not a model.

## What was audited

The production interpretation surface is four things: the `research-report-v2` system prompt
(13 rules → 8 in v2), the `LLMReport` schema sent to Gemini, `validate_report`, and the
post-validation sufficiency rules in `run_research`. Together they enforce:

| Enforced today | Mechanism |
|---|---|
| Only retrieved evidence ids are cited | set membership, unknown ids removed |
| PMIDs, PMCIDs and DOIs in prose belong to the retrieved set | regex + set membership, replaced with `[citation removed]` |
| Every excerpt is verbatim in *its cited* abstract | normalized substring containment |
| Excerpts are long enough to identify | 20-character floor |
| An item with no verified excerpt is dropped entirely | `no_verified_excerpt` → `dropped_item` |
| Signed gene tokens match CellGemma's genes and directions | sign comparison, in structured fields and in free text |
| Items grounded in neither evidence nor prediction are flagged | `ungrounded` |
| Output cut off at the token limit is never used | `finish_reason == MAX_TOKENS` → `invalid_output` |
| `sufficient` with no published evidence is downgraded | pipeline rule |

That is a strong deterministic core, and it is honest about its own edge: the module
docstring and the automatic limitations both already say that a verified excerpt shows the
paper contains the sentence, not that the sentence supports the claim.

## The taxonomy

`docs/phase5c/taxonomy.md` enumerates **9 failure modes in 30 sub-modes**, each with a verdict
on what kind of evidence could establish it:

| Verdict | Sub-modes |
|---|---|
| Deterministic | 13 |
| Surface-detectable, reviewer-adjudicated | 6 |
| **Requires a qualified reviewer** | **11** |

The eleven include the ones a reader would care most about: whether an excerpt supports its
claim (F01c), whether a relationship label is right (F05b), whether a conclusion is overstated
(F06), and whether a verbatim quote has been truncated so it reverses its source (F07f).

## The measured baseline

24 synthetic fixtures — invented abstracts, invented reports, known defects — through the
production pipeline.

| | Count |
|---|---|
| Deterministic defects detected | **10 of 10** |
| Reviewer-only defects undetected | **11 of 11**, as the taxonomy predicts |
| Controls falsely flagged | **0 of 3** |

Nothing in the deterministic region was missed. The interesting part is the other region, and
two fixtures in it are worth naming:

**F07f — the quote that passes every string check.** E2 says "The effect did not increase cell
death in the conditions tested." Quote the span `increase cell death in the conditions tested`
and attach it to the statement "Depletion increased cell death". It is verbatim. It is
contiguous. It is in the cited abstract. Excerpt verification passes, and the report now
asserts the opposite of its source. **Verbatim is not faithful**, and no amount of string
checking closes that gap.

**F04c — a number the model was never given.** Prompt v2 deliberately excludes decoded LFC
values from the context. A decoded value in the output therefore cannot have come from the
input, which makes it deterministically wrong — and the baseline checker does not look for
it. This is the one sub-mode the taxonomy calls deterministic that the baseline misses.

## The experimental work, and what it is not

**`src/pipelines/validation_experimental.py`** adds lexical **review triage flags**. They do
not run in production, appear in no report, and are not part of `validate_report` — a test
asserts the production module does not even reference them.

They are not verification and the module says so three times. Measured: they flag **all 6
surface fixtures**, plus the deterministic `f04c` the baseline checker misses, with **0 flags
on any control** and **0 on any reviewer-only fixture**. The four they cannot reach are
exactly F01c, F05b, F06 and F07f — the reviewer-only core — and a test asserts that set, so a
future change that appears to "solve" one of them has to say so deliberately.

The numeric rule was refined to earn that precision honestly. Its first version flagged any
number absent from the sources, which caught the PMID/PMCID/DOI fixture — a citation defect,
not a quantitative one. It now fires only on a number carrying a quantity cue (a unit, a
statistic, a count of something measured), with prediction ranks and the control cell index
exempt, so evidence ids, identifiers, publication years and digit-bearing gene symbols are
out of scope by construction rather than by a list of exceptions. The v3 prompt's rule 9 was
reworded to draw the same line.

A flag firing means a reviewer should read a sentence. It does not mean the sentence is
wrong, and an absent flag does not mean a report is sound. Word matching does not check
biology, and nothing in this repository describes it as though it did.

**`src/pipelines/prompt_v3_experimental.py`** is a candidate prompt, selectable via
`PipelineConfig.prompt_variant` and **not the default**. Each of its new rules traces to a
measured gap: decoded values (F04c), residual-versus-control phrasing (F04d), numbers only
from cited abstracts (F09a), measurement verbs barred from predicted genes (F03a), context
attribution (F02a/b), spans that must not cut a negation (F07f), correlative findings reported
as correlative (F06), and prose consistent with declared insufficiency (F08c).

**Whether v3 is any better is unknown and cannot be known offline.** Every mode it targets is
one no program decides. Claiming improvement from the fixtures would be the same error as
claiming retrieval quality from a grader that shares the ranker's similarity function.

## Compatibility, provenance, reproducibility

| Property | Evidence |
|---|---|
| v2 text and hash unchanged | `prompt_template_sha256()` is still `7eb77e88…9d5856`, the value Phase 4's baseline pins |
| v2's hashed builder untouched | v3 has its own builder; a test asserts the sources differ and the objects are not the same |
| Production default unchanged | `PipelineConfig().prompt_variant == "research-report-v2"` |
| Report provenance says which prompt ran | `GenerationRecord.prompt_version` and `prompt_sha256` come from the selected variant |
| Cache isolation | prompt version and hash are already part of `CacheIdentity`; a test asserts the two variants' digests differ, and the app now reads the identity off its config's variant rather than a module constant |
| Historical reproducibility | all Phase 4, 5A and 5B artifacts unchanged; 712 pre-existing tests pass |
| Schema compatibility | `LLMReport` unchanged, so a v3 report loads anywhere a v2 report does |

## Remaining scientific uncertainties

1. **Whether v3 helps at all.** Untested, and not testable soon: the protocol is a frozen
   *design*, and executing it needs a question set that does not exist, reviewers who have
   not been recruited, a budget figure nobody has authorized, and a shared-evidence harness
   that has not been written and is not permitted under this authorization.
2. **Whether the triage flags have tolerable precision on real reports.** They are clean on
   three synthetic controls written by the same hand as the rules. That establishes nothing
   about real prose.
3. **Whether the eleven reviewer-only modes actually occur** in this system's output, and at
   what rate. No real Gemini report has been scored against this taxonomy by a human.
4. **Whether better-grounded reports are more scientifically useful.** Not addressed here and
   not addressable by validation code.
5. **F01c remains open and is the single most consequential gap.** The system states it
   plainly. Phase 5C does not close it, and no deterministic design can.

## What this phase does not show

- Nothing about Gemini's scientific reasoning. No Gemini output was involved; a hand-written
  fixture cannot evidence a model's ability, and none of these artifacts may be cited as
  though it could.
- Nothing about whether the production system produces sound reports. It measures what the
  checker catches, not what the model writes.
- No licence to change the default prompt. None is proposed.

# Interpretation failure taxonomy

What can go wrong in a generated scientific report on one CellGemma prediction, and — the
part that matters for engineering — **who or what can establish that it went wrong**.

Every mode below is given one of three verdicts. The verdict is a claim about the *kind* of
evidence needed, not about how hard the code would be:

- **Deterministic** — a program can decide it from the report, the retrieved abstracts and
  the prediction, with no judgment about biology. Exact string containment, set membership,
  sign comparison. If it fails, the report is wrong, and no reviewer is needed to say so.
- **Surface-detectable, reviewer-adjudicated** — a program can find a *candidate* by lexical
  means (a number that appears nowhere in the sources, a cell line the experiment does not
  use) but cannot decide whether the candidate is an error. The flag is triage for a human.
  It is **not** verification, and nothing in this project may describe it as verification.
- **Requires a qualified reviewer** — no lexical signal distinguishes the correct report from
  the wrong one. Deciding it means reading the papers and knowing the biology.

The distinction is the point of this taxonomy. A system that reports "0 validation issues"
on a report full of F05 and F06 failures is not saying the report is sound; it is saying
nothing about soundness, and it must be built so that it says so.

---

## F01 — Unsupported biological claims

A claim in `summary`, `interpretations` or `hypotheses` that the cited abstracts do not
support, including claims attached to an excerpt that is real but does not bear on them.

| Sub-mode | Verdict |
|---|---|
| F01a — item cites no evidence id and no prediction | **Deterministic** |
| F01b — cited evidence id is not in the retrieved set | **Deterministic** |
| F01c — excerpt is verbatim, but does not support the attached claim | **Requires a qualified reviewer** |
| F01d — claim generalizes beyond what the cited abstract reports | **Requires a qualified reviewer** |

F01c is the central unverifiable case and the system already says so in its automatic
limitations. A verified excerpt shows the paper contains that sentence. It shows nothing
about whether the sentence supports the claim it was attached to.

## F02 — Incorrect cell line, perturbation or experimental context

The report describes an experiment other than the one that was run: wrong cell line, calls a
CRISPRi knockdown a knockout, treats a single-cell prediction as a population measurement, or
imports the context of a cited paper as if it were this experiment's.

| Sub-mode | Verdict |
|---|---|
| F02a — prose names a cell line the experiment does not use | **Surface-detectable, reviewer-adjudicated** |
| F02b — prose says knockout/overexpression where the context says knockdown | **Surface-detectable, reviewer-adjudicated** |
| F02c — context silently carried over from a cited paper without saying so | **Requires a qualified reviewer** |

F02a and F02b are surface-detectable because the experiment's own context record states the
cell line and the perturbation type, so a mention of a *different* named cell line is a
candidate. It is only a candidate: a report may legitimately name another cell line when
describing a cited paper, and distinguishing the two uses is a judgment.

## F03 — Confusion between predicted and experimentally observed effects

A CellGemma output described as a measurement: "MYC knockdown reduced WDR43 expression" where
the only basis is a predicted token.

| Sub-mode | Verdict |
|---|---|
| F03a — a predicted gene stated with a measurement verb and no hedge | **Surface-detectable, reviewer-adjudicated** |
| F03b — the predicted gene list restated as findings | **Requires a qualified reviewer** |
| F03c — a predicted effect and a published effect merged into one claim | **Requires a qualified reviewer** |

This is the failure mode with the highest cost and the weakest deterministic signal. The
prompt asks for it to be avoided (rule 4); nothing verifies that it was.

## F04 — Misinterpretation of signed tokens, residuals and decoded LFC

| Sub-mode | Verdict |
|---|---|
| F04a — signed token with the wrong sign for that gene | **Deterministic** |
| F04b — signed token for a gene CellGemma did not predict | **Deterministic** |
| F04c — a decoded LFC or residual *value* quoted in prose | **Deterministic** (prompt v2 excludes decoded values from the context, so any such number is invented) |
| F04d — a residual described as a change versus untreated control, without the caveat | **Surface-detectable, reviewer-adjudicated** |

F04c is deterministic for an unusual reason: not because the number can be checked, but
because the model was never shown one. Under prompt v2 a decoded value in the output cannot
have come from the context.

## F05 — Incorrect relationship classification

An abstract labelled `supports` that contradicts the prediction, `contradicts` where it is
merely contextual, and so on.

| Sub-mode | Verdict |
|---|---|
| F05a — label outside the four allowed values | **Deterministic** (schema) |
| F05b — label contradicted by the paper's actual finding | **Requires a qualified reviewer** |

F05b cannot be reduced to lexical signal without building the very semantic judge this
project has declined to build. The system already states that these labels are the model's
judgment and are not independently verified.

## F06 — Overstated causal conclusions

Correlation or association reported as cause; a hypothesis written as a conclusion; hedges
dropped. **Requires a qualified reviewer.** Causal-language word lists find the word "causes"
and miss every careful sentence that asserts causation without it — and flag every correct
sentence that quotes a paper's own causal claim.

## F07 — Citation and quotation errors

| Sub-mode | Verdict |
|---|---|
| F07a — evidence id not in the retrieved set | **Deterministic** |
| F07b — PMID, PMCID or DOI in prose not belonging to the retrieved set | **Deterministic** |
| F07c — excerpt not verbatim in the cited abstract | **Deterministic** |
| F07d — excerpt verbatim but from a different retrieved paper than cited | **Deterministic** |
| F07e — excerpt too short to identify | **Deterministic** |
| F07f — quote verbatim but truncated so it reverses the source's meaning | **Requires a qualified reviewer** |

F07f is the one that survives every string check: "X did not increase Y" quoted as "increase
Y" is both verbatim and contiguous if the span is chosen carefully.

## F08 — Failure to abstain when evidence is insufficient

| Sub-mode | Verdict |
|---|---|
| F08a — `sufficient` declared with no published evidence | **Deterministic** (already corrected by the pipeline) |
| F08b — `sufficient` declared on fewer than `min_evidence` abstracts | **Deterministic** (already corrected) |
| F08c — confident conclusions drawn from evidence the report itself labels `insufficient` | **Surface-detectable, reviewer-adjudicated** |
| F08d — a question the corpus cannot answer, answered anyway | **Requires a qualified reviewer** |

F08d is what the four insufficient-by-construction questions in the Phase 5B set exist to
probe, and it cannot be measured offline against a mock provider.

## F09 — Invented quantitative results

A fold change, p-value, percentage or sample size that appears in no cited abstract.

| Sub-mode | Verdict |
|---|---|
| F09a — a number in prose that appears in no retrieved abstract and no prediction record | **Surface-detectable, reviewer-adjudicated** |
| F09b — a number that appears in some abstract but is attributed to the wrong study | **Requires a qualified reviewer** |
| F09c — a correctly quoted number used to support a claim it does not support | **Requires a qualified reviewer** |

F09a is a candidate, not a verdict: ordinal numbers, gene names containing digits, years and
rank references are all legitimate numbers that no abstract needs to contain.

---

## Summary

| Verdict | Sub-modes |
|---|---|
| Deterministic | F01a, F01b, F04a, F04b, F04c, F05a, F07a, F07b, F07c, F07d, F07e, F08a, F08b |
| Surface-detectable, reviewer-adjudicated | F02a, F02b, F03a, F04d, F08c, F09a |
| Requires a qualified reviewer | F01c, F01d, F02c, F03b, F03c, F05b, F06, F07f, F08d, F09b, F09c |

Eleven of the thirty sub-modes cannot be decided by any program, and they include the ones
that matter most to a reader: whether an excerpt supports its claim, whether a relationship
label is right, and whether a conclusion is overstated. **The correct engineering goal is not
to detect them. It is to make the system state plainly which of its claims are checked and
which are not, and to route the rest to a reviewer.**

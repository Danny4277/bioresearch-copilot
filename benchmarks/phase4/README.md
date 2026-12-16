# Phase 4 — quantitative scientific evaluation

Measured baselines for the released v0.1.4 system. **Nothing in the production app was
changed in this phase**: prompt, retrieval, ranking and validation are the released code,
and the original prediction artifacts are untouched.

Start with [`protocol.md`](protocol.md) for what was measured and what each number means,
then [`../../docs/phase4/findings.md`](../../docs/phase4/findings.md) for the results,
which separate measured from provisional findings.

| File | What it is |
|---|---|
| `baseline.json` | the frozen configuration: released commit, prompt hash, retrieval, embedding, validation, file checksums |
| `protocol.md` | the evaluation protocol and metric definitions |
| `annotation_rubric.md` | relevance and evidence-support rubrics, and the provisional/reviewed rule |
| `questions.json` | the 14 frozen questions, with the development/reserved split fixed before measurement |
| `corpus_manifest.json` | the frozen 424-paper pool: query strings, retrieval date, identifiers, abstract checksums |
| `paper_facts.tsv` | per-paper facts read from each abstract (provisional) |
| `rankings.json` | the four systems' rankings over the frozen pool |
| `relevance_provisional.tsv` | 484 provisional relevance judgments |
| `relevance_template.tsv` | the same rows, blank, for a human annotator |
| `retrieval_metrics.json` | P@5/@12, pooled R@5/@12, nDCG@5/@12, first-direct rank, per split |
| `coverage_probe.json` | the recency-gap finding and the probes that established it |
| `track_a_biological_consistency.json`, `track_a_per_gene.csv` | prediction versus measured perturbation data |
| `report_audit.json` | the claim-level audit of the one recorded report |
| `claim_template.tsv` | the same claims, blank, for a human annotator |
| `proposed_live_evaluation.md` | the live Gemini evaluation that is **proposed, not run** |

## Redistribution

**Abstract text is not committed.** Europe PMC states that copyright holders retain
reproduction and redistribution rights, so the corpus manifest stores identifiers,
bibliographic metadata and the sha256 of each abstract as retrieved;
`scripts/phase4_corpus.py` re-fetches the text into a local cache outside the repository.

**The Replogle 2022 dataset is not committed.** It is CC BY 4.0 and freely available at
DOI `10.25452/figshare.plus.20029387`; `protocol.md` records the file, its md5 and its
sha256 so a local copy can be verified. Model weights, credentials and the abstract cache
all stay outside this repository.

## Note on the split

The reserved questions have now been examined and reported. These fourteen questions are no
longer an untouched test set and must not be reused to judge a future retrieval change;
that needs a new held-out set drawn beforehand.

## Labels are provisional

Every label here was written by Claude. **AI self-evaluation is not independent scientific
review.** Blank annotation templates are committed beside the provisional labels; reviewed
results will be reported separately and never averaged with these.

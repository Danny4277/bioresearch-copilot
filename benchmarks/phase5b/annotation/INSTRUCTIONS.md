# Annotation instructions — PerturbEvidence relevance review

Each row gives you one biological question and one paper. Judge the paper against the
question. That is the whole task.

Your sheet is `pilot.tsv`: **144 rows, 6 for each of 24 questions.** Roughly 1.5–2.5 hours,
and fine to do across several sittings.

Open it in a spreadsheet, fill the blank columns, save as TSV, return it. Partial returns are
useful — send what you have rather than nothing, and leave a row blank rather than guessing at
it. A blank row is recorded as unjudged and is never filled in on your behalf.

## Why your judgments are needed

This project ranks literature against a question and needs to know how good those rankings
are. It has so far measured them only with automated proxies, which judge relevance by
matching words or comparing embeddings. A proxy of that kind cannot establish that a paper is
relevant evidence for a biological question; only a reader can. Nothing in this project is
described as validated until a human has read the papers and said so.

## Reading the abstracts

Each row carries a Europe PMC link that opens the record. If you were also sent a local review
package, it contains the same sheet with each abstract inline, so you can work without opening
anything in a browser. Ask for it if you would prefer to work that way.

Judge from the title and abstract. If they are not enough, say so — see
`insufficient_information_to_judge` below. Reading the full text is welcome but not expected.

## Judge the evidence as written

Judge each paper against the question exactly as the question is worded, on the evidence the
paper itself presents.

The sheet deliberately tells you nothing else. It does not say which method retrieved the
paper, what position it was ranked at, how many methods found it, what any automated grader
labelled it, or what sort of answer the question was expected to have. Rows are shuffled, so
position in the sheet carries nothing either. Please do not try to infer any of it, and
please do not open the `_key.json` file; it exists only to match your answers up afterwards.

Some questions may have a good answer in this corpus and some may not. Both outcomes are
ordinary and expected. `no` and "cannot tell" are full answers, not failures, and a sheet
where every paper under some question is judged irrelevant is a perfectly good result.

## The two axes, which are deliberately separate

The most common mistake is to collapse these. Please keep them apart.

**`topical_relevance`** — is this paper about the same biology the question asks about?

- `on_topic` — yes, squarely
- `partly` — adjacent: related pathway, related cell type, related mechanism
- `off_topic` — no

**`experimental_directness`** — does it contain experimental evidence, and of what kind?

- `direct_experimental_evidence` — reports experiments that bear on the question as asked
- `indirect_or_review` — a review, a commentary, a model, or experiments in a different
  system that bear only indirectly
- `not_evidence` — methods, editorial, or unrelated results

A paper can be `on_topic` and `indirect_or_review`. That combination is informative and is
exactly what gets lost when the axes are merged, so please record it when you see it.

## The remaining columns

**`answers_the_question`** — `yes`, `partly`, or `no`, judged against the question as
written rather than against a more convenient version of it.

**`question_premise_is_sound`** — `yes`, `no`, or `unsure`. If a question assumes something
you believe is false, assumes a method can measure something it cannot, or is posed in a way
you would not accept, mark `no` here and say why in `notes`. You are not obliged to accept a
question's framing in order to answer it, and disagreement recorded here is a result in its
own right rather than an objection to be worked around.

**`insufficient_information_to_judge`** — `yes` when the title and abstract do not let you
decide and you would need the full text. A real and useful answer.

**`uncertain`** — `yes` when you have made a judgment but would not defend it strongly. Use
it freely. An uncertain `yes` is more useful than a confident guess; uncertainty is kept and
analysed separately rather than discarded.

**`notes`** — anything you want to say, particularly where a paper is relevant for a reason
the question did not anticipate, or where you think the question is badly posed.

## What happens to your labels

They will be used to score the retrieval methods and to check whether either automated proxy
tracks human judgment. If they contradict the automated results, that is the finding and it
will be reported as such.

The procedure for analysing them was written down and committed **before this sheet was sent
out**, so it cannot be adjusted once the labels arrive — including how blank rows, "cannot
tell" rows and disagreement between reviewers are handled. It is a working document for
whoever does the analysis rather than part of your task, and you are welcome to ask for it.

Your labels will never be attributed to anyone who did not make them, and pairs nobody judges
will be reported as unjudged rather than treated as irrelevant.

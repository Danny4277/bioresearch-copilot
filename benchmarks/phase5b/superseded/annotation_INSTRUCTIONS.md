# Annotation instructions — Phase 5B relevance pilot

**144 question–paper pairs, 6 for each of 24 questions.** Expect roughly 1.5–2.5 hours. The
sheet is `pilot.tsv`; open it in a spreadsheet, fill the blank columns, save as TSV.

## Why this is being asked

Phase 5B compared five literature-ranking strategies over an identical pool of 424 papers.
The engineering question is settled: candidate-pool size makes no difference at the depth the
system uses. The scientific question is not, and it cannot be settled without you.

The reason is specific. Two automated graders were used, one matching keywords and one
comparing embeddings, and **each one ranks first whichever strategy shares its own notion of
similarity.** The keyword grader puts BM25 first; the embedding grader puts it last. The
embedding grader scores the question-only strategy at exactly 1.0, which is circular — it is
scoring by the same function that strategy ranks by. So the automated labels cannot say which
strategy retrieves better evidence, and nothing in this project will claim they can.

Your judgments are the only ones that can. They are not a formality.

## What is hidden from you, and why

Each row gives you the question and one paper. It does **not** tell you which strategy
retrieved that paper, what position it was ranked at, how many strategies found it, or what
any automated grader labelled it. Rows are shuffled with a fixed seed, so position in the
sheet carries no information either.

Please do not try to infer any of that, and do not look at `pilot_key.json` — it exists only
to map your answers back afterwards.

## The two axes, which are deliberately separate

The most common mistake is to collapse these. Please keep them apart.

**`topical_relevance`** — is this paper about the same biology the question asks about?
- `on_topic` — yes, squarely
- `partly` — adjacent: related pathway, related cell type, related mechanism
- `off_topic` — no

**`experimental_directness`** — does it contain experimental evidence, and of what kind?
- `direct_experimental_evidence` — reports experiments that bear on the question as asked
- `indirect_or_review` — a review, a commentary, a model, or experiments in a different
  system that only bear indirectly
- `not_evidence` — methods, editorial, or unrelated results

A paper can be `on_topic` and `indirect_or_review`. That combination is informative and is
exactly what gets lost when the axes are merged, so please record it when you see it.

## The remaining columns

**`answers_the_question`** — `yes`, `partly`, or `no`. Judge against the question **as
written**, not against a more convenient version of it. Several questions in this set were
written so that the honest answer is `no`; see below.

**`insufficient_information_to_judge`** — `yes` when the title and abstract do not let you
decide and you would need the full text. This is a real and useful answer, not a failure.

**`uncertain`** — `yes` when you have made a judgment but would not defend it strongly. Use
it freely. An uncertain `yes` is far more useful than a confident guess, and uncertainty is
tracked separately in the analysis rather than discarded.

**`notes`** — anything you want to say. Particularly valuable when you think the question
itself is badly posed, when a paper is relevant for a reason the question did not anticipate,
or when you disagree with how the question frames the biology.

## Four questions expect "no"

Four of the 24 were written so that no paper should answer them: they ask for a quantity no
study reports at that precision, or they rest on a false premise about the method. They are
there to test whether the system abstains rather than over-claims.

They are not marked in the sheet, deliberately. If you find yourself answering `no` and
`insufficient_information_to_judge = yes` for every paper under some question, that may be
one of them, and that is the correct outcome — not a sign you are being too strict.

## What will and will not be claimed

Your labels will be used to re-score the five strategies and to check whether either
automated grader tracks human judgment. If they contradict both automated graders, that is
the result and it will be published as such.

No result from this project is described as human-validated until these are in. Nothing you
annotate will be attributed to a human reviewer who did not make it.

## Returning the work

Save `pilot.tsv` with your columns filled and return it. Partial returns are useful — please
send what you have rather than nothing. If a question's wording is wrong or a paper is
miscategorised, say so in `notes`; the protocol can be corrected, and a correction recorded
openly is worth more than a clean-looking dataset.

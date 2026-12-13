# LinkedIn announcement — draft

> **Draft, not posted.** Post only after the release materials are approved and the
> repository is public. The redistribution review in
> [`docs/licensing.md`](../licensing.md) is complete. Attach `docs/media/demo.mp4` (89 s) or
> the GIF, and check that the repository link resolves publicly before posting.

---

## Main draft (~210 words)

Single-cell foundation models will happily predict how a cell responds to a perturbation.
The harder question is the one a reviewer asks next: does the published literature agree,
and what experiment would settle it?

I built **PerturbEvidence** (formerly BioResearch Copilot) to make that question
answerable in one place.

Give it a CellGemma perturbation prediction — here, a CRISPRi knockdown of MYC in K562 — and
it searches Europe PMC, ranks the papers semantically against the prediction and against
deliberately contrary probes, and asks Gemini to write up the agreement, the tension and the
open hypotheses.

What I cared about most was what happens after the model writes:

→ Citations to papers that were not retrieved are stripped out.
→ Every quotation must appear verbatim in the abstract it is attributed to, or it is dropped
  and the drop is recorded.
→ Gene names and directions are checked against the prediction files.
→ Model versions, prompt version and hash, the exact queries, latency, tokens and the
  validation log travel with every report.

It is deliberately modest about itself: the prediction is precomputed, token signs are
residuals rather than fold changes, evidence labels are the model's judgment, a verified
quotation is a quotation — not an endorsement — and the report's interpretations are not
independently verified. All of that is in the interface, not buried in
a README.

It's a research assistant for interpreting perturbation predictions — not a virtual-cell
simulator, and not a clinical tool.

It's open source (Apache-2.0) and runs on your own computer: the worked example works
offline with no API key (installing needs internet), and live reports use your own Gemini
key.
github.com/Danny4277/bioresearch-copilot

#ComputationalBiology #SingleCell #AI #OpenSource #Bioinformatics

---

## Shorter variant (~90 words)

Single-cell models predict how a cell responds to a perturbation. The next question is
whether the literature agrees.

**PerturbEvidence** takes a CellGemma perturbation prediction, retrieves and ranks
Europe PMC papers against it, and has Gemini write a report — then checks what can be
checked: unknown citations stripped, quotations matched verbatim to their abstracts, gene
directions checked against the prediction, and a full provenance record attached to every
export. The interpretations remain the model's, for you to verify.

Precomputed prediction, documented limitations, Apache-2.0. Install it, read the offline
example with no key, and bring your own Gemini key for live reports:
github.com/Danny4277/bioresearch-copilot

#ComputationalBiology #AI #OpenSource

---

## Notes for posting

- LinkedIn does not render Markdown; the arrows and line breaks above are the formatting.
- Lead with the video or GIF — the audit trail is easier to show than to describe.
- Do not claim live CellGemma inference, benchmark results or clinical relevance.
- If asked "does it run the model?", the honest answer is in the first comment: the
  prediction is precomputed and committed; the app interprets it.

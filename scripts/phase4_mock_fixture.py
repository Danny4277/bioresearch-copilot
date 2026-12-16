"""A deterministic, schema-valid mock responder for the Phase 4C harness dry run.

**These are engineering verification fixtures, not scientific evaluation results.** The
content is assembled mechanically from the prompt; it is not a judgement about any paper,
and nothing in a mock report may be read as an evaluation of prompt v2.

What the fixture exists to exercise: that a successful generation flows through the whole
pipeline, that structured-output validation passes on real excerpts, and that request
accounting is right when calls succeed. The first dry run proved none of this, because
``MockLLMProvider()`` with no configured responses raises ``LLMError`` on every call and the
production pipeline catches it and returns an ``llm_error`` report.

Excerpts are copied verbatim out of the prompt's own ``<evidence>`` blocks, so validation
checks them against the same abstracts the live run would use rather than against invented
text. The response is a pure function of the prompt: the same prompt always yields the same
report.
"""

from __future__ import annotations

import json
import re

EVIDENCE_RE = re.compile(
    r'<evidence id="(?P<id>E\d+)"[^>]*>\s*Title:\s*(?P<title>.*?)\s*\n'
    r"Abstract:\s*(?P<abstract>.*?)\s*\n</evidence>",
    re.DOTALL,
)
#: Validation requires at least this many characters, so quote whole sentences.
MIN_QUOTE_CHARS = 20
MAX_QUOTE_CHARS = 300


def parse_evidence(prompt: str) -> list[dict[str, str]]:
    """The ``<evidence>`` blocks of a built prompt, in the order they appear."""
    return [m.groupdict() for m in EVIDENCE_RE.finditer(prompt)]


def first_quotable_sentence(text: str) -> str | None:
    """A verbatim, contiguous slice of ``text``: its first sentence of usable length."""
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
        sentence = sentence.strip()
        if MIN_QUOTE_CHARS <= len(sentence) <= MAX_QUOTE_CHARS:
            return sentence
    stripped = text.strip()
    if len(stripped) >= MIN_QUOTE_CHARS:
        return stripped[:MAX_QUOTE_CHARS].rsplit(" ", 1)[0]
    return None


def predicted_genes(prompt: str) -> tuple[list[str], list[str]]:
    """The signed gene lists, read back out of the prompt."""

    def read(label: str) -> list[str]:
        match = re.search(rf"^{label}: (.+)$", prompt, re.MULTILINE)
        if not match:
            return []
        genes = []
        for item in match.group(1).split(", "):
            token = item.split(" ")[0].strip()
            if token and token[0] in "+-":
                genes.append(token)
        return genes

    return read("Positive residual"), read("Negative residual")


def mock_responder(system: str, prompt: str) -> str:  # noqa: ARG001 - signature is fixed
    """A schema-valid ``LLMReport`` as JSON, derived from this prompt alone."""
    evidence = parse_evidence(prompt)
    up, down = predicted_genes(prompt)

    published = []
    for index, item in enumerate(evidence):
        quote = first_quotable_sentence(item["abstract"]) or first_quotable_sentence(item["title"])
        if quote is None:
            continue
        # Deterministic label rotation, so a dry run exercises every relationship the
        # schema allows. It is not a judgement about the paper.
        relationship = ("contextual", "supports", "inconclusive")[index % 3]
        related = (up + down)[index : index + 1]
        published.append(
            {
                "statement": (
                    f"FIXTURE: mechanically generated from evidence {item['id']} to exercise "
                    "the pipeline. Not a scientific finding."
                ),
                "relationship": relationship,
                "related_predictions": related,
                "excerpts": [{"evidence_id": item["id"], "quote": quote}],
            }
        )

    ids = [item["id"] for item in evidence]
    report = {
        "summary": (
            "FIXTURE REPORT, generated offline by the Phase 4C mock responder to verify the "
            "harness. It contains no scientific evaluation and no live model output."
        ),
        "evidence_sufficiency": "sufficient" if len(published) >= 3 else "limited",
        "published_evidence": published,
        "interpretations": [
            {
                "statement": "FIXTURE interpretation, present only to exercise the schema.",
                "related_predictions": up[:1],
                "evidence_ids": ids[:2],
            }
        ],
        "hypotheses": [
            {
                "statement": "FIXTURE hypothesis, present only to exercise the schema.",
                "rationale": "Mechanically generated; no reasoning is implied.",
                "related_predictions": down[:1],
                "evidence_ids": ids[:1],
                "proposed_experiment": "None. This is a verification fixture.",
            }
        ],
        "limitations": [
            "This report is a mock fixture and carries no scientific content.",
        ],
    }
    return json.dumps(report)

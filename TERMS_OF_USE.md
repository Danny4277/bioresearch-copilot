# Terms of use for hosted PerturbEvidence

Version 2026-12-12.1. These terms govern the use of any hosted deployment of PerturbEvidence
(formerly BioResearch Copilot) run from this repository, public or private, by anyone who opens it. On a hosted
deployment you accept them by ticking the acceptance box before your first live report in a
browser session. If you do not accept them, do not generate reports; you can still read the
historical example or install the app locally.

If you install and run the app yourself, these terms do not bind you, but the third-party
terms named below apply to you directly: you download EmbeddingGemma under the Gemma Terms
of Use and call the Gemini API under your own agreement with Google.

## 1. Who may use it

The app is an early-access research preview for **professional or academic research** by
**adults aged 18 or over**. It is not a consumer service and is not intended for anyone
under 18.

## 2. Not for clinical use

The app interprets a precomputed model prediction against published abstracts. Its reports
are model output, not measurements, not peer-reviewed findings and not medical advice. Do
not use the app or its reports for clinical diagnosis, patient care, treatment or any other
medical decision, to provide medical advice, or in any manner that needs clearance by a
medical device regulator. The CellGemma model card states that the model must not be used
for clinical diagnosis, patient care or medical decision-making.

## 3. What you must not submit

Do not enter personal information, patient or health information, confidential material,
unpublished findings, or any other sensitive information, in a question or anywhere else in
the app.

## 4. Gemini API and your data

A live report sends your question, the prediction context and the retrieved abstracts to
Google's Gemini API.

- **The app's shared key** uses Google's unpaid (free-tier) service. Under the Gemini API
  Additional Terms of Service, Google uses content submitted to unpaid services and the
  responses to provide, improve and develop its products and machine-learning technologies,
  human reviewers may read, annotate and process the input and output, and Google asks that
  no sensitive, confidential or personal information be submitted.
- **A personal key** is used under your own agreement with Google, and your own project's
  data-use terms and billing apply. The app holds it for your browser session only.
- Those terms allow only paid services when an API client is made available to users in
  the European Economic Area, Switzerland or the United Kingdom.
- **PerturbEvidence is released as open-source software that you install and run with
  your own credentials. There is no public hosted deployment offering live reports.** A
  hosted deployment that uses the shared free-tier key is offered only to people for whom
  that use is permitted.
- **If you install the app yourself**, your use of the Gemini API is governed by your own
  agreement with Google, including its regional, age and data-use terms; the open-source
  licence does not exempt any use from them.

Read the terms themselves: <https://aistudio.google.com/docs/terms>. A summary with dates is
in [`docs/data-privacy.md`](docs/data-privacy.md).

## 5. Gemma use restrictions

The app uses **EmbeddingGemma** (`google/embeddinggemma-300m`) on its server to rank
abstracts. EmbeddingGemma is provided under and subject to the **Gemma Terms of Use**:
<https://gemma.ai/resources/terms/> (last modified 1 April 2026).

As a condition of using the app, **you must not use the app, or any output of it**:

1. for any of the restricted uses set out in the **Gemma Prohibited Use Policy**,
   <https://gemma.ai/resources/prohibited-use/> (last modified 21 February 2024), which is
   incorporated into these terms by reference; or
2. in violation of applicable laws and regulations.

In outline, that policy covers content that infringes others' rights; dangerous, illegal or
malicious activity, including the unlicensed practice of a profession such as medicine;
content meant to misinform or mislead, including misleading claims of expertise in areas
such as health and automated decisions in domains such as healthcare; and sexually explicit
content. The outline does not replace the policy; the linked text governs.

You are responsible for the outputs you generate and for how you use them. The operator may
restrict or end access to anyone who breaches these terms.

## 6. Literature content

Titles, abstracts and other content retrieved from Europe PMC remain the property of their
copyright holders, and Europe PMC states that reproduction, redistribution or reuse beyond
what copyright law allows needs the copyright holder's permission. Abstracts are shown to you,
and included in your downloads, so that you can check the report against its sources for
your own research. Do not republish them except as each article's licence or the law allows.

## 7. Outputs

Reports are written by a language model and can be wrong, incomplete or misleading, even
when every quotation has been verified against its abstract. Check the cited papers before
relying on anything in a report.

## 8. Availability and warranty

The app is an early-access preview on free infrastructure. It can be slow, unavailable,
limited, paused or withdrawn at any time, and live reports can be switched off. The software
is provided under the Apache License 2.0, "as is", without warranties or conditions of any
kind; see [`LICENSE`](LICENSE).

## 9. Changes

These terms carry a version date. When it changes, a hosted deployment asks for acceptance
again before the next live report.

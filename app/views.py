"""Streamlit rendering for each part of a report. Data preparation lives in view_models."""

from __future__ import annotations

import json

import altair as alt
import pandas as pd
import streamlit as st

from app import access, content, terms
from app import view_models as vm
from src.pipelines.examples import HistoricalExample
from src.pipelines.perturbation import DECODER_CAVEAT
from src.pipelines.render import render_markdown
from src.pipelines.schemas import (
    ExperimentContext,
    ModelPredictions,
    PredictionProvenance,
    ResearchReport,
)

# Dark identity: steps chosen for the deep-blue surface (#0b1b33), not flipped from the
# light ones. Validated with the dataviz palette checker (dark, that surface): the
# polarity pair passes CVD separation (ΔE 19.7 protan) and every mark clears 4.5:1.
SURFACE = "#0b1b33"
POSITIVE_COLOR = "#f4696a"
NEGATIVE_COLOR = "#4d9bf0"
DECODED_COLOR = "#8b6ef0"
INK, INK_2, GRID = "#f2f6fc", "#aebfd6", "#1e3557"
RELATIONSHIP_BADGE = {
    "supports": ("green", ":material/thumb_up:"),
    "contradicts": ("red", ":material/thumb_down:"),
    "contextual": ("gray", ":material/info:"),
    "inconclusive": ("orange", ":material/help:"),
}


# Bold white accent on the deep-blue base: 17.2:1 against the surface, and no chart
# mark is white, so an accent can never be mistaken for data.
ACCENT = "#ffffff"


def _axis(**kw) -> alt.Axis:
    return alt.Axis(labelColor=INK_2, titleColor=INK_2, gridColor=GRID, domainColor="#2b4a75", **kw)


# ----------------------------------------------------------------------------- identity


def header() -> None:
    """Wordmark, descriptor and the standing 'no live inference' chip."""
    left, right = st.columns([3, 2], vertical_alignment="center")
    with left:
        st.markdown(
            f"<div class='bc-wordmark'><span class='bc-mark'></span>"
            f"<span class='bc-name'>{content.PRODUCT_NAME}</span></div>"
            f"<div class='bc-tagline'>{content.TAGLINE}</div>"
            f"<div class='bc-former'>{content.FORMER_NAME_NOTICE}</div>",
            unsafe_allow_html=True,
        )
    with right:
        st.markdown(
            f"<div class='bc-chip'>{content.NO_LIVE_INFERENCE}</div>", unsafe_allow_html=True
        )


def intro() -> None:
    """What this is, who it is for, and what makes a report trustworthy."""
    st.markdown(content.INTRO)
    st.markdown(content.AUDIENCE)
    cols = st.columns(len(content.VALUE))
    for col, (title, body) in zip(cols, content.VALUE, strict=True):
        with col, st.container(border=True, height="stretch"):
            st.markdown(f"**{title}**")
            st.caption(body)


def mode_cards(hosted: bool = False) -> None:
    """Side-by-side onboarding for the access modes: what each needs and what it costs."""
    cards = content.mode_cards(hosted)
    cols = st.columns(len(cards))
    for col, card in zip(cols, cards, strict=True):
        with col, st.container(border=True, height="stretch"):
            st.markdown(f"{card.icon} **{card.title}**")
            st.write(card.body)
            st.caption(f"**Needs.** {card.needs}")
            st.caption(f"**Cost.** {card.cost}")
    st.caption(content.FIRST_STEPS)
    st.caption(content.PRIVACY_NOTE)


def how_it_works(expanded: bool = False) -> None:
    with st.expander("How it works", expanded=expanded, icon=":material/account_tree:"):
        st.caption(content.LIVE_PIPELINE)
        for i, stage in enumerate(content.HOW_IT_WORKS, start=1):
            with st.container(border=True):
                st.markdown(f"**{i}. {stage.name}** — {stage.role}")
                st.write(stage.detail)
                st.caption(f"[{stage.source}]({stage.source})")


def about() -> None:
    with st.expander("About, licence and limitations", icon=":material/info:"):
        st.markdown(content.ABOUT)
        st.markdown(
            f"[Source code and issues]({content.REPO_URL}) · "
            f"[Licence]({content.REPO_URL}/blob/main/LICENSE) ({content.LICENSE}) · "
            f"[Known limitations]({content.REPO_URL}/blob/main/README.md#known-limitations)"
        )
        st.markdown("**Built on**")
        for name, who, url in content.ACKNOWLEDGMENTS:
            st.caption(f"- [{name}]({url}) — {who}")
        st.markdown("**Research data privacy**")
        st.caption(content.PRIVACY_NOTE)
        st.caption(
            f"Details: [docs/data-privacy.md]({content.REPO_URL}/blob/main/docs/data-privacy.md)"
        )
        st.markdown("**Scientific limitations**")
        for item in content.SCIENTIFIC_LIMITATIONS:
            st.caption(f"- {item}")


def _terms_markdown() -> str:
    """TERMS_OF_USE.md with its repository-relative links pointed at the repository."""
    md = terms.text()
    for target in ("docs/data-privacy.md", "LICENSE"):
        md = md.replace(f"]({target})", f"]({content.REPO_URL}/blob/main/{target})")
    return md


def terms_acceptance(state) -> None:
    """Hosted deployments only: the session accepts the terms before its first live report."""
    with st.container(border=True):
        st.markdown(terms.SUMMARY)
        with st.expander("Read the Terms of Use", icon=":material/gavel:"):
            st.markdown(_terms_markdown())
        ticked = st.checkbox(
            terms.CHECKBOX_LABEL, value=terms.accepted(state), key=terms.WIDGET_KEY
        )
        terms.record(state, ticked)


def terms_of_use() -> None:
    with st.expander("Terms of use", icon=":material/gavel:"):
        st.markdown(_terms_markdown())


def explain(term: str, label: str | None = None) -> None:
    """A small inline popover for one glossary term."""
    with st.popover(label or term.replace("_", " ").capitalize(), icon=":material/help:"):
        st.markdown(content.GLOSSARY[term])


# ----------------------------------------------------------------------------- banners


def prediction_banner(
    context: ExperimentContext, provenance: PredictionProvenance, selection=None
) -> None:
    """What this report is about. For an imported artifact the heading says so, and a
    synthetic fixture says that first, before anything else."""
    commit = (provenance.source_commit or "unknown")[:12]
    if selection is None or selection.origin == "reference":
        st.info(
            f"**Precomputed CellGemma prediction** · {context.perturbation_type} of "
            f"**{context.perturbation_target}** · {context.cell_line} control cell "
            f"{context.cell_index} · {provenance.decoding} decoding on "
            f"{provenance.accelerator} · files at commit `{commit}`\n\n"
            "Your question changes which papers are retrieved and how the report is "
            "written. It does **not** run CellGemma or create a new cellular prediction; "
            "live CellGemma inference is not available in this version.",
            icon=":material/science:",
        )
        return
    d = selection.describe()
    cell = f"{context.cell_line} control cell {d['control_cell']}"
    dose = ""
    if d["drug_concentration"] != "not applicable":
        dose = f" · {d['drug_concentration']} for {d['exposure_duration']}"
    banner = st.warning if selection.synthetic else st.info
    prefix = (
        "**SYNTHETIC TEST FIXTURE — not a model prediction of anything.** "
        if selection.synthetic
        else ""
    )
    banner(
        f"{prefix}**Imported prediction artifact** `{d['prediction_id']}` · "
        f"{context.perturbation_type} of **{context.perturbation_target}** · {cell}{dose} · "
        f"{d['model']} rev `{d['model_revision'][:12]}` · {provenance.decoding} decoding\n\n"
        f"Data available: {d['available_data']}. Dataset: {d['dataset']}.\n\n"
        "Your question changes which papers are retrieved and how the report is written. "
        "It does **not** run any model on this prediction.",
        icon=":material/science:",
    )
    if selection.limitations:
        with st.expander("Recorded scientific limitations for this prediction"):
            for limitation in selection.limitations:
                st.caption(f":material/warning: {limitation}")


def prediction_selector(
    entries: list[dict[str, str]], current_id: str | None, describe: dict[str, str]
) -> str | None:
    """Local-only prediction picker. Returns the chosen id, or ``None`` for no change.

    Unavailable artifacts are listed with their reason rather than hidden, so a registry
    whose artifact stopped loading says so instead of appearing to hold one prediction
    fewer.
    """
    available = [e for e in entries if e["status"] == "available"]
    broken = [e for e in entries if e["status"] != "available"]
    with st.expander("Prediction", expanded=not describe):
        labels = {e["prediction_id"]: e["label"] for e in available}
        ids = list(labels)
        index = ids.index(current_id) if current_id in ids else 0
        chosen = st.selectbox(
            "Which prediction this report is about",
            ids,
            index=index,
            format_func=lambda pid: labels.get(pid, pid),
            key="prediction_choice",
        )
        if not describe:  # the current selection failed to verify: nothing to describe
            for entry in broken:
                st.caption(f":material/error: `{entry['prediction_id']}` — {entry['status']}")
            return chosen
        rows = [
            ("Prediction", describe["label"]),
            (
                "Perturbation",
                f"{describe['perturbation_type']} of {describe['perturbation_target']}",
            ),
            ("Cell line", f"{describe['cell_line']} (control cell {describe['control_cell']})"),
            ("Dataset", describe["dataset"]),
            ("Concentration", describe["drug_concentration"]),
            ("Exposure", describe["exposure_duration"]),
            ("Model", f"{describe['model']} rev {describe['model_revision'][:12]}"),
            ("Generation", describe["decoding"]),
            ("Available data", describe["available_data"]),
            ("Identity", describe["identity"]),
        ]
        st.markdown("\n".join(f"- **{name}:** {value}" for name, value in rows))
        for entry in broken:
            st.caption(f":material/error: `{entry['prediction_id']}` — {entry['status']}")
    return chosen


def prediction_recovery_selector(
    entries: list[dict[str, str]], failed_id: str | None
) -> str | None:
    """The picker shown when the selected prediction failed to verify.

    Deliberately not the ordinary selector. That one is a plain list, and a list whose
    current value has just disappeared silently falls back to its first entry — which is
    the reference prediction, which would be the very substitution this page exists to
    refuse. This one starts on a placeholder, so nothing is selected until somebody
    actually selects it.
    """
    available = [e for e in entries if e["status"] == "available"]
    labels = {e["prediction_id"]: e["label"] for e in available}
    placeholder = "— choose a prediction —"
    chosen = st.selectbox(
        "Choose a prediction to continue with",
        ["", *labels],
        index=0,
        format_func=lambda pid: placeholder if pid == "" else labels.get(pid, pid),
        key="prediction_recovery",
    )
    for entry in entries:
        if entry["status"] != "available":
            st.caption(f":material/error: `{entry['prediction_id']}` — {entry['status']}")
    listed = {e["prediction_id"] for e in entries}
    if failed_id and failed_id not in labels and failed_id not in listed:
        # Only when the registry does not list it at all: an artifact the registry lists as
        # unavailable has already printed its reason just above, and saying it twice reads
        # like two different problems.
        st.caption(f":material/error: `{failed_id}` — not in this registry")
    return chosen or None


def example_banner(example: HistoricalExample) -> None:
    st.warning(
        f"**{example.title}**\n\n{example.description}\n\n*{example.content_policy}*",
        icon=":material/history:",
    )
    for a in example.annotations:
        ref = f" See `{a.reference}`." if a.reference else ""
        st.caption(f":material/edit_note: **Annotation ({a.date}).** {a.text}{ref}")


# ----------------------------------------------------------------------------- report tab


def _badges(report: ResearchReport) -> None:
    status_color = {"complete": "green", "insufficient_evidence": "orange"}.get(
        report.status, "red"
    )
    strength_color = {"sufficient": "green", "limited": "orange"}.get(
        report.evidence_sufficiency, "red"
    )
    cols = st.columns([1.2, 1.2, 1, 1, 1, 1])
    with cols[0]:
        st.caption("Status")
        st.badge(report.status.replace("_", " "), color=status_color)
    with cols[1]:
        st.caption("Evidence strength")
        st.badge(report.evidence_sufficiency, color=strength_color)
    for col, (rel, n) in zip(cols[2:], vm.relationship_counts(report).items(), strict=True):
        col.metric(rel.capitalize(), n)


def _notices(report: ResearchReport) -> None:
    for n in vm.report_notices(report):
        {"error": st.error, "warning": st.warning}.get(n.level, st.caption)(n.text)


def _preds(refs: list[str]) -> str:
    return " ".join(f"`{r}`" for r in refs)


def export_json(report: ResearchReport, served=None) -> str:
    """The JSON export. A cached report gains a top-level ``served_from_cache`` object;
    the report itself — its schema, generation date, provenance, citations and validation —
    is exactly as generated."""
    if served is None:
        return report.model_dump_json(indent=2)
    data = {"served_from_cache": served.as_dict(), **report.model_dump(mode="json")}
    return json.dumps(data, indent=2, ensure_ascii=False)


def export_markdown(report: ResearchReport, extra_markdown: str = "", served=None) -> str:
    prefix = f"> **{served.label}**\n\n" if served is not None else ""
    return prefix + extra_markdown + render_markdown(report)


def report_tab(report: ResearchReport, extra_markdown: str = "", served=None) -> None:
    """``served``: a ``limits.CacheServing`` when the report came from the shared cache."""
    if served is not None:
        st.info(served.label, icon=":material/cached:")
    st.caption(content.TAB_HELP["Report"])
    _badges(report)
    help_cols = st.columns([1.4, 1.3, 1.4, 2.9])
    with help_cols[0]:
        explain("evidence_strength", "Evidence strength")
    with help_cols[1]:
        explain("relationships", "Evidence labels")
    with help_cols[2]:
        explain("citation_validation", "Citation checks")
    _notices(report)
    st.subheader("Summary")
    st.write(report.summary)

    st.subheader("Published evidence")
    if not report.published_evidence:
        st.caption("No verified published evidence.")
    for rel in ("supports", "contradicts", "contextual", "inconclusive"):
        items = [e for e in report.published_evidence if e.relationship == rel]
        if not items:
            continue
        color, icon = RELATIONSHIP_BADGE[rel]
        st.badge(f"{rel.capitalize()} ({len(items)})", icon=icon, color=color)
        for item in items:
            with st.container(border=True):
                st.markdown(item.statement)
                if item.related_predictions:
                    st.caption("Related CellGemma tokens: " + _preds(item.related_predictions))
                for x in item.excerpts:
                    st.markdown(f"> “{x.quote}” — **[{x.evidence_id}]** :green[verified]")

    st.subheader("Biological interpretations")
    for i in report.interpretations or []:
        refs = f" [{', '.join(i.evidence_ids)}]" if i.evidence_ids else ""
        st.markdown(f"- {i.statement}{refs}")
        if i.related_predictions:
            st.caption("  Tokens: " + _preds(i.related_predictions))
    if not report.interpretations:
        st.caption("None.")

    st.subheader("Research hypotheses")
    for n, h in enumerate(report.hypotheses, start=1):
        with st.expander(f"H{n}. {h.statement}", expanded=n == 1):
            st.markdown(f"**Rationale.** {h.rationale}")
            st.markdown(f"**Proposed experiment.** {h.proposed_experiment}")
            refs = ", ".join(h.evidence_ids) or "none"
            st.caption(f"Evidence: {refs} · Tokens: {_preds(h.related_predictions) or 'none'}")
    if not report.hypotheses:
        st.caption("None.")

    st.subheader("Limitations")
    left, right = st.columns(2)
    with left:
        st.markdown("**Stated by the LLM**")
        for t in report.limitations or ["None."]:
            st.markdown(f"- {t}")
    with right:
        st.markdown("**Stated by the pipeline**")
        for t in report.automatic_limitations:
            st.markdown(f"- {t}")

    st.subheader("Download")
    stem = vm.file_stem(report)
    c1, c2 = st.columns(2)
    c1.download_button(
        "Report JSON",
        export_json(report, served),
        file_name=f"{stem}.json",
        mime="application/json",
        icon=":material/data_object:",
        on_click="ignore",
        key="download_json",
    )
    c2.download_button(
        "Report Markdown",
        export_markdown(report, extra_markdown, served),
        file_name=f"{stem}.md",
        mime="text/markdown",
        icon=":material/description:",
        on_click="ignore",
        key="download_markdown",
    )


# ----------------------------------------------------------------------------- publications


def publications_tab(report: ResearchReport) -> None:
    cards = vm.publication_cards(report)
    st.caption(content.TAB_HELP["Publications"])
    explain("citation_validation", "What verified means")
    st.caption(
        f"{len(cards)} retrieved publications, ranked by cosine similarity to the question, "
        "a context text, neutral gene texts and contrary probes."
    )
    for c in cards:
        with st.container(border=True):
            st.markdown(f"**[{c.evidence_id}] [{c.title}]({c.links['Europe PMC']})**")
            st.caption(c.meta)
            st.markdown(" · ".join(f"[{name}]({url})" for name, url in c.links.items()))
            badges = st.columns([1, 1, 1, 3])
            badges[0].badge(f"score {c.score:.3f}", color="gray")
            if c.contrary_probe:
                badges[1].badge("contrary probe", icon=":material/swap_vert:", color="violet")
            if not c.cited:
                badges[2].badge("not cited", color="gray")
            for cit in c.citations:
                color, icon = RELATIONSHIP_BADGE[cit.relationship]
                st.badge(cit.relationship, icon=icon, color=color)
                st.markdown(cit.statement)
                for q in cit.quotes:
                    st.markdown(f"> “{q}” :green[verified in this abstract]")
            if c.cited_elsewhere:
                st.caption("Also cited in: " + ", ".join(c.cited_elsewhere))
            st.caption("Found by: " + ", ".join(c.found_by))
            if c.abstract:
                with st.expander("Abstract"):
                    st.write(c.abstract)


# ----------------------------------------------------------------------------- prediction


def _ranked_chart(predictions: ModelPredictions) -> alt.Chart:
    df = pd.DataFrame(vm.token_rows(predictions))
    df["label"] = df["rank"].astype(str) + ". " + df["token"]
    color = alt.Color(
        "direction:N",
        scale=alt.Scale(domain=[vm.POSITIVE, vm.NEGATIVE], range=[POSITIVE_COLOR, NEGATIVE_COLOR]),
        legend=alt.Legend(title=None, orient="top", labelColor=INK_2),
    )
    base = alt.Chart(df).encode(
        x=alt.X(
            "direction:N",
            sort=[vm.POSITIVE, vm.NEGATIVE],
            axis=_axis(title=None, labelAngle=0, labelLimit=240),
        ),
        y=alt.Y("rank:O", axis=_axis(title="Rank (1 = strongest)")),
        tooltip=["rank", "token", "direction"],
    )
    points = base.mark_circle(size=110, opacity=1).encode(color=color)
    labels = base.mark_text(align="left", dx=10, color=INK, fontSize=12).encode(text="label")
    return (points + labels).properties(height=24 * len(df) + 40)


def _signed_bars(df: pd.DataFrame, field: str, title: str, domain: list[float]) -> alt.Chart:
    """Signed bars with the value written at each bar's end: direction is never color alone."""
    order = df["token"].tolist()
    base = alt.Chart(df).encode(
        y=alt.Y("token:N", sort=order, axis=_axis(title=None)),
        x=alt.X(
            f"{field}:Q", scale=alt.Scale(domain=domain), axis=_axis(title=title, format="+.2f")
        ),
        tooltip=["rank", "token", alt.Tooltip(f"{field}:Q", format="+.3f")],
    )
    bars = base.mark_bar(color=DECODED_COLOR, cornerRadiusEnd=4, height={"band": 0.7})
    labels = base.mark_text(
        align=alt.expr(f"datum.{field} < 0 ? 'right' : 'left'"),
        dx=alt.expr(f"datum.{field} < 0 ? -6 : 6"),
        color=INK_2,
        fontSize=11,
    ).encode(text=alt.Text(f"{field}:Q", format="+.2f"))
    return (bars + labels).properties(height=22 * len(df) + 30)


def _reference_prediction_tab(predictions: ModelPredictions) -> None:
    """The released presentation of the committed MYC/K562 prediction, unchanged.

    Every sentence here is a statement about *that* run: its decoder, its mean-shift
    baseline, its untreated control, its documented sign disagreement. None of it is true
    of an arbitrary imported artifact, which is why an imported one is drawn separately
    rather than by parameterising this.
    """
    st.caption(content.TAB_HELP["Prediction"])
    st.subheader("Ranked CellGemma tokens (primary prediction)")
    st.info(predictions.direction_reference, icon=":material/info:")
    explain("residual", "What a residual is")
    left, right = st.columns([3, 2])
    with left:
        st.altair_chart(_ranked_chart(predictions), width="stretch")
    with right:
        st.markdown("**Raw CellGemma output**")
        st.code(predictions.generated_text, language=None, wrap_lines=True)
        st.dataframe(pd.DataFrame(vm.token_rows(predictions)), hide_index=True, height=300)
    st.caption(predictions.source)

    st.divider()
    st.subheader("Decoded expression values (experimental)")
    st.error(DECODER_CAVEAT, icon=":material/warning:")
    lfc_help, dec_help, _ = st.columns([1.4, 1.8, 2.8])
    with lfc_help:
        explain("lfc", "Residual vs LFC")
    with dec_help:
        explain("decoder", "Why this is experimental")
    s = vm.decoder_summary(predictions)
    m1, m2 = st.columns(2)
    m1.metric(
        "Token vs decoded residual: sign disagrees",
        f"{s.residual_disagree} / {s.residual_known}",
        help="The residual is the quantity a token describes. On this truncated 25-gene "
        "list every sign disagrees; in a full-length research prediction the top of the "
        "list agrees and the bottom does not. The decoder is not validated.",
    )
    m2.metric(
        "Token vs final LFC: sign disagrees",
        f"{s.lfc_disagree} / {s.lfc_known}",
        help="LFC is the change vs the untreated control and includes the dataset-wide mean "
        "shift, so it can legitimately differ from the token. Not necessarily an error.",
    )
    df = pd.DataFrame(vm.decoded_rows(predictions))
    # One shared scale, so the two panels can be compared directly.
    limit = float(df[["residual", "lfc"]].abs().max().max() or 0.1) * 1.1
    domain = [-limit, limit]
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Decoded residual vs mean-shift baseline**")
        if df["residual"].notna().any():
            st.altair_chart(_signed_bars(df, "residual", "Residual", domain), width="stretch")
        else:
            st.caption("Not available for this report.")
    with c2:
        st.markdown("**Decoded LFC vs untreated control**")
        st.altair_chart(_signed_bars(df, "lfc", "LFC", domain), width="stretch")
    with st.expander("Table: decoded values and sign checks"):
        st.dataframe(df, hide_index=True)
    st.markdown("**Largest absolute decoded LFC (any gene, not CellGemma's ranking)**")
    st.dataframe(pd.DataFrame(vm.top_lfc_rows(predictions)), hide_index=True)


def _artifact_prediction_tab(predictions: ModelPredictions, selection) -> None:
    """An imported artifact, drawn from what its manifest actually records.

    Nothing here is inferred. There is no decoder discrepancy unless the artifact's own
    decoder and signs disagree, no untreated control and no mean-shift baseline unless the
    artifact's decoder says so, and no magnitude chart where no magnitude was recorded.
    """
    m = selection.manifest
    st.caption(content.TAB_HELP["Prediction"])
    if selection.synthetic:
        st.warning(
            "**SYNTHETIC TEST FIXTURE.** These numbers are invented. Nothing on this tab "
            "is a measurement, a prediction of anything, or evidence about any gene.",
            icon=":material/science:",
        )
    st.subheader(f"Ranked signed tokens — {m.model.name}")
    if selection.direction_reference_known:
        st.info(predictions.direction_reference, icon=":material/info:")
    else:
        st.warning(
            "This artifact records no decoder, so a token's sign has **no stated numeric "
            "reference**. The signs order the genes and separate them into positive and "
            "negative tokens; they are not up- or downregulation, and no baseline is "
            "implied.",
            icon=":material/help:",
        )
    left, right = st.columns([3, 2])
    with left:
        st.altair_chart(_ranked_chart(predictions), width="stretch")
    with right:
        st.markdown("**Signed tokens as recorded**")
        st.code(predictions.generated_text, language=None, wrap_lines=True)
        st.dataframe(pd.DataFrame(vm.token_rows(predictions)), hide_index=True, height=300)
    st.caption(predictions.source)

    st.divider()
    if not selection.decoded_values_available:
        st.subheader("Decoded magnitudes")
        st.info(
            "**No decoded magnitudes are available for this artifact.** It records signed "
            "gene tokens only. No magnitude chart, table or ranking is shown, because "
            "there is no magnitude to show — not because one failed to load.",
            icon=":material/data_alert:",
        )
        return

    representation = (m.decoded_values_representation or "value").replace("_", " ")
    st.subheader(f"Decoded {representation}")
    decoder = m.decoder
    if decoder is not None:
        st.caption(
            f"Decoder: {decoder.name} rev {decoder.revision[:12]}. "
            f"Baseline: {decoder.baseline_description}"
        )
    else:
        st.caption("No decoder is recorded for this artifact; the values are as supplied.")
    rows = []
    for gene in predictions.genes:
        value = gene.lfc if gene.lfc is not None else gene.residual
        rows.append(
            {
                "rank": gene.rank,
                "token": gene.signed,
                "gene": gene.symbol,
                representation: value,
            }
        )
    df = pd.DataFrame(rows)
    values = df[representation]
    if values.notna().any():
        limit = float(values.abs().max() or 0.1) * 1.1
        plot = df.rename(columns={representation: "value"})
        st.altair_chart(
            _signed_bars(plot, "value", representation.title(), [-limit, limit]),
            width="stretch",
        )
    else:
        st.caption("Recorded as available, but no value was present for any ranked gene.")
    with st.expander(f"Table: decoded {representation}"):
        st.dataframe(df, hide_index=True)


def prediction_tab(predictions: ModelPredictions, selection=None) -> None:
    """What the selected prediction actually is.

    The reference prediction keeps its released presentation exactly; an imported artifact
    gets one built from its own recorded metadata.
    """
    if selection is None or selection.origin == "reference" or selection.manifest is None:
        _reference_prediction_tab(predictions)
    else:
        _artifact_prediction_tab(predictions, selection)


# ----------------------------------------------------------------------------- provenance


def _kv(rows: dict) -> None:
    st.table(pd.DataFrame({"": list(rows), "value": [str(v) for v in rows.values()]}))


def provenance_tab(report: ResearchReport) -> None:
    st.caption(content.TAB_HELP["Provenance"])
    c, p, g, r = report.context, report.provenance, report.generation, report.retrieval
    st.subheader("Experimental context")
    _kv(
        {
            "Perturbation": f"{c.perturbation_type} of {c.perturbation_target}",
            "Cell line / control cell": f"{c.cell_line}, index {c.cell_index}",
            "Dataset": c.dataset,
            "Prompt field": c.perturbation_prompt,
            "Notes": c.notes,
            "Modality sources": ", ".join(c.modality_sources),
        }
    )
    st.subheader("Prediction")
    _kv(
        {
            "Source": f"{p.source} (not generated by this app)",
            "Model": p.model_id,
            "Decoding": f"{p.decoding}, max_new_tokens {p.max_new_tokens}",
            "Accelerator / software": f"{p.accelerator}; {p.framework}",
            "Files": p.run_dir,
            "Source commit": p.source_commit,
            "Modified since commit": p.modified_since_commit,
            **{f"sha256 {k}": v for k, v in p.file_sha256.items()},
        }
    )
    st.subheader("Generation")
    if g is None:
        st.caption("The LLM was not called.")
    else:
        _kv(
            {
                "Provider": g.provider,
                "Requested model": g.requested_model,
                "Returned model version": g.returned_model_version or "not reported",
                "Prompt version": g.prompt_version,
                "Prompt sha256": g.prompt_sha256,
                "Settings": g.settings,
                "Attempts": g.attempts,
                "Latency (s)": g.latency_s,
                "Token usage": g.usage or "not reported",
                "Error": g.error or "none",
            }
        )
    st.subheader("Retrieval")
    _kv(
        {
            "Literature coverage": r.literature_coverage or "not recorded",
            "Incomplete queries": "; ".join(r.incomplete_queries) or "none",
            "Index": f"{r.index_size} papers, {r.index_model_id}",
            "New papers added": r.added_to_index,
            "Errors": "; ".join(r.errors) or "none",
        }
    )
    st.dataframe(
        pd.DataFrame(
            [
                {"Europe PMC query": q, "results": str(r.fetched.get(q, "not run"))}
                for q in r.europe_pmc_queries
            ]
        ),
        hide_index=True,
    )
    st.dataframe(pd.DataFrame([t.model_dump() for t in r.ranking_texts]), hide_index=True)
    st.subheader("Validation")
    explain("citation_validation", "What is checked")
    v = report.validation
    st.caption(
        f"Excerpts verified {v.excerpts_verified}/{v.excerpts_checked} · items dropped "
        f"{v.items_dropped} · issues {len(v.issues)}"
    )
    if v.issues:
        st.dataframe(pd.DataFrame([i.model_dump() for i in v.issues]), hide_index=True)


# ----------------------------------------------------------------------------- access modes


_ACTION_ICONS = {access.EXAMPLE: ":material/history:", access.PERSONAL: ":material/key:"}


def _alternatives(hosted: bool, on_switch, mode: str | None = None) -> None:
    """The other ways in. Always offered after a failure and in the non-live modes.

    ``on_switch(mode_id)`` changes the app's mode; it is the only thing an in-app option
    does, so none of them sends a request.
    """
    st.markdown("**Other ways to continue**")
    for alt_ in access.alternatives(hosted, mode):
        with st.container(border=True):
            if alt_.url:
                st.markdown(f"[{alt_.label}]({alt_.url}) — {alt_.detail}")
            else:
                left, right = st.columns([1, 3], vertical_alignment="center")
                left.button(
                    alt_.label,
                    icon=_ACTION_ICONS.get(alt_.action),
                    on_click=on_switch,
                    args=(alt_.action,),
                    key=f"alt_{alt_.action}",
                )
                right.markdown(alt_.detail)


def failure_panel(notice: access.Notice, hosted: bool, on_switch, mode: str | None = None) -> None:
    """A failed live report: what happened, when to retry if known, and what else to do."""
    show = st.warning if notice.severity == "warning" else st.error
    icon = ":material/hourglass_top:" if notice.kind in ("daily_quota", "rate_limit") else None
    lines = [f"**{notice.title}**", notice.body]
    lines += [t for t in (notice.retry_text, notice.reset_text, notice.local_reset_text) if t]
    show("\n\n".join(lines), icon=icon or ":material/error:")
    if notice.caveat:
        st.caption(f"{notice.caveat} [Gemini rate limits]({access.RATE_LIMITS_URL})")
    _alternatives(hosted, on_switch, mode)


def personal_key_panel(*, has_key: bool, problems: list[str], form_nonce: int, on_remove):
    """The personal-key field, its instructions and disclosure, or the key's status.

    Returns the raw text submitted this run, or ``None``. The field is a password input in
    a form that clears itself on submit, so the value is not kept in the widget's state;
    the caller validates it and holds it as an ``access.PersonalKey``.
    """
    st.markdown(access.PERSONAL_INTRO)
    if problems:
        st.warning(access.PERSONAL_NOT_READY, icon=":material/key_off:")
        for problem in problems:
            st.caption(problem)
        return None
    if has_key:
        c1, c2 = st.columns([3, 1], vertical_alignment="center")
        c1.success(
            "A personal API key is set for this browser session. Reports below use it, and "
            "only it.",
            icon=":material/key:",
        )
        c2.button(
            "Remove key",
            icon=":material/key_off:",
            on_click=on_remove,
            key="remove_personal_key",
            help="Forget the key in this session now. It is not stored anywhere else.",
        )
        st.caption(
            f"[Google's Gemini API terms]({access.GEMINI_TERMS_URL}) · "
            f"[What this app sends, and to whom]({access.DATA_PRIVACY_URL})"
        )
        with st.expander("Use a different key", icon=":material/swap_horiz:"):
            st.caption(
                "The current key, and any daily-quota pause that came with it, is forgotten "
                "when the new one is accepted. The shared key is not affected."
            )
            return _key_form(form_nonce, "Replace the key")
    with st.expander("How to get a key in Google AI Studio", icon=":material/help:"):
        st.markdown(access.PERSONAL_KEY_STEPS)
    st.info(access.PERSONAL_DISCLOSURE, icon=":material/shield:")
    st.caption(
        f"[Google's Gemini API terms]({access.GEMINI_TERMS_URL}) · "
        f"[What this app sends, and to whom]({access.DATA_PRIVACY_URL})"
    )
    return _key_form(form_nonce, "Use this key for this session")


def _key_form(form_nonce: int, submit_label: str):
    with st.form(f"personal_key_form_{form_nonce}", clear_on_submit=True):
        value = st.text_input(
            "Your Gemini API key",
            type="password",
            key=f"{access.KEY_WIDGET_PREFIX}{form_nonce}",
            placeholder="Paste your key",
            autocomplete="off",
            help="Masked. Held in this browser session only; remove it at any time.",
        )
        submitted = st.form_submit_button(submit_label, icon=":material/key:", type="primary")
    return value if submitted else None


def local_install_panel() -> None:
    st.markdown(access.LOCAL_INSTALL_INTRO)
    st.markdown("**Offline, no API key** — opens the historical example")
    st.code(access.LOCAL_OFFLINE_COMMANDS, language="bash")
    st.markdown("**Live reports** — your own key, the embedding extras, a literature index")
    st.code(access.LOCAL_LIVE_COMMANDS, language="bash")
    st.caption(access.LOCAL_KEY_NOTE)
    st.markdown(
        f"[Full quickstart on GitHub]({access.QUICKSTART_URL}) · "
        f"[Create a Gemini API key in Google AI Studio]({access.AI_STUDIO_KEY_URL})"
    )

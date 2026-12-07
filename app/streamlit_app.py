"""BioResearch Copilot: Streamlit front end for the literature-grounded research pipeline.

    streamlit run app/streamlit_app.py

Four access modes: a historical example report (offline, no API key), live reports with
the Gemini key configured on the server, a personal-key mode that is shown but not yet
available, and local installation instructions. CellGemma predictions are precomputed;
questions never create new predictions. Deep links:
``?mode=example|live|personal|local`` and ``?tab=Report|Publications|Prediction|Provenance``.
"""

from __future__ import annotations

import copy
import os
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import (  # noqa: E402
    access,
    content,
    resources,
    styles,
    views,
)
from app import view_models as vm  # noqa: E402
from src.models.api_errors import redact  # noqa: E402
from src.models.llm import LLMError  # noqa: E402
from src.pipelines.perturbation import MYC_K562_CONTEXT  # noqa: E402
from src.pipelines.research_pipeline import PipelineConfig, run_research  # noqa: E402

EXAMPLE, LIVE, PERSONAL, LOCAL = access.EXAMPLE, access.LIVE, access.PERSONAL, access.LOCAL
HOSTED = access.is_hosted(os.environ)
TABS = ["Report", "Publications", "Prediction", "Provenance"]
DEFAULT_QUESTION = content.SUGGESTED_QUESTIONS[0][1]

st.set_page_config(
    page_title=f"{content.PRODUCT_NAME} — {content.TAGLINE}",
    page_icon=":material/biotech:",
    layout="wide",
)
styles.apply()
state = st.session_state
state.setdefault("reports", {})  # request key -> ResearchReport, for this browser session
state.setdefault("current", None)
state.setdefault("generation_count", 0)  # LLM pipeline runs started in this session
state.setdefault("question_text", DEFAULT_QUESTION)
state.setdefault("question_nonce", 0)  # bumped to re-seed the input with a suggestion
state.setdefault("show_intro", True)
state.setdefault("failures", {})  # request key -> (ApiFailure | None, allowlisted message)
state.setdefault("pauses", {})  # quota scope -> access.Pause, this session only

params = st.query_params


def use_suggestion(question: str) -> None:
    """Put a suggested question in the input. Never calls Gemini.

    A form widget keeps its own value once created, so the key is re-seeded to make
    the box show the suggestion.
    """
    state.question_text = question
    state.question_nonce += 1


def open_example() -> None:
    state.mode = EXAMPLE


def browser_timezone() -> str | None:
    try:
        return st.context.timezone
    except Exception:  # older Streamlit, or no browser (tests)
        return None


# ----------------------------------------------------------------------------- sidebar
with st.sidebar:
    st.markdown(f"### {content.PRODUCT_NAME}")
    st.caption(content.TAGLINE)
    mode = st.radio(
        "Mode",
        access.MODE_IDS,
        index=access.MODE_IDS.index(access.mode_from_param(params.get("mode"))),
        format_func=lambda m: access.mode_label(m, HOSTED),
        key="mode",
        help="The example needs no API key, network or model download. Personal API keys "
        "are not available yet.",
    )
    status = resources.live_status()
    st.divider()
    st.markdown("**Live setup**")
    st.caption(f"LLM: {status.provider} · `{status.model}`")
    if status.provider == "gemini":
        st.caption(f"API key: {'detected' if status.key_present else 'not found'}")
    st.caption(
        f"Index: {status.index_size} papers · `{status.index_model or 'none'}`"
        if status.index_present
        else "Index: not found"
    )
    with st.expander("Advanced settings", icon=":material/tune:"):
        st.caption("Defaults suit most questions. These apply to live reports only.")
        k = st.slider(
            "Abstracts given to the LLM",
            4,
            20,
            12,
            key="k",
            disabled=mode != LIVE,
            help="How many of the highest-ranked papers are put in the prompt.",
        )
        fetch = st.toggle(
            "Search Europe PMC for new papers",
            value=True,
            key="fetch",
            disabled=mode != LIVE,
            help="Off: only papers already in the local index are considered.",
        )
        save = st.toggle(
            "Save new papers to the shared index",
            value=False,
            key="save",
            disabled=mode != LIVE or not fetch,
            help="Off: new papers are used for this report only and the index on disk is "
            "unchanged.",
        )
    if state.reports and st.button(
        "Clear generated reports", icon=":material/delete:", key="clear_reports"
    ):
        state.reports.clear()
        state.current = None
        st.rerun()

# ----------------------------------------------------------------------------- header
predictions, provenance = resources.prediction()
views.header()

report = state.reports.get(state.current) if state.current else None
showing_report = (report is not None and mode == LIVE) or mode == EXAMPLE
# The personal-key and install modes put their own panel first: the page has to change
# visibly when one is picked, not below a screen of onboarding.
focused = mode in (PERSONAL, LOCAL)
if focused:
    st.subheader(access.mode_label(mode, HOSTED))
    if mode == PERSONAL:
        views.personal_key_panel(HOSTED, open_example)
    else:
        views.local_install_panel()
    st.divider()
elif not showing_report or state.show_intro:
    views.intro()
    views.mode_cards(HOSTED)
views.how_it_works(expanded=not showing_report and not focused)
views.prediction_banner(MYC_K562_CONTEXT, provenance)


def generate(question: str, settings: dict, key: str, scope: str) -> None:
    """Run the existing pipeline once and keep the report in the session."""
    try:
        # Per request, so a failure recorded here belongs to this session only.
        llm = access.FailureRecorder(resources.provider(status.provider, status.model))
        handle = resources.index(str(status.index_path))
        emb = resources.embedder(handle.store.model_id)
    except (LLMError, ValueError) as e:
        st.error(f"Live mode is not available: {e}")
        return
    except Exception as e:  # missing optional packages, model access, corrupt index
        st.error(f"Could not load the live resources ({type(e).__name__}): {redact(e, 300)}")
        return

    state.generation_count += 1
    with st.status("Generating report…", expanded=True) as box:

        def progress(stage: str) -> None:
            label = vm.STAGE_LABELS.get(stage, stage)
            box.update(label=label)
            box.write(label)

        try:
            with handle.lock:
                # Without "save", work on a copy so the cached index stays as on disk.
                store = handle.store if settings["save"] else copy.deepcopy(handle.store)
                report = run_research(
                    question,
                    predictions=predictions,
                    provenance=provenance,
                    context=MYC_K562_CONTEXT,
                    store=store,
                    embedder=emb,
                    provider=llm,
                    config=PipelineConfig(k=settings["k"], fetch=settings["fetch"]),
                    progress=progress,
                )
                if settings["save"] and report.retrieval.added_to_index:
                    store.save(handle.path)
        except Exception as e:  # the pipeline handles API errors itself; this is a backstop
            box.update(label="Report generation failed", state="error")
            st.error(f"Unexpected error ({type(e).__name__}): {redact(e, 300)}")
            return
        ok = report.status in ("complete", "insufficient_evidence")
        box.update(
            label=f"Report ready: {report.status.replace('_', ' ')}",
            state="complete" if ok else "error",
            expanded=False,
        )
    state.reports[key] = report
    state.current = key
    state.show_intro = False
    if report.status == "llm_error":
        state.failures[key] = (llm.failure, llm.error_message)
        pause = access.pause_for(llm.failure, key)
        if pause is not None:  # established daily exhaustion only
            state.pauses[scope] = pause
            st.rerun()  # redraw with Generate paused; the report is kept, nothing is re-sent


# ----------------------------------------------------------------------------- body
extra_md = ""
if mode == EXAMPLE:
    example = resources.example()
    views.example_banner(example)
    st.text_area("Research question (as recorded)", example.report.question, disabled=True)
    report = example.report
    extra_md = (
        f"> {example.title}. {example.description}\n>\n"
        + "\n".join(f"> Annotation ({a.date}): {a.text}" for a in example.annotations)
        + "\n\n"
    )
elif focused:
    report = None  # their panel is drawn above; no report tabs in these modes
else:
    # Re-evaluated on every run: the pause covers this mode's quota scope only and ends at
    # the scheduled reset. Other modes, existing reports and downloads stay available.
    scope = access.scope_for(mode)
    pause = access.active_pause(state.pauses, scope)
    paused = pause is not None
    for problem in status.problems:
        st.warning(problem, icon=":material/key_off:")
    if paused and state.current != pause.key:
        notice = access.quota_notice(pause.failure, hosted=HOSTED, browser_tz=browser_timezone())
        views.failure_panel(notice, HOSTED, open_example)
    st.markdown("**Suggested questions**")
    st.caption("These fill in the box below. Nothing is sent until you press Generate report.")
    cols = st.columns(len(content.SUGGESTED_QUESTIONS))
    for col, (label, text) in zip(cols, content.SUGGESTED_QUESTIONS, strict=True):
        col.button(
            label,
            key=f"suggest_{label}",
            on_click=use_suggestion,
            args=(text,),
            width="stretch",
            disabled=not status.ready or paused,
        )
    with st.form("question"):
        question = st.text_area(
            "Research question",
            value=state.question_text,
            key=f"question_input_{state.question_nonce}",
            height=100,
        )
        c1, c2 = st.columns([1, 1])
        submitted = c1.form_submit_button(
            "Generate report", type="primary", disabled=not status.ready or paused
        )
        regenerate = c2.checkbox(
            "Regenerate even if this question was already answered", key="regenerate"
        )
    settings = {"k": k, "fetch": fetch, "save": save, "model": status.model}
    if submitted and question.strip():
        key = vm.request_key(question, settings)
        if key in state.reports and not regenerate:
            state.current = key
            st.toast("Showing the report already generated for this question and settings.")
        else:
            generate(question.strip(), settings, key, scope)
    elif submitted:
        st.warning("Enter a research question first.")
    report = state.reports.get(state.current) if state.current else None
    if report is None and status.ready and not paused:
        st.caption("Ask a question to generate a report. Each report makes one Gemini request.")
    if report is not None and report.status == "llm_error" and state.current in state.failures:
        failure, message = state.failures[state.current]
        notice = access.quota_notice(
            failure, hosted=HOSTED, browser_tz=browser_timezone(), message=message
        )
        views.failure_panel(notice, HOSTED, open_example)

if report is not None:
    default_tab = params.get("tab") if params.get("tab") in TABS else "Report"
    t_report, t_pubs, t_pred, t_prov = st.tabs(TABS, default=default_tab)
    with t_report:
        views.report_tab(report, extra_md)
    with t_pubs:
        views.publications_tab(report)
    with t_pred:
        if not vm.same_tokens(report.model_predictions, predictions):
            st.warning("This report's tokens differ from the committed prediction files.")
        views.prediction_tab(predictions)
    with t_prov:
        views.provenance_tab(report)

views.about()

"""BioResearch Copilot: Streamlit front end for the literature-grounded research pipeline.

    streamlit run app/streamlit_app.py

Four access modes: a historical example report (offline, no API key), live reports with
the Gemini key configured on the server, live reports with a visitor's own key held for
their browser session only, and local installation instructions. CellGemma predictions
are precomputed; questions never create new predictions. Deep links:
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
GENERATING = (LIVE, PERSONAL)  # the modes that call Gemini, each with its own quota scope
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
state.setdefault("current", {})  # generation mode -> request key of the report on show
state.setdefault("generation_count", 0)  # LLM pipeline runs started in this session
state.setdefault("question_text", DEFAULT_QUESTION)
state.setdefault("question_nonce", 0)  # bumped to re-seed the input with a suggestion
state.setdefault("show_intro", True)
state.setdefault("failures", {})  # request key -> (ApiFailure | None, allowlisted message)
# The visitor's own key: an access.PersonalKey, in this session's memory and nowhere else.
state.setdefault("personal_key", None)
state.setdefault("key_nonce", 0)  # bumped to give the key form a fresh, empty widget
state.setdefault("pauses", {})  # quota scope -> access.Pause, this session only

params = st.query_params


def use_suggestion(question: str) -> None:
    """Put a suggested question in the input. Never calls Gemini.

    A form widget keeps its own value once created, so the key is re-seeded to make
    the box show the suggestion.
    """
    state.question_text = question
    state.question_nonce += 1


def switch_mode(mode_id: str) -> None:
    state.mode = mode_id


def forget_personal_key() -> None:
    """Drop the key from the session: the application reference, any key-field widget state,
    and the personal quota pause (it belonged to that key's project). The shared key's pause
    is untouched."""
    state.personal_key = None
    for name in [k for k in state if str(k).startswith(access.KEY_WIDGET_PREFIX)]:
        try:
            del state[name]
        except Exception:  # a widget being drawn this run; the nonce below retires it
            state[name] = ""
    state.pauses.pop(access.PERSONAL_SCOPE, None)
    state.key_nonce += 1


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
        help="The example needs no API key, network or model download. A personal API key "
        "is held for this browser session only.",
    )
    status = resources.live_status()
    st.divider()
    st.markdown("**Live setup**")
    st.caption(f"LLM: {status.provider} · `{status.model}`")
    if status.provider == "gemini":
        st.caption(f"Server API key: {'detected' if status.key_present else 'not found'}")
    st.caption(f"Personal key: {'set for this session' if state.personal_key else 'not set'}")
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
            disabled=mode not in GENERATING,
            help="How many of the highest-ranked papers are put in the prompt.",
        )
        fetch = st.toggle(
            "Search Europe PMC for new papers",
            value=True,
            key="fetch",
            disabled=mode not in GENERATING,
            help="Off: only papers already in the local index are considered.",
        )
        save = st.toggle(
            "Save new papers to the shared index",
            value=False,
            key="save",
            disabled=mode not in GENERATING or not fetch,
            help="Off: new papers are used for this report only and the index on disk is "
            "unchanged.",
        )
    if state.reports and st.button(
        "Clear generated reports", icon=":material/delete:", key="clear_reports"
    ):
        state.reports.clear()
        state.current = {}
        st.rerun()

# ----------------------------------------------------------------------------- header
predictions, provenance = resources.prediction()
views.header()

report = state.reports.get(state.current.get(mode))
showing_report = report is not None or mode == EXAMPLE
# The personal-key and install modes put their own panel first: the page has to change
# visibly when one is picked, not below a screen of onboarding.
focused = mode == LOCAL
if mode in (PERSONAL, LOCAL):
    st.subheader(access.mode_label(mode, HOSTED))
if focused:
    views.local_install_panel()
    st.divider()
elif mode == PERSONAL:
    key_error = state.pop("key_error", None)
    if key_error:
        st.error(key_error, icon=":material/key_off:")
    submitted = views.personal_key_panel(
        has_key=state.personal_key is not None,
        problems=status.personal_problems,
        form_nonce=state.key_nonce,
        on_remove=forget_personal_key,
    )
    if submitted is not None:
        new_key, problem = access.check_key(submitted)
        del submitted  # the raw text is not kept past this point
        if new_key is None:
            state.key_error = problem  # shown once, above a fresh, empty field
            state.key_nonce += 1
        else:
            forget_personal_key()  # a new key is a new project: no inherited pause
            state.personal_key = new_key
        st.rerun()
    st.divider()
elif not showing_report or state.show_intro:
    views.intro()
    views.mode_cards(HOSTED)
views.how_it_works(expanded=not showing_report and mode not in (PERSONAL, LOCAL))
views.prediction_banner(MYC_K562_CONTEXT, provenance)


def generate(question: str, settings: dict, key: str, gen_mode: str) -> None:
    """Run the existing pipeline once and keep the report in the session.

    The live mode uses the shared, process-wide provider. The personal mode builds a
    provider for this one request from the session's key and **closes** it when the
    request ends, on every path; it is never cached and never used for another session or
    another mode. A failed personal request is reported as such: nothing retries it with
    the shared key. Every message built from an exception is redacted, and in the personal
    mode the key's own value is scrubbed as well, whatever its shape.
    """
    personal = gen_mode == PERSONAL
    if personal and state.personal_key is None:
        st.error("Enter your personal API key first.", icon=":material/key_off:")
        return
    secret = state.personal_key.reveal() if personal else None
    opened: list = []  # this call's personal provider, local to this call only
    try:
        report, llm = _run(question, settings, gen_mode, secret, opened)
    finally:
        for provider_ in opened:  # closed on success and on every failure path
            provider_.close()
        opened.clear()
        del secret
    if report is None:
        return
    scope = access.scope_for(gen_mode)
    state.reports[key] = report
    state.current[gen_mode] = key
    state.show_intro = False
    if report.status == "llm_error":
        state.failures[key] = (llm.failure, llm.error_message)
        if personal and llm.failure is not None and llm.failure.kind == "auth":
            forget_personal_key()  # a rejected key is useless; do not keep holding it
            st.rerun()
        pause = access.pause_for(llm.failure, key)
        if pause is not None:  # established daily exhaustion only
            state.pauses[scope] = pause
            st.rerun()  # redraw with Generate paused; the report is kept, nothing is re-sent


def _run(question: str, settings: dict, gen_mode: str, secret: str | None, opened: list):
    """Build the provider and run the pipeline. Returns ``(report, recorder)``; ``(None,
    None)`` after showing an error. A personal provider is appended to ``opened`` the moment
    it exists, so the caller closes it whatever happens next."""
    personal = gen_mode == PERSONAL

    def safe(e: BaseException) -> str:
        return access.scrub(redact(e, 300), secret)

    try:
        if personal:
            inner = resources.personal_provider(status.personal_model, secret)
            opened.append(inner)
        else:
            inner = resources.provider(status.provider, status.model)
        # Per request, so a failure recorded here belongs to this session only.
        llm = access.FailureRecorder(inner, secret)
        del inner
        handle = resources.index(str(status.index_path))
        emb = resources.embedder(handle.store.model_id)
    except (LLMError, ValueError) as e:
        st.error(f"Live mode is not available: {safe(e)}")
        return None, None
    except Exception as e:  # missing optional packages, model access, corrupt index
        st.error(f"Could not load the live resources ({type(e).__name__}): {safe(e)}")
        return None, None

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
                    config=PipelineConfig(
                        k=settings["k"], fetch=settings["fetch"], key_source=settings["key_source"]
                    ),
                    progress=progress,
                )
                if settings["save"] and report.retrieval.added_to_index:
                    store.save(handle.path)
        except Exception as e:  # the pipeline handles API errors itself; this is a backstop
            box.update(label="Report generation failed", state="error")
            st.error(f"Unexpected error ({type(e).__name__}): {safe(e)}")
            return None, None
        llm.forget()
        if report.generation is not None and report.generation.error:
            report.generation.error = access.scrub(report.generation.error, secret)
        ok = report.status in ("complete", "insufficient_evidence")
        box.update(
            label=f"Report ready: {report.status.replace('_', ' ')}",
            state="complete" if ok else "error",
            expanded=False,
        )
    return report, llm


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
    report = None  # its panel is drawn above; no report tabs in this mode
else:
    personal = mode == PERSONAL
    ready = status.personal_ready and state.personal_key is not None if personal else status.ready
    # Re-evaluated on every run: the pause covers this mode's quota scope only and ends at
    # the scheduled reset. Other modes, existing reports and downloads stay available.
    scope = access.scope_for(mode)
    pause = access.active_pause(state.pauses, scope)
    paused = pause is not None
    if not personal:  # the personal panel above already lists what is missing
        for problem in status.problems:
            st.warning(problem, icon=":material/key_off:")
    if paused and state.current.get(mode) != pause.key:
        notice = access.quota_notice(
            pause.failure, hosted=HOSTED, browser_tz=browser_timezone(), personal=personal
        )
        views.failure_panel(notice, HOSTED, switch_mode, mode)
    st.caption(content.DO_NOT_SUBMIT)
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
            disabled=not ready or paused,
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
            "Generate report", type="primary", disabled=not ready or paused
        )
        regenerate = c2.checkbox(
            "Regenerate even if this question was already answered", key="regenerate"
        )
    settings = {
        "k": k,
        "fetch": fetch,
        "save": save,
        "model": status.personal_model if personal else status.model,
        # Which key, never the key: also keeps shared and personal reports apart.
        "key_source": access.key_source(mode, HOSTED),
    }
    if submitted and question.strip():
        key = vm.request_key(question, settings)
        if key in state.reports and not regenerate:
            state.current[mode] = key
            st.toast("Showing the report already generated for this question and settings.")
        else:
            generate(question.strip(), settings, key, mode)
    elif submitted:
        st.warning("Enter a research question first.")
    current = state.current.get(mode)
    report = state.reports.get(current)
    if report is None and ready and not paused:
        st.caption("Ask a question to generate a report. Each report makes one Gemini request.")
    elif personal and state.personal_key is None and status.personal_ready:
        st.caption("Enter your personal API key above to generate a report.")
    if report is not None and report.status == "llm_error" and current in state.failures:
        failure, message = state.failures[current]
        notice = access.quota_notice(
            failure,
            hosted=HOSTED,
            browser_tz=browser_timezone(),
            message=message,
            personal=personal,
        )
        views.failure_panel(notice, HOSTED, switch_mode, mode)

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

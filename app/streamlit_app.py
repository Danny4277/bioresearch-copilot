"""PerturbEvidence: Streamlit front end for the literature-grounded research pipeline.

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
    diagnostics,
    hosting_mode,
    limits,
    resources,
    styles,
    terms,
    views,
)
from app import view_models as vm  # noqa: E402
from src.models.api_errors import redact  # noqa: E402
from src.models.llm import GENERATION_DEADLINE_S, LLMError  # noqa: E402
from src.pipelines import research_pipeline  # noqa: E402
from src.pipelines.prediction_selection import (  # noqa: E402
    REFERENCE_ID,
    PredictionSelectionError,
    available_selections,
)
from src.pipelines.research_pipeline import PipelineConfig, run_research  # noqa: E402

EXAMPLE, LIVE, PERSONAL, LOCAL = access.EXAMPLE, access.LIVE, access.PERSONAL, access.LOCAL
GENERATING = (LIVE, PERSONAL)  # the modes that call Gemini, each with its own quota scope
HOSTED = resources.hosted()  # environment or a top-level Streamlit secret
TABS = ["Report", "Publications", "Prediction", "Provenance"]
DEFAULT_QUESTION = content.SUGGESTED_QUESTIONS[0][1]

st.set_page_config(
    page_title=f"{content.PRODUCT_NAME} — {content.TAGLINE}",
    page_icon=str(Path(__file__).parent / "assets" / "favicon.png"),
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
# Which prediction this session is about: None means the committed reference prediction.
# Only a local install with a registry can change it; the hosted app never reads it.
state.setdefault("prediction_id", None)
state.setdefault("failures", {})  # request key -> (ApiFailure | None, allowlisted message)
# The visitor's own key: an access.PersonalKey, in this session's memory and nowhere else.
state.setdefault("personal_key", None)
state.setdefault("key_nonce", 0)  # bumped to give the key form a fresh, empty widget
# Personal-key daily pause, this session only. The shared key's pause is process-wide
# (limits.SharedPause), because every visitor uses the same shared project.
state.setdefault("pauses", {})
state.setdefault("shared_pause_key", None)  # request key, when this session hit it
state.setdefault("shared_reports_used", 0)  # fresh shared-key generations this session
state.setdefault("served", {})  # request key -> limits.CacheServing, for cached reports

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


secrets = resources.secrets


def shared_off() -> bool:
    """Administrator switch: no fresh shared-key reports. Read on every run and before
    every shared-key attempt, so it acts at once."""
    return limits.switch_on(limits.ENV_DISABLE_SHARED, os.environ, secrets())


def all_off() -> bool:
    """Administrator switch: no fresh reports at all, shared or personal. Read on every run
    and before every attempt with either key. Cached reports and the example still open."""
    return limits.switch_on(limits.ENV_DISABLE_ALL, os.environ, secrets())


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
    resources.started()  # one startup metrics line per process
    status = resources.live_status()
    hosting = resources.hosting()
    CFG = hosting.config
    st.divider()
    st.markdown("**Live setup**")
    st.caption(f"LLM: {status.provider} · `{status.model}`")
    if status.provider == "gemini":
        found = "detected" if status.key_present else "not found"
        if HOSTED:
            st.caption(f"Server API key (shared): {found}")
        else:
            st.caption(f"{access.LOCAL_KEY_SOURCE}: {found}")
    st.caption(f"Personal key: {'set for this session' if state.personal_key else 'not set'}")
    if HOSTED:
        st.caption(
            f"Shared key today: {hosting.budget.remaining} of {CFG.shared_daily_requests} "
            "requests left (this app's budget)"
        )
    if status.runtime:
        st.caption(f"Index: built for each report from Europe PMC · `{status.index_model}`")
    else:
        st.caption(
            f"Index: {status.index_size} papers · `{status.index_model or 'none'}`"
            if status.index_present
            else "Index: not found"
        )
    if resources.diagnostics_enabled():
        with st.expander("Diagnostics (deployment testing)", icon=":material/monitoring:"):
            st.caption(
                "Process figures only: no question, report, key or visitor information. "
                "Shown while BIOCOPILOT_DIAGNOSTICS is on."
            )
            st.json(diagnostics.snapshot(), expanded=True)
            if diagnostics.RECENT:
                st.markdown("**Recent fresh reports (this process)**")
                st.dataframe(list(diagnostics.RECENT), hide_index=True)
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
            disabled=mode not in GENERATING or status.runtime,
            help="Always on here: this app keeps no index between reports."
            if status.runtime
            else "Off: only papers already in the local index are considered.",
        )
        save = st.toggle(
            "Save new papers to the shared index",
            value=False,
            key="save",
            disabled=mode not in GENERATING or not fetch or status.runtime,
            help="Not available here: this app keeps nothing between reports."
            if status.runtime
            else "Off: new papers are used for this report only and the index on disk is "
            "unchanged.",
        )
    if state.reports and st.button(
        "Clear generated reports", icon=":material/delete:", key="clear_reports"
    ):
        state.reports.clear()
        state.served.clear()
        state.current = {}
        st.rerun()

# ----------------------------------------------------------------------------- header
# Which prediction this page is about. The hosted app is fixed to its approved reference
# prediction and shows no selector; a local install may point BIOCOPILOT_REGISTRY at a
# registry of its own artifacts. A selection that fails to load is reported and the page
# stays on the prediction it already had: it never becomes MYC/K562 by default.
REGISTRY_ROOT = None if HOSTED else resources.registry_root()
# Engineering-test state only, and impossible while hosted: lets a synthetic fixture be
# selected so the integration can be shown working on a second prediction. Every such
# prediction is labelled a fixture wherever it appears.
ALLOW_SYNTHETIC = bool(REGISTRY_ROOT) and resources.allow_synthetic_predictions()
_wanted = state.prediction_id if REGISTRY_ROOT else None
# Re-verified on every run, not once per session: an artifact that was valid when it was
# selected and has since been deleted, edited or unregistered must fail here.
selection_error = None
try:
    selection = resources.selection(_wanted, REGISTRY_ROOT, ALLOW_SYNTHETIC)
except PredictionSelectionError as e:
    # No fallback. Falling back to the reference prediction would leave the page working,
    # which is the problem: the visitor asked about one experiment and would be reading
    # another one's heading. The page stops instead, says what failed, and offers the
    # selector so a valid prediction can be chosen.
    selection, selection_error = None, str(e)
predictions = selection.predictions if selection else None
provenance = selection.provenance if selection else None
views.header()

if selection_error is not None:
    # Nothing below this point may run: no report, no tabs, no downloads, no generation.
    st.error(
        f"**{state.prediction_id or 'The selected prediction'}** could not be verified, so "
        f"it is not selected and no report is shown for it.\n\n{selection_error}",
        icon=":material/block:",
    )
    st.caption(
        "Nothing has been substituted for it: a report about another prediction would be "
        "about another experiment. Choose a prediction that verifies to continue."
    )
    # The ordinary selector's widget value is stale now and would reset itself to the first
    # entry, which is the reference prediction: a silent substitution. A separate picker
    # that starts on a placeholder is used instead, and the failed id stays on the page.
    state.pop("prediction_choice", None)
    chosen = views.prediction_recovery_selector(
        available_selections(REGISTRY_ROOT, allow_synthetic=ALLOW_SYNTHETIC),
        state.prediction_id,
    )
    if chosen is not None:
        state.prediction_id = None if chosen == REFERENCE_ID else chosen
        state.current = {}
        state.pop("prediction_recovery", None)
        st.rerun()
    views.about()
    views.terms_of_use()
    st.stop()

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
if REGISTRY_ROOT:
    chosen = views.prediction_selector(
        available_selections(REGISTRY_ROOT, allow_synthetic=ALLOW_SYNTHETIC),
        selection.prediction_id,
        selection.describe(),
    )
    if chosen is not None and chosen != selection.prediction_id:
        # A new prediction is a new subject. Reports already generated keep their own
        # context and stay in the session, but none of them is shown under the new
        # prediction's banner: the current pointer is dropped rather than relabelled.
        state.prediction_id = chosen
        state.current = {}
        state.show_intro = True
        st.rerun()
views.prediction_banner(selection.context, provenance, selection=selection)


def pipeline_config(settings: dict) -> PipelineConfig:
    return PipelineConfig(
        k=settings["k"],
        fetch=settings["fetch"],
        key_source=settings["key_source"],
        max_output_tokens=CFG.max_output_tokens,
        # The reference prediction keeps the released v2 prompt; an imported artifact gets
        # the context-aware variant, which also changes the cache identity.
        prompt_variant=selection.prompt_variant,
    )


def identity_for(question: str, settings: dict) -> limits.CacheIdentity | None:
    """The cache identity of this request, or ``None`` when it may not be cached: only a
    predefined suggested question, with the approved settings, on the hosted shared key."""
    config = pipeline_config(settings)
    # Read the prompt identity off the config's own variant rather than the module default,
    # so a cached report can never be served across prompt versions. The app always runs the
    # released v2 prompt; this keeps that an observation about the config, not an assumption.
    variant = research_pipeline.resolve_prompt_variant(config.prompt_variant)
    return limits.cache_identity(
        question=question,
        settings=settings,
        suggestions=content.SUGGESTED_QUESTIONS,
        provenance=provenance,
        selection=selection,
        prompt_version=variant["version"],
        prompt_sha256=variant["template_sha256"](),
        pipeline_config=config,
        embedding_model=status.index_model,
        index_version=resources.index_version(status.index_path, status.runtime),
        gemini_model=settings["model"],
    )


def serve_cached(identity: limits.CacheIdentity | None, key: str) -> bool:
    """Show a cached report if there is one. No slot, no budget, no session count."""
    hit = hosting.cache.get(identity) if identity is not None else None
    if hit is None:
        return False
    cached, serving = hit
    state.reports[key] = cached
    state.served[key] = serving
    state.current[LIVE] = key
    state.show_intro = False
    return True


def personal_blocker() -> access.Notice | None:
    """The only app limit on a personal key besides the shared concurrency slot."""
    return access.hosting_notice("all_disabled", hosted=HOSTED) if all_off() else None


def shared_blocker() -> access.Notice | None:
    """This app's own limits on the server's key, checked before anything is sent.

    The administrator switches apply everywhere. The daily budget and the per-session
    allowance protect a hosted deployment's shared key; on a local install the key is the
    researcher's own and only their provider's quota applies."""
    if all_off():
        return access.hosting_notice("all_disabled", hosted=HOSTED)
    if shared_off():
        return access.hosting_notice("kill_switch", hosted=HOSTED)
    if not HOSTED:
        return None
    if hosting.budget.remaining <= 0:
        return access.hosting_notice(
            "budget",
            limit=CFG.shared_daily_requests,
            resets_at=hosting.budget.resets_at(),
            browser_tz=browser_timezone(),
        )
    if state.shared_reports_used >= CFG.session_shared_reports:
        return access.hosting_notice("session", limit=CFG.session_shared_reports)
    return None


def shared_pause() -> access.Pause | None:
    failure = hosting.shared_pause.current()
    if failure is None:
        return None
    return access.Pause(until=failure.resets_at, key=state.shared_pause_key, failure=failure)


def generate(
    question: str, settings: dict, key: str, gen_mode: str, use_cache: bool = True
) -> None:
    """Run the existing pipeline once and keep the report in the session.

    Order of checks, none of which sends anything: a cached report for a suggested
    question is served at once (unless ``use_cache`` is False: the visitor asked for a
    fresh report); otherwise this app's limits (administrator switches, budget, session
    allowance) and the process-wide concurrency slot must allow a fresh generation. A
    fresh report asked for in place of a cached one goes through exactly the same limits.
    The slot is released however this function exits.

    The live mode uses the shared, process-wide provider, with a guard that charges the
    daily budget before every outbound attempt, retries included. The personal mode builds a
    provider for this one request from the session's key and **closes** it when the
    request ends, on every path; it is never cached and never used for another session or
    another mode. A failed personal request is reported as such: nothing retries it with
    the shared key. Every message built from an exception is redacted, and in the personal
    mode the key's own value is scrubbed as well, whatever its shape.
    """
    if selection.synthetic:
        # The pipeline refuses this too (SyntheticPredictionError), which is the real
        # enforcement; this is the message a person should see instead of a traceback. A
        # fixture's numbers are invented, so a report about them would cost a Gemini
        # request and a Europe PMC search for an experiment that does not exist.
        st.error(
            "This is a synthetic test fixture, so no report can be generated for it. Its "
            "numbers are invented: there is nothing for Gemini to interpret and nothing "
            "for the literature to agree or disagree with. Select a real prediction to "
            "generate a report.",
            icon=":material/science:",
        )
        return
    if not terms.may_generate(state, HOSTED):  # hosted: TERMS_OF_USE.md accepted first
        st.warning(terms.NOT_ACCEPTED, icon=":material/gavel:")
        return
    personal = gen_mode == PERSONAL
    if personal and state.personal_key is None:
        st.error("Enter your personal API key first.", icon=":material/key_off:")
        return
    identity = None if personal else identity_for(question, settings)
    if use_cache and serve_cached(identity, key):
        return
    blocker = personal_blocker() if personal else shared_blocker()
    if blocker is not None:
        views.failure_panel(blocker, HOSTED, switch_mode, gen_mode)
        return
    with hosting.gate.slot() as got:
        if not got:
            views.failure_panel(
                access.hosting_notice("busy", hosted=HOSTED), HOSTED, switch_mode, gen_mode
            )
            return
        if use_cache and serve_cached(identity, key):  # filled by another visitor meanwhile
            return
        if not personal and HOSTED:  # the per-session allowance is a hosted limit
            state.shared_reports_used += 1
        state.served.pop(key, None)  # a fresh report replaces a cached one on show
        if personal:
            guard = hosting.personal_attempt_guard(all_off)
        else:
            guard = hosting.shared_attempt_guard(shared_off, all_off, count_budget=HOSTED)
        secret = state.personal_key.reveal() if personal else None
        opened: list = []  # this call's personal provider, local to this call only
        try:
            report, llm = _run(question, settings, gen_mode, secret, opened, guard)
        finally:
            for provider_ in opened:  # closed on success and on every failure path
                provider_.close()
            opened.clear()
            del secret
    if report is None:
        return
    state.reports[key] = report
    state.current[gen_mode] = key
    state.show_intro = False
    if identity is not None:
        hosting.cache.put(identity, report)  # refuses anything not clean and complete
    if report.status == "llm_error":
        state.failures[key] = access.FailureRecord(
            llm.failure, llm.error_message, llm.hosting_limit
        )
        if personal and llm.failure is not None and llm.failure.kind == "auth":
            forget_personal_key()  # a rejected key is useless; do not keep holding it
            st.rerun()
        if personal:
            pause = access.pause_for(llm.failure, key)
            if pause is not None:  # established daily exhaustion only
                state.pauses[access.PERSONAL_SCOPE] = pause
                st.rerun()  # redraw with Generate paused; nothing is re-sent
        elif hosting.shared_pause.record(llm.failure):  # every session sees it
            state.shared_pause_key = key
            st.rerun()
        if llm.hosting_limit:
            st.rerun()  # redraw with this app's limit in force
    if (personal_blocker() if personal else shared_blocker()) is not None:
        st.rerun()  # that was the last allowed request: redraw with Generate unavailable


def _run(
    question: str,
    settings: dict,
    gen_mode: str,
    secret: str | None,
    opened: list,
    before_attempt=None,
):
    """Build the provider and run the pipeline. Returns ``(report, recorder)``; ``(None,
    None)`` after showing an error. A personal provider is appended to ``opened`` the moment
    it exists, so the caller closes it whatever happens next."""
    personal = gen_mode == PERSONAL

    def safe(e: BaseException) -> str:
        text = redact(e, 300)
        for value in resources.secret_values():  # the server's own key and HF token
            text = access.scrub(text, value)
        return access.scrub(text, secret)

    try:
        if personal:
            inner = resources.personal_provider(status.personal_model, secret)
            opened.append(inner)
        else:
            inner = resources.provider(status.provider, status.model)
        # Per request, so a failure recorded here belongs to this session only.
        llm = access.FailureRecorder(
            inner, secret, before_attempt, deadline_s=GENERATION_DEADLINE_S
        )
        del inner
        if status.runtime:  # no index on disk: a fresh in-memory one per report, never saved
            handle = None
            emb = resources.embedder(status.index_model)
        else:
            handle = resources.index(str(status.index_path))
            emb = resources.embedder(handle.store.model_id)
    except (LLMError, ValueError) as e:
        st.error(f"Live mode is not available: {safe(e)}")
        return None, None
    except Exception as e:  # missing packages, gated model access, network, memory
        model_id = status.index_model or "the embedding model"
        message = hosting_mode.resource_problem(
            e, model_id, resources.secret_values(), hosted=HOSTED
        )
        st.error(access.scrub(message, secret), icon=":material/cloud_off:")
        return None, None

    state.generation_count += 1
    meter = diagnostics.ReportMeter(
        diagnostics.next_report_no(), settings.get("key_source") or "unknown"
    )
    with st.status("Generating report…", expanded=True) as box:

        def progress(stage: str) -> None:
            label = vm.STAGE_LABELS.get(stage, stage)
            box.update(label=label)
            box.write(label)

        def on_event(kind: str, info: dict) -> None:
            meter.stage("gemini" if kind in ("gemini_request", "generating") else kind)
            label = vm.event_label(kind, info)
            if label:
                box.update(label=label)
                box.write(label)

        requests_sent = [0]

        def count_request() -> None:  # every outbound Gemini attempt, retries included
            requests_sent[0] += 1
            meter.gemini_requests = requests_sent[0]
            on_event("gemini_request", {"request": requests_sent[0]})

        llm.add_before_attempt(count_request)

        try:
            if status.runtime:
                report = run_research(
                    question,
                    predictions=predictions,
                    provenance=provenance,
                    context=selection.context,
                    vocabulary=selection.vocabulary,
                    prediction_limitations=(
                        None if selection.origin == "reference" else selection.limitations
                    ),
                    synthetic=selection.synthetic,
                    store=hosting_mode.runtime_store(emb),
                    embedder=emb,
                    provider=llm,
                    config=pipeline_config(settings),
                    search_fn=hosting_mode.bounded_search(),
                    progress=progress,
                    events=on_event,
                )
            else:
                with handle.lock:
                    # Without "save", work on a copy so the cached index stays as on disk.
                    store = handle.store if settings["save"] else copy.deepcopy(handle.store)
                    report = run_research(
                        question,
                        predictions=predictions,
                        provenance=provenance,
                        context=selection.context,
                        vocabulary=selection.vocabulary,
                        prediction_limitations=(
                            None if selection.origin == "reference" else selection.limitations
                        ),
                        synthetic=selection.synthetic,
                        store=store,
                        embedder=emb,
                        provider=llm,
                        config=pipeline_config(settings),
                        progress=progress,
                        events=on_event,
                    )
                    if settings["save"] and report.retrieval.added_to_index:
                        store.save(handle.path)
        except Exception as e:  # the pipeline handles API errors itself; this is a backstop
            meter.finish("error")
            box.update(label="Report generation failed", state="error")
            st.error(f"Unexpected error ({type(e).__name__}): {safe(e)}")
            return None, None
        meter.finish(report.status)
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


def failure_notice(record: access.FailureRecord, personal: bool) -> access.Notice:
    if record.hosting_limit:
        return access.hosting_notice(
            record.hosting_limit,
            limit=CFG.shared_daily_requests,
            resets_at=hosting.budget.resets_at(),
            browser_tz=browser_timezone(),
            hosted=HOSTED,
        )
    return access.quota_notice(
        record.failure,
        hosted=HOSTED,
        browser_tz=browser_timezone(),
        message=record.message,
        personal=personal,
    )


def _current_failure_is(kind: str, gen_mode: str) -> bool:
    """True when the report on show already explains this hosting limit (no duplicate)."""
    record = state.failures.get(state.current.get(gen_mode))
    return bool(record and record.hosting_limit and f"hosting_{record.hosting_limit}" == kind)


def _offer_cached_reports() -> None:
    """While fresh shared-key reports are unavailable, cached suggested questions still
    open: they make no Gemini request."""
    defaults = {
        **limits.APPROVED_SETTINGS,
        "model": status.model,
        "key_source": access.key_source(LIVE, HOSTED),
    }
    available = []
    for label, text in content.SUGGESTED_QUESTIONS:
        identity = identity_for(text, defaults)
        if identity is not None and hosting.cache.contains(identity):
            available.append((label, text, identity))
    if not available:
        return
    st.markdown("**Cached reports you can still open**")
    st.caption("Generated earlier for the suggested questions; opening one sends nothing.")
    for label, text, identity in available:
        if st.button(f"Open cached report: {label}", key=f"cached_{label}"):
            if serve_cached(identity, vm.request_key(text, defaults, selection.cache_digest())):
                st.rerun()


# ----------------------------------------------------------------------------- body
extra_md = ""
if mode == EXAMPLE and selection.origin != "reference":
    # The historical example is a real report about the reference prediction. Showing it
    # under another prediction's banner would put one experiment's report beside another
    # experiment's heading, which is the relabelling this phase exists to prevent. It is
    # not re-captioned and not hidden from history: it is simply not this prediction's.
    report = None
    st.info(
        "The offline historical example is a recorded report about the reference "
        f"prediction. It is not shown while **{selection.label}** is selected; switch back "
        "to the reference prediction to read it.",
        icon=":material/history:",
    )
elif mode == EXAMPLE:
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
    # Re-evaluated on every run: a Gemini daily pause covers this mode's quota scope only
    # and ends at the scheduled reset — per session for a personal key, process-wide for the
    # shared one. This app's own limits apply to the shared key only. Other modes, existing
    # reports, cached reports and downloads stay available.
    if personal:
        pause = access.active_pause(state.pauses, access.PERSONAL_SCOPE)
    else:
        pause = shared_pause()
    paused = pause is not None
    if paused:
        blocker = None
    else:
        blocker = personal_blocker() if personal else shared_blocker()
    if not personal:  # the personal panel above already lists what is missing
        for problem in status.problems:
            st.warning(problem, icon=":material/key_off:")
    # Shown unless the report on screen is the very failure that caused it (its own panel
    # already explains it). Another session's pause has no key here, so it always shows.
    if paused and (pause.key is None or state.current.get(mode) != pause.key):
        notice = access.quota_notice(
            pause.failure, hosted=HOSTED, browser_tz=browser_timezone(), personal=personal
        )
        views.failure_panel(notice, HOSTED, switch_mode, mode)
    elif blocker is not None and not _current_failure_is(blocker.kind, mode):
        views.failure_panel(blocker, HOSTED, switch_mode, mode)
    if not personal and (paused or blocker is not None):
        _offer_cached_reports()
    blocked = paused or blocker is not None
    if terms.required(HOSTED) and ready and not blocked:
        views.terms_acceptance(state)
    if not HOSTED and not personal:
        st.info(access.LOCAL_USAGE_NOTE, icon=":material/account_balance_wallet:")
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
            disabled=not ready or blocked,
        )
    with st.form("question"):
        question = st.text_area(
            "Research question",
            value=state.question_text,
            key=f"question_input_{state.question_nonce}",
            height=100,
            max_chars=CFG.max_question_chars,
        )
        c1, c2 = st.columns([1, 1])
        submitted = c1.form_submit_button(
            "Generate report", type="primary", disabled=not ready or blocked
        )
        regenerate = c2.checkbox(
            "Generate a fresh report",
            key="regenerate",
            help="Skip any report already shown in this session or cached for a suggested "
            "question. A fresh report counts against the same limits as any other.",
        )
    # Enforced on the server: whatever the widgets or session state say, k stays in range
    # and, on the hosted app, search stays on and index saving off.
    # Runtime retrieval (hosted, or local by choice) also forces search on and saving off.
    settings = hosting_mode.enforce_settings(
        {"k": k, "fetch": fetch, "save": save}, HOSTED or status.runtime
    )
    settings = {
        **settings,
        "model": status.personal_model if personal else status.model,
        # Which key, never the key: also keeps shared and personal reports apart.
        "key_source": access.key_source(mode, HOSTED),
    }
    if submitted and len(question.strip()) > CFG.max_question_chars:
        # Rejected before any cache lookup, slot or API call.
        views.failure_panel(
            access.hosting_notice("too_long", limit=CFG.max_question_chars),
            HOSTED,
            switch_mode,
            mode,
        )
    elif submitted and question.strip():
        # The prediction digest is part of the key: two experiments that share a question
        # and settings must not share a session slot, a failure record or a served marker.
        key = vm.request_key(question, settings, selection.cache_digest())
        if key in state.reports and not regenerate:
            state.current[mode] = key
            st.toast("Showing the report already generated for this question and settings.")
        else:
            generate(question.strip(), settings, key, mode, use_cache=not regenerate)
    elif submitted:
        st.warning("Enter a research question first.")
    current = state.current.get(mode)
    report = state.reports.get(current)
    if report is None and ready and not blocked:
        st.caption("Ask a question to generate a report. Each report makes one Gemini request.")
        if HOSTED:
            st.caption(
                "On this hosted app a new report takes several minutes: about a hundred "
                "abstracts are searched for on Europe PMC and embedded on a shared CPU, "
                "Gemini then writes the report, and the first report after the app wakes "
                "also downloads the embedding model. How long it takes depends on Europe "
                "PMC and Gemini being available; if a literature search fails, the report "
                "says so. Cached suggested questions open at once."
            )
        elif status.runtime:
            st.caption(
                "A new report takes a few minutes: up to about a hundred abstracts are "
                "searched for on Europe PMC and embedded with EmbeddingGemma on this "
                "computer, then Gemini writes the report. The first report also downloads "
                "the embedding model. Times and paper counts vary with Europe PMC and Gemini."
            )
    elif personal and state.personal_key is None and status.personal_ready:
        st.caption("Enter your personal API key above to generate a report.")
    if report is not None and report.status == "llm_error" and current in state.failures:
        views.failure_panel(
            failure_notice(state.failures[current], personal), HOSTED, switch_mode, mode
        )

if report is not None:
    default_tab = params.get("tab") if params.get("tab") in TABS else "Report"
    t_report, t_pubs, t_pred, t_prov = st.tabs(TABS, default=default_tab)
    with t_report:
        views.report_tab(report, extra_md, served=state.served.get(state.current.get(mode)))
    with t_pubs:
        views.publications_tab(report)
    with t_pred:
        # The report, this tab, the provenance tab and the downloads all describe the same
        # prediction: the session key carries the prediction digest, so a report generated
        # for another prediction cannot be the current one here. This stays as a last check
        # against the files on disk having changed under a report already in the session.
        if not vm.same_tokens(report.model_predictions, predictions):
            st.warning(
                "This report's tokens differ from the prediction currently selected. The "
                "report is shown as generated; the tab below describes the selection."
            )
        views.prediction_tab(predictions, selection)
    with t_prov:
        views.provenance_tab(report)

views.about()
views.terms_of_use()

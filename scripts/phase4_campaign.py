"""A durable request ledger for the live pilot: one campaign, one budget, across restarts.

This exists because the Phase 4 harness got request accounting wrong in three ways, all of
which are fixed here (see ``benchmarks/phase4/corrections.md`` C12-C17):

* **L1.** ``--allow-rerun`` claimed the budget survived a rerun and that output names were
  timestamped. Neither was true: the counter lived in memory and reset every process, and a
  rerun overwrote ``pilot_run.json``. The flag is **removed**. A campaign is now a directory
  with an id, a cumulative cap, and outputs that cannot collide.
* **L2.** Accounting was written once a whole question finished, so a crash between a
  question's two attempts lost everything spent on it. Each attempt is now **reserved before
  the provider is called** and resolved after, each write atomic.
* **L3.** Model identity was checked after the pipeline returned, by which time a retry had
  already gone out. The check now happens on the individual response, inside the wrapper,
  before the retry loop can see it.

The conservative rule throughout: **an attempt whose outcome is unknown counts against the
budget.** A reservation that is never resolved -- because the process died, or the provider
never answered -- stays ``unresolved`` and is counted as spent. Under-counting risks real
money; over-counting costs only a report.

A campaign is never reset or extended by this module. Consuming its budget partially and
then wanting more needs a *new* campaign, which needs its own authorization.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

#: Spent, as far as the budget is concerned. "unresolved" is here on purpose.
SPENT_STATES = ("ok", "error", "unresolved")

#: The only event types a ledger may contain. Anything else fails closed: an unrecognised
#: event previously set an attempt's state to its own name, which put the attempt outside
#: SPENT_STATES and silently uncharged a request that had already been made.
LEDGER_EVENTS = ("reserved", "ok", "error")

#: A reservation is the charge. It may be resolved once, to ok or to error, and to nothing
#: else; an unresolved reservation stays charged.
RESOLUTION_EVENTS = ("ok", "error")

LEDGER_NAME = "ledger.jsonl"
STATE_NAME = "campaign.json"
LOCK_NAME = "campaign.lock"


class CampaignError(RuntimeError):
    """The campaign cannot proceed: budget, lock, authorization or an inconsistent ledger."""


class BudgetExhausted(CampaignError):
    """The cumulative cap is reached. Not recoverable inside this campaign."""


class CampaignLocked(CampaignError):
    """Another process holds this campaign."""


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _atomic_write(path: Path, text: str) -> None:
    """Write via a temporary file in the same directory, then rename.

    ``os.replace`` is atomic on a POSIX filesystem, so a reader never sees a half-written
    state file and an interrupted write cannot corrupt the previous one.
    """
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _append_atomic(path: Path, record: dict) -> None:
    """Append one JSON line and flush it to disk before returning.

    A reservation is only useful if it survives the process dying immediately afterwards, so
    this fsyncs rather than trusting the buffer.
    """
    line = json.dumps(record, sort_keys=True) + "\n"
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line)
        fh.flush()
        os.fsync(fh.fileno())


@dataclass
class Campaign:
    """One authorized batch of provider requests, durable across processes.

    ``root`` holds ``campaign.json`` (the authorization and identity), ``ledger.jsonl`` (one
    line per attempt event) and the run outputs. Nothing here ever deletes or rewrites a
    ledger line.
    """

    root: Path
    campaign_id: str
    cap: int
    mode: str = "live"
    state: dict[str, Any] = field(default_factory=dict)
    _lock_fd: int | None = None

    # ---------------------------------------------------------------- lifecycle

    @classmethod
    def create(
        cls,
        root: Path,
        *,
        campaign_id: str,
        cap: int,
        authorization: str,
        questions: list[str],
        mode: str = "live",
    ) -> Campaign:
        """Start a new campaign. Refuses if one already exists at ``root``.

        ``mode`` is recorded in the state file and is checked on open: a campaign created
        for the mock provider must never be spent by a live run, because its ledger would
        otherwise make a live budget look partly consumed by requests that never happened,
        or worse, make a spent live budget look fresh.
        """
        state_path = root / STATE_NAME
        if state_path.exists():
            existing = json.loads(state_path.read_text(encoding="utf-8"))
            raise CampaignError(
                f"a campaign already exists here: {existing.get('campaign_id')!r}. A new "
                "campaign needs its own directory and its own explicit authorization; this "
                "module never resets or extends one."
            )
        if not campaign_id or not campaign_id.strip():
            raise CampaignError("a campaign needs a non-empty campaign_id")
        if not isinstance(cap, int) or cap <= 0:
            raise CampaignError(f"a campaign needs a positive integer cap, not {cap!r}")
        if not authorization or not authorization.strip():
            raise CampaignError(
                "a campaign needs an explicit authorization string recording who approved it"
            )
        if not questions:
            raise CampaignError("a campaign needs its authorized question list")
        if mode not in ("live", "mock"):
            raise CampaignError(f"mode must be 'live' or 'mock', not {mode!r}")
        root.mkdir(parents=True, exist_ok=True)
        state = {
            "campaign_id": campaign_id,
            "cap": cap,
            "mode": mode,
            "authorization": authorization,
            "questions": questions,
            "created_utc": _utc(),
            "note": (
                "The cap is cumulative across every process that touches this campaign. An "
                "attempt with an unknown outcome counts as spent."
            ),
        }
        _atomic_write(state_path, json.dumps(state, indent=2) + "\n")
        (root / LEDGER_NAME).touch()
        return cls(root=root, campaign_id=campaign_id, cap=cap, mode=mode, state=state)

    @classmethod
    def open(
        cls,
        root: Path,
        *,
        expected_id: str | None = None,
        expected_mode: str | None = None,
        expected_cap: int | None = None,
        expected_questions: list[str] | None = None,
    ) -> Campaign:
        """Open an existing campaign, carrying its already-spent requests forward.

        Every check here fails closed. A campaign whose state or ledger cannot be read, or
        whose recorded identity does not match what the caller expects, stops the run: a
        budget that cannot be read is not a budget, and continuing would risk spending
        money against an unknown total.
        """
        state_path = root / STATE_NAME
        if not state_path.exists():
            raise CampaignError(
                f"no campaign at {root}: a live run needs one created under explicit authorization"
            )
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CampaignError(
                f"campaign state at {state_path} is unreadable ({exc}); refusing to spend "
                "against a budget that cannot be established"
            ) from None
        for key in ("campaign_id", "cap", "authorization", "questions"):
            if key not in state:
                raise CampaignError(
                    f"campaign state at {state_path} has no {key!r}; refusing to run against "
                    "an incomplete campaign record"
                )
        if expected_id is not None and state["campaign_id"] != expected_id:
            raise CampaignError(
                f"campaign id mismatch: {root} holds {state['campaign_id']!r}, not {expected_id!r}"
            )
        mode = state.get("mode", "live")
        if expected_mode is not None and mode != expected_mode:
            raise CampaignError(
                f"campaign {state['campaign_id']!r} at {root} was created for {mode!r} mode, "
                f"not {expected_mode!r}. A mock campaign's ledger must never be spent by a "
                "live run, nor a live campaign's budget by a dry run."
            )
        if expected_cap is not None and int(state["cap"]) != expected_cap:
            raise CampaignError(
                f"campaign {state['campaign_id']!r} records a cap of {state['cap']}, but this "
                f"run is authorized for {expected_cap}. Resolve the discrepancy deliberately."
            )
        if expected_questions is not None and list(state["questions"]) != list(expected_questions):
            raise CampaignError(
                f"campaign {state['campaign_id']!r} authorizes {state['questions']}, but this "
                f"run would ask {list(expected_questions)}. A different question set needs its "
                "own campaign and its own authorization."
            )
        campaign = cls(
            root=root,
            campaign_id=state["campaign_id"],
            cap=int(state["cap"]),
            mode=mode,
            state=state,
        )
        campaign.check_ledger()
        return campaign

    def check_ledger(self) -> None:
        """Fail closed on a missing, unreadable or inconsistent ledger."""
        path = self.ledger_path
        if not path.exists():
            raise CampaignError(
                f"campaign {self.campaign_id} has no {LEDGER_NAME}. The ledger is the only "
                "record of what has been spent; without it the remaining budget is unknown, "
                "so this fails closed rather than assuming nothing was spent."
            )
        try:
            events = self.events()
        except (OSError, json.JSONDecodeError) as exc:
            raise CampaignError(
                f"campaign {self.campaign_id} has an unreadable ledger ({exc}); refusing to "
                "spend against an unknown total"
            ) from None
        # The state machine, enforced explicitly: an attempt is reserved exactly once and
        # resolved at most once, to a known outcome. Every other sequence fails closed.
        state: dict[str, str] = {}
        for event in events:
            if "event" not in event or "attempt_id" not in event:
                raise CampaignError(
                    f"campaign {self.campaign_id} has a malformed ledger entry: {event!r}"
                )
            kind = event["event"]
            attempt_id = event["attempt_id"]
            if not isinstance(kind, str) or not isinstance(attempt_id, str) or not attempt_id:
                raise CampaignError(
                    f"campaign {self.campaign_id} has a malformed ledger entry: {event!r}"
                )
            if kind not in LEDGER_EVENTS:
                raise CampaignError(
                    f"campaign {self.campaign_id} has an unknown ledger event {kind!r} for "
                    f"{attempt_id!r}. Allowed events are {list(LEDGER_EVENTS)}; an "
                    f"unrecognised event could leave a charged request uncounted."
                )
            if event.get("campaign_id") not in (None, self.campaign_id):
                raise CampaignError(
                    f"campaign {self.campaign_id} has a ledger entry belonging to "
                    f"{event['campaign_id']!r}; the ledger has been mixed between campaigns"
                )
            current = state.get(attempt_id)
            if kind == "reserved":
                if current is not None:
                    raise CampaignError(
                        f"campaign {self.campaign_id} reserves {attempt_id!r} twice"
                    )
                state[attempt_id] = "unresolved"
            else:
                if current is None:
                    raise CampaignError(
                        f"campaign {self.campaign_id} resolves {attempt_id!r}, which was "
                        "never reserved; the ledger is inconsistent"
                    )
                if current != "unresolved":
                    raise CampaignError(
                        f"campaign {self.campaign_id} resolves {attempt_id!r} a second time "
                        f"({current!r} then {kind!r}); an attempt is resolved once, and a "
                        f"repeat resolution would misstate what was spent"
                    )
                state[attempt_id] = kind
        if self.spent() > self.cap:
            raise CampaignError(
                f"campaign {self.campaign_id} has {self.spent()} charged attempts against a "
                f"cap of {self.cap}; the cap has already been exceeded"
            )

    # ---------------------------------------------------------------- locking

    def acquire_lock(self) -> None:
        """Take an exclusive lock, so two processes cannot spend the same budget."""
        path = self.root / LOCK_NAME
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            holder = ""
            try:
                holder = path.read_text(encoding="utf-8").strip()
            except OSError:
                pass
            raise CampaignLocked(
                f"campaign {self.campaign_id} is locked by {holder or 'another process'}. "
                f"If that process is gone, inspect {LEDGER_NAME} for unresolved attempts "
                f"and remove {LOCK_NAME} deliberately -- never as a matter of routine, "
                "because an unresolved attempt may already have cost a request."
            ) from None
        os.write(fd, f"pid={os.getpid()} since={_utc()}\n".encode())
        os.fsync(fd)
        self._lock_fd = fd

    def holds_lock(self) -> bool:
        return self._lock_fd is not None

    def require_lock(self, action: str) -> None:
        """Refuse to touch the budget without the exclusive lock."""
        if not self.holds_lock():
            raise CampaignError(
                f"refusing to {action} for campaign {self.campaign_id} without holding the "
                f"exclusive lock. Acquire it in the entry point and hold it for the whole "
                f"run, so two processes cannot spend the same budget."
            )

    def authorized_questions(self) -> list[str]:
        return list(self.state.get("questions", []))

    def release_lock(self) -> None:
        if self._lock_fd is not None:
            os.close(self._lock_fd)
            self._lock_fd = None
        (self.root / LOCK_NAME).unlink(missing_ok=True)

    def __enter__(self) -> Campaign:
        self.acquire_lock()
        return self

    def __exit__(self, *exc: object) -> None:
        self.release_lock()

    # ---------------------------------------------------------------- the ledger

    @property
    def ledger_path(self) -> Path:
        return self.root / LEDGER_NAME

    def events(self) -> list[dict]:
        path = self.ledger_path
        if not path.exists():
            return []
        return [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def attempts(self) -> dict[str, dict]:
        """Attempt id -> its current record, replaying the ledger in order.

        Only the known vocabulary is replayed, and an attempt's state can only ever be one
        of ``SPENT_STATES``, so no ledger content can make a reserved request uncharged.
        """
        attempts: dict[str, dict] = {}
        for event in self.events():
            attempt_id = event["attempt_id"]
            if event["event"] not in LEDGER_EVENTS:
                raise CampaignError(
                    f"campaign {self.campaign_id} has an unknown ledger event "
                    f"{event['event']!r} for {attempt_id!r}; refusing to compute a budget "
                    f"from a vocabulary this code does not understand"
                )
            if event["event"] == "reserved":
                attempts[attempt_id] = {
                    "attempt_id": attempt_id,
                    "question_id": event.get("question_id"),
                    "reserved_utc": event["utc"],
                    "state": "unresolved",
                }
            elif attempt_id in attempts:
                attempts[attempt_id].update(
                    {k: v for k, v in event.items() if k not in ("event", "attempt_id")}
                )
                attempts[attempt_id]["state"] = event["event"]
        return attempts

    def spent(self) -> int:
        """Requests already charged, including attempts whose outcome is unknown.

        Counted from reservations, not from outcomes. A reservation is written before the
        provider is called and is the charge itself, so once it exists nothing downstream
        can reduce the total -- which is the one direction this accounting must never fail
        in. ``attempts`` additionally guarantees every state is in ``SPENT_STATES``.
        """
        attempts = self.attempts()
        charged = sum(1 for a in attempts.values() if a["state"] in SPENT_STATES)
        if charged != len(attempts):
            raise CampaignError(
                f"campaign {self.campaign_id}: {len(attempts) - charged} reserved "
                f"attempt(s) are in no charged state; refusing to undercount a request "
                f"that was already made"
            )
        return charged

    def remaining(self) -> int:
        return max(0, self.cap - self.spent())

    def unresolved(self) -> list[dict]:
        return [a for a in self.attempts().values() if a["state"] == "unresolved"]

    # ---------------------------------------------------------------- spending

    def reserve(self, *, question_id: str, attempt: int, note: str = "") -> str:
        """Charge a request and record it **before** the provider is called.

        Returns the attempt id. If the process dies now, the attempt stays unresolved and
        stays charged, which is the conservative reading.

        The lock must be held: without it two processes could each read the same spent
        total and both pass the cap check, which is exactly the budget the lock protects.
        """
        self.require_lock("reserve a request")
        if question_id not in self.authorized_questions():
            raise CampaignError(
                f"question {question_id!r} is not authorized by campaign {self.campaign_id}, "
                f"which covers {self.authorized_questions()}. Asking anything else needs its "
                "own campaign and its own authorization."
            )
        spent = self.spent()
        if spent >= self.cap:
            raise BudgetExhausted(
                f"campaign {self.campaign_id} has spent {spent} of {self.cap} requests "
                "(unresolved attempts included). A further request needs a new campaign "
                "and its own authorization."
            )
        attempt_id = f"{question_id}-a{attempt}-{spent + 1:02d}"
        _append_atomic(
            self.ledger_path,
            {
                "event": "reserved",
                "attempt_id": attempt_id,
                "campaign_id": self.campaign_id,
                "question_id": question_id,
                "attempt": attempt,
                "utc": _utc(),
                "pid": os.getpid(),
                "note": note,
            },
        )
        return attempt_id

    def resolve(
        self,
        attempt_id: str,
        *,
        outcome: str,
        returned_model: str | None = None,
        usage: dict[str, int] | None = None,
        seconds: float | None = None,
        failure: str | None = None,
    ) -> None:
        """Record what became of a reserved attempt. ``outcome`` is ``ok`` or ``error``."""
        self.require_lock("resolve an attempt")
        if outcome not in RESOLUTION_EVENTS:
            raise ValueError(f"outcome must be one of {list(RESOLUTION_EVENTS)}, not {outcome!r}")
        existing = self.attempts().get(attempt_id)
        if existing is None:
            raise CampaignError(
                f"cannot resolve {attempt_id!r}: it was never reserved in campaign "
                f"{self.campaign_id}"
            )
        if existing["state"] != "unresolved":
            raise CampaignError(
                f"cannot resolve {attempt_id!r} again: it is already {existing['state']!r}. "
                "An attempt is resolved once; resolving twice would misstate what was spent."
            )
        if failure is not None:
            failure = sanitize_text(failure, limit=400)
        _append_atomic(
            self.ledger_path,
            {
                "event": outcome,
                "attempt_id": attempt_id,
                "campaign_id": self.campaign_id,
                "utc": _utc(),
                "returned_model": returned_model,
                # Usage is kept even for a failure: a failed call can still cost tokens.
                "usage": usage or {},
                "seconds": seconds,
                "failure": failure,
            },
        )

    # ---------------------------------------------------------------- outputs

    def output_path(self, name: str) -> Path:
        """A path inside this campaign that cannot overwrite an existing file."""
        base = self.root / "runs"
        base.mkdir(parents=True, exist_ok=True)
        stem, _, suffix = name.rpartition(".")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        candidate = base / f"{stem}_{stamp}.{suffix}"
        index = 1
        while candidate.exists():
            candidate = base / f"{stem}_{stamp}_{index}.{suffix}"
            index += 1
        return candidate

    def token_totals(self) -> dict[str, int]:
        """Token usage across every attempt that reported any, failures included."""
        totals: dict[str, int] = {}
        for attempt in self.attempts().values():
            for key, value in (attempt.get("usage") or {}).items():
                if isinstance(value, int):
                    totals[key] = totals.get(key, 0) + value
        return totals

    def summary(self) -> dict:
        attempts = self.attempts()
        by_state: dict[str, int] = {}
        for attempt in attempts.values():
            by_state[attempt["state"]] = by_state.get(attempt["state"], 0) + 1
        return {
            "campaign_id": self.campaign_id,
            "cap": self.cap,
            "spent": self.spent(),
            "remaining": self.remaining(),
            "attempts_by_state": by_state,
            "unresolved_attempt_ids": [a["attempt_id"] for a in self.unresolved()],
            "token_usage_total": self.token_totals(),
            "counting_rule": (
                "ok, error and unresolved all count against the cap. An attempt whose "
                "outcome is unknown is charged, because under-counting risks real spending."
            ),
        }


#: Anything that looks like a credential in a provider failure. A key reaching the ledger
#: would be committed with it, so the message is redacted before it is ever persisted.
_SECRET_RE = re.compile(
    r"(AIza[0-9A-Za-z_\-]{10,}|sk-[0-9A-Za-z_\-]{10,}|ya29\.[0-9A-Za-z_\-]{10,}"
    r"|Bearer\s+[0-9A-Za-z._\-]{10,}"
    r"|(?i:api[_-]?key|access[_-]?token|authorization)[\"\'\s:=]+[0-9A-Za-z._\-]{8,})"
)
#: A long opaque run of characters is redacted too, since a key need not match a known shape.
_OPAQUE_RE = re.compile(r"\b[0-9A-Za-z_\-]{32,}\b")

#: Hex digest lengths that must survive sanitization. These artifacts exist to record
#: reproducibility -- prompt hashes, corpus manifest hashes, commit ids -- and redacting
#: them would destroy the evidence the files are for. A pure-hex run of exactly a digest
#: length is treated as a digest; anything else long and opaque is still redacted.
_DIGEST_LENGTHS = frozenset({32, 40, 56, 64, 96, 128})
_HEX_RE = re.compile(r"\A[0-9a-f]+\Z", re.IGNORECASE)


def _is_digest(text: str) -> bool:
    return len(text) in _DIGEST_LENGTHS and bool(_HEX_RE.match(text))


def _redact_opaque(match: re.Match[str]) -> str:
    token = match.group(0)
    return token if _is_digest(token) else "[redacted]"


def sanitize_text(text: str, *, limit: int | None = None) -> str:
    """Redact anything credential-shaped from a string bound for a persisted artifact.

    Applied at every persistence boundary rather than only where a failure is first seen:
    a provider error travels through run summaries, report artifacts and diagnostic output
    as well as the ledger, and sanitizing only the first of those is what left a key able to
    reach a committed file.
    """
    text = _SECRET_RE.sub("[redacted]", text)
    text = _OPAQUE_RE.sub(_redact_opaque, text)
    if limit is not None and len(text) > limit:
        text = text[:limit] + "...[truncated]"
    return text


def sanitize_tree(value):
    """Sanitize every string in a nested structure, in place of trusting each writer.

    Used as a final pass over an artifact immediately before it is serialized, so a new
    field added later is covered without anyone remembering to sanitize it.
    """
    if isinstance(value, str):
        return sanitize_text(value)
    if isinstance(value, dict):
        return {k: sanitize_tree(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitize_tree(v) for v in value]
    return value


def sanitize_failure(exc: BaseException, *, limit: int = 400) -> str:
    """A failure description safe to persist: type, message, no credentials."""
    return sanitize_text(f"{type(exc).__name__}: {exc}", limit=limit)


class LedgeredProvider:
    """Wraps a provider so every call is reserved, resolved and identity-checked.

    The model identity check happens **here**, on the individual response, which is the
    point of L3: ``run_research`` retries invalid structured output internally, so a check
    made after it returns is made after the retry has already been sent. Raising from the
    wrapper means a malformed response from the wrong model cannot cause a second request.
    """

    def __init__(self, inner, campaign: Campaign, *, expected_model: str, clock=time.monotonic):
        self._inner = inner
        self.campaign = campaign
        self.expected_model = expected_model
        self._clock = clock
        self.question_id: str | None = None
        self.attempt = 0

    @property
    def name(self):
        return self._inner.name

    @property
    def model_id(self):
        return self._inner.model_id

    def begin_question(self, question_id: str) -> None:
        self.question_id = question_id
        self.attempt = 0

    def generate_json(self, **kwargs):
        if self.question_id is None:
            raise CampaignError(
                "refusing to call the provider before begin_question: every attempt must be "
                "attributable to an authorized question, retries included, or the ledger "
                "cannot say what a request was spent on."
            )
        if self.campaign.unresolved():
            raise CampaignError(
                "refusing to call the provider: the ledger has unresolved attempts "
                f"({', '.join(a['attempt_id'] for a in self.campaign.unresolved())}). "
                "Resolve or accept them deliberately first -- each is already charged."
            )
        self.attempt += 1
        attempt_id = self.campaign.reserve(question_id=self.question_id, attempt=self.attempt)
        started = self._clock()
        try:
            response = self._inner.generate_json(**kwargs)
        except Exception as exc:
            self.campaign.resolve(
                attempt_id,
                outcome="error",
                seconds=round(self._clock() - started, 3),
                failure=sanitize_failure(exc),
            )
            raise
        returned = getattr(response, "model_version", None)
        self.campaign.resolve(
            attempt_id,
            outcome="ok",
            returned_model=returned,
            usage=getattr(response, "usage", None) or {},
            seconds=round(self._clock() - started, 3),
        )
        # Checked on this response, before it can reach the retry loop.
        if returned is None:
            raise CampaignError(
                f"{attempt_id}: the response carried no model identity. Treating this as "
                "unresolved rather than assuming the requested model answered."
            )
        if returned != self.expected_model:
            raise CampaignError(
                f"{attempt_id}: the response came from {returned!r}, not the requested "
                f"{self.expected_model!r}. Stopping before any further request."
            )
        return response

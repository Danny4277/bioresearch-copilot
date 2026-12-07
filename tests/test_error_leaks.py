"""No raw API body, credential or sensitive error detail reaches anything a user sees.

A Gemini error is raised with a body full of canaries — a key-shaped string, a bearer
token, a project number, an email address and a unique upstream phrase — in the message,
the ErrorInfo metadata, the QuotaFailure violations and the exception's own text. The
whole pipeline then runs, both exports are rendered, and every surface is searched: the
report object, the JSON export, the Markdown export, the provenance block, captured log
records at DEBUG, and stdout/stderr. Offline, with the mock-free GeminiProvider over a fake
client.
"""

import logging
from types import SimpleNamespace

import pytest

from src.models.llm import GeminiProvider
from src.pipelines.render import render_markdown
from tests.test_llm import FakeModels
from tests.test_research_pipeline import _run

CANARIES = (
    "AIzaSyCANARYCANARYCANARYCANARYCANARY0",
    "ya29.CANARYTOKENCANARYTOKEN",
    "projects/987654321098",
    "canary.person@example.com",
    "CANARY-UPSTREAM-PHRASE",
)


class LeakyAPIError(Exception):
    def __init__(self, code, kind):
        message = (
            "CANARY-UPSTREAM-PHRASE: key AIzaSyCANARYCANARYCANARYCANARYCANARY0 with "
            "Bearer ya29.CANARYTOKENCANARYTOKEN for canary.person@example.com in "
            "projects/987654321098"
        )
        details = [
            {
                "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                "reason": "RATE_LIMIT_EXCEEDED" if code == 429 else "API_KEY_INVALID",
                "metadata": {
                    "consumer": "projects/987654321098",
                    "owner": "canary.person@example.com",
                },
            }
        ]
        if kind == "daily":
            details.append(
                {
                    "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                    "violations": [
                        {
                            "quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier",
                            "subject": "projects/987654321098",
                        }
                    ],
                }
            )
        super().__init__(message)
        self.code = code
        self.status = "RESOURCE_EXHAUSTED" if code == 429 else "INVALID_ARGUMENT"
        self.message = message
        self.details = {"error": {"code": code, "message": message, "details": details}}


def _surfaces(report):
    return {
        "report json": report.model_dump_json(),
        "markdown export": render_markdown(report),
        "provenance": report.provenance.model_dump_json() if report.provenance else "",
        "generation": report.generation.model_dump_json() if report.generation else "",
    }


@pytest.mark.parametrize(
    "code,kind,expected",
    [(429, "daily", "daily_quota"), (429, "bare", "quota_unknown"), (400, "auth", "auth")],
)
def test_no_canary_reaches_any_surface(code, kind, expected, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    models = FakeModels([LeakyAPIError(code, kind)] * 5)
    provider = GeminiProvider(
        "gemini-3.8-flash",
        client=SimpleNamespace(models=models),
        sleep=lambda s: None,
        max_retries=1,
    )
    report = _run(provider)

    assert report.status == "llm_error"
    assert provider.last_failure.kind == expected
    surfaces = _surfaces(report)
    surfaces["logs"] = "\n".join(r.getMessage() for r in caplog.records)
    out = capsys.readouterr()
    surfaces["stdout"], surfaces["stderr"] = out.out, out.err
    for name, text in surfaces.items():
        for canary in CANARIES:
            assert canary not in text, f"{canary!r} leaked into {name}"
    # The recorded error is the allowlisted message, nothing more.
    assert report.generation.error == (f"Gemini API error {code}: {provider.last_failure.message}")


def test_the_local_detail_is_redacted_and_kept_out_of_repr():
    models = FakeModels([LeakyAPIError(429, "bare")])
    provider = GeminiProvider(
        "m", client=SimpleNamespace(models=models), sleep=lambda s: None, max_retries=0
    )
    with pytest.raises(Exception):  # noqa: B017 - LLMError
        provider.generate_json(system="s", prompt="p", schema={})
    failure = provider.last_failure
    assert "AIzaSy" not in failure.detail and "ya29." not in failure.detail
    assert "canary.person@example.com" not in failure.detail
    assert "CANARY-UPSTREAM-PHRASE" in failure.detail  # kept, for local diagnostics only
    assert "CANARY" not in repr(failure)

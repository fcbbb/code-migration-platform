import json
import os
import shutil
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import pytest

from component_method.workflow.json_io import load_json
from component_method.workspace.codemeepo import controller, evidence, review
from component_method.workspace.codemeepo.benchmark import _stats, gateway


@pytest.fixture
def upstream():
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append(data)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(
                b"{}"
                if data.get("missing")
                else b'{"choices":[{"message":{"content":"{}"}}],"usage":{"total_tokens":7}}'
            )

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", calls
        finally:
            server.shutdown()
            thread.join()


def post(endpoint, **extra):
    url, ticket = endpoint
    conn = HTTPConnection(url.split("/")[2], timeout=3)
    try:
        data = {
            "model": "demo",
            "messages": [{"role": "user", "content": "private"}],
            **extra,
        }
        conn.request(
            "POST",
            "/v1/chat/completions",
            json.dumps(data),
            {"Authorization": "Bearer " + ticket},
        )
        return conn.getresponse().status
    finally:
        conn.close()


@pytest.mark.parametrize(("requests", "tokens"), [(1, 100), (5, 6)])
def test_budget_survives_restart(tmp_path, upstream, requests, tokens):
    path = tmp_path / "ledger.json"
    base, calls = upstream
    args = (path, base, "secret", "demo", requests, tokens)
    with gateway(*args) as endpoint:
        assert post(endpoint, model="different") == 400
        assert post(endpoint) == 200
    with gateway(*args) as endpoint:
        assert post(endpoint) == 403
    assert len(calls) == 1
    assert load_json(path)["tokens"] == 7
    assert "private" not in path.read_text() and "secret" not in path.read_text()
    with pytest.raises(ValueError, match="policy"), gateway(*args[:-1], tokens + 1):
        pytest.fail()


def test_missing_usage_blocks_resume(tmp_path, upstream):
    base, calls = upstream
    args = (tmp_path / "ledger.json", base, "secret", "demo", 3, 100)
    with gateway(*args) as endpoint:
        assert post(endpoint, missing=True) == 502
        assert post(endpoint) == 403
    assert len(calls) == 1
    with pytest.raises(ValueError, match="unknown"), gateway(*args):
        pytest.fail()


def test_no_implicit_live(tmp_path):
    with (
        pytest.raises(ValueError, match="mock requires"),
        gateway(
            tmp_path / "ledger.json",
            "https://example.invalid",
            "secret",
            "demo",
            3,
            100,
        ),
    ):
        pytest.fail()


@pytest.mark.skipif(
    not os.getenv("PILOT_TEST_IMAGE"), reason="requires Python Docker image"
)
def test_parcel_source_oracle(tmp_path):
    from component_method.workspace import WorkspaceContext
    from component_method.workspace.codemeepo.oracle import build

    fixture = Path(__file__).parents[1] / "fixtures/codemeepo/parcel"
    shutil.copytree(
        fixture,
        tmp_path / "projects/parcel",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    draft = build(
        WorkspaceContext(tmp_path),
        {
            "project": "parcel",
            "scenario": "port",
            "config": {
                "image": os.environ["PILOT_TEST_IMAGE"],
                "unit": ["python3", "test_parcel.py"],
                "brief": "Preserve postage in cents and formatted quotes, including invalid weights.",
            },
        },
    )
    cases = list(draft["cases"].values())
    assert {path for c in cases for path in c.get("covers", [])} == {
        "rates.py",
        "quote.py",
    }
    assert any("3.25" in c["stdout"] for c in cases)
    assert any("negative weight" in c["stdout"] for c in cases)


def configure(monkeypatch, endpoint):
    monkeypatch.setenv("OPENAI_API_BASE", endpoint[0])
    monkeypatch.setenv("OPENAI_API_KEY", endpoint[1])
    monkeypatch.setenv("MODEL_NAME", "demo")
    monkeypatch.setenv("no_proxy", "127.0.0.1")


def test_formal_roles_reserve_and_bind_ledger(tmp_path, monkeypatch, upstream):
    base, calls = upstream
    root = tmp_path / "run" / "codemeepo"
    ledger = tmp_path / "meter.json"
    args = (base, "mock", "demo", 6, 23)

    def agent(folder, library, spec):
        token, url = spec["_metered_endpoint"]
        assert post((url, token)) == 200

    monkeypatch.setattr(controller.migration, "_agent", agent)
    with evidence.capture(root):
        with gateway(ledger, *args, context_limit=10) as endpoint:
            configure(monkeypatch, endpoint)
            assert post(endpoint) == 403
            assert review.ask("Analyzer", "describe", {}) == {}
            controller._translate(
                tmp_path / "attempt",
                "image",
                [
                    {
                        "id": "M1",
                        "instructions": "edit",
                        "write_paths": ["a"],
                        "introduced_tests": ["A"],
                    }
                ],
                None,
            )
        with gateway(ledger, *args, context_limit=10) as endpoint:
            configure(monkeypatch, endpoint)
            # Nine remaining tokens cannot fund a ten-token context.
            with pytest.raises(RuntimeError):
                review.ask("Planner", "plan", {})
        with gateway(tmp_path / "other.json", *args, context_limit=10) as endpoint:
            configure(monkeypatch, endpoint)
            with pytest.raises(RuntimeError):
                review.ask("Planner", "plan", {})
    state = load_json(ledger)
    assert len(calls) == 2 and state["denied"] == 1
    assert _stats(state) == {
        role: {"requests": 1, "tokens": 7} for role in ("Analyzer", "Translator")
    }
    assert state["calls"][1]["attempt_id"] == "attempt"
    for req in state["calls"]:
        assert req["run_id"] == "run" and req["reserved_tokens"] == 10
        trace = load_json(root / "invocations" / (req["invocation_id"] + ".json"))
        assert trace["requests"] == [req]


def test_contract_violation_blocks_and_accounts(tmp_path, monkeypatch, upstream):
    base, calls = upstream
    path = tmp_path / "ledger.json"
    with (
        gateway(path, base, "mock", "demo", 4, 20, context_limit=6) as endpoint,
        evidence.capture(tmp_path / "codemeepo"),
    ):
        configure(monkeypatch, endpoint)
        for _ in range(2):
            with pytest.raises(RuntimeError):
                review.ask("Analyzer", "describe", {})
    state = load_json(path)
    assert state["blocked"] and state["tokens"] == 7 and len(calls) == 1
    assert state["calls"][0]["status"] == "context_contract_exceeded"


def test_direct_role_rejected_before_client(tmp_path, monkeypatch):
    configure(monkeypatch, ("https://example.invalid/v1", "unused"))
    monkeypatch.setattr(
        review, "DeepSeekClient", lambda *a, **k: pytest.fail("unmetered")
    )
    with evidence.capture(tmp_path / "codemeepo"), pytest.raises(RuntimeError):
        review.ask("Analyzer", "describe", {})


def test_cancelled_role_keeps_spent_budget_and_revokes_ticket(
    tmp_path, monkeypatch, upstream
):
    base, calls = upstream
    path = tmp_path / "ledger.json"
    with (
        gateway(path, base, "mock", "demo", 4, 20, context_limit=10) as endpoint,
        evidence.capture(tmp_path / "codemeepo"),
    ):
        configure(monkeypatch, endpoint)
        with (
            pytest.raises(KeyboardInterrupt),
            evidence.invocation("Planner", "demo", {}) as row,
            evidence.metered(row) as (token, url),
        ):
            assert post((url, token)) == 200
            raise KeyboardInterrupt
        assert post((url, token)) == 403
        assert row["status"] == "error" and row["requests"][0]["tokens"] == 7
    assert len(calls) == 1 and load_json(path)["tokens"] == 7

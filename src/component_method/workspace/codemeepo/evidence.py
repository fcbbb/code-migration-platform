"""Run-local observations. Backend self-reports do not establish live provenance."""

import json
import os
from contextlib import contextmanager
from contextvars import ContextVar
from http.client import HTTPConnection
from time import time_ns
from urllib.parse import urlsplit
from uuid import uuid4

from filelock import FileLock

from component_method.languages.contracts import stable_digest
from component_method.workflow.json_io import load_json, write_json

_root = ContextVar("codemeepo_evidence", default=None)


@contextmanager
def capture(root):
    token = _root.set(root)
    try:
        yield
    finally:
        _root.reset(token)


@contextmanager
def invocation(role, model, payload, **context):
    root = _root.get()
    row = {}
    if root is None:
        yield row
        return
    key = uuid4().hex
    path = root / "invocations" / f"{key}.json"
    row.update(
        run_id=root.parent.name,
        invocation_id=key,
        role=role,
        model=model,
        input_digest=stable_digest(payload),
        started_ns=time_ns(),
        status="started",
        provenance="unverified",
        **context,
    )
    write_json(path, row)
    try:
        yield row
    except BaseException as exc:
        row.update(status="error", error_type=type(exc).__name__)
        raise
    else:
        row["status"] = "returned"
    finally:
        row["ended_ns"] = time_ns()
        write_json(path, row)


def backend_metrics(result):
    calls = getattr(result, "tool_calls", [])
    return {
        "backend_status": result.status,
        "model_calls": getattr(result, "model_calls", None),
        "input_tokens": getattr(result, "input_tokens", None),
        "output_tokens": getattr(result, "output_tokens", None),
        "output_digest": stable_digest(result.final_output),
        "tools": [
            {
                "ordinal": i,
                "id_digest": stable_digest(call.get("call_id")),
                "name": "controlled_bash"
                if call.get("tool") == "controlled_bash"
                else "other",
                "input_digest": stable_digest(call.get("input")),
                "returned": "result" in call,
                "result_digest": stable_digest(call.get("result")),
                "error": bool(call.get("error")),
            }
            for i, call in enumerate(calls)
        ],
    }


def manifest(root):
    return {
        path.stem: stable_digest(load_json(path))
        for path in sorted((root / "invocations").glob("*.json"))
    }


def _control(base, ticket, action, payload):
    url = urlsplit(base)
    if (
        url.scheme != "http"
        or url.netloc != f"127.0.0.1:{url.port}"
        or url.path != "/v1"
        or url.query
        or url.fragment
    ):
        raise RuntimeError("CodeMeepo requires the local budget gateway")
    conn = HTTPConnection("127.0.0.1", url.port, timeout=15)
    try:
        conn.request(
            "POST",
            f"/v1/{action}",
            json.dumps(payload),
            {"Authorization": "Bearer " + ticket},
        )
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError("budget gateway rejected invocation")
        return json.loads(response.read())
    finally:
        conn.close()


@contextmanager
def metered(row):
    root = _root.get()
    if root is None or not row:
        raise RuntimeError("missing CodeMeepo invocation context")
    base = os.environ["OPENAI_API_BASE"]
    scope = {
        k: row.get(k, "") for k in ("run_id", "role", "invocation_id", "attempt_id")
    }
    session = _control(base, os.environ["OPENAI_API_KEY"], "scope", scope)
    token = session["token"]
    try:
        binding = root / "budget.json"
        with FileLock(str(binding) + ".lock"):
            expected = {"ledger_id": session["ledger_id"]}
            if binding.exists() and load_json(binding) != expected:
                raise RuntimeError("run budget ledger changed")
            write_json(binding, expected)
        row.update(expected)
        yield token, base
    finally:
        row["requests"] = _control(base, token, "finish", {})["requests"]
        _correlate(row)
    if not row["requests"] or any(r["status"] != "returned" for r in row["requests"]):
        raise RuntimeError("missing successful metered request")


def _correlate(row):
    for event in row.get("tools", []):
        origins = [
            (req["id"], call)
            for req in row["requests"]
            for call in req.get("tool_calls", [])
            if call["id_digest"] == event["id_digest"]
        ]
        if len(origins) != 1:
            event["link"] = "ambiguous" if origins else "unknown"
            continue
        origin, call = origins[0]
        event["request_id"] = origin
        event["input_matches"] = call["input_digest"] == event["input_digest"]
        event["link"] = "not_returned"
        for req in row["requests"]:
            replies = [
                msg
                for msg in req["tool_messages"]
                if msg.get("origin_request") == origin
                and msg["id_digest"] == event["id_digest"]
            ]
            if replies:
                event["next_request_id"] = req["id"]
                event["link"] = (
                    "matched"
                    if len(replies) == 1
                    and event["returned"]
                    and replies[0]["content_digest"] == event["result_digest"]
                    else "different_result"
                )
                break

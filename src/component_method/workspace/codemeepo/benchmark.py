"""Run one trusted benchmark command through a metered Chat Completions endpoint."""

import argparse
import json
import os
import secrets
import subprocess
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit
from uuid import uuid4

from filelock import FileLock

from component_method.languages.contracts import stable_digest
from component_method.workflow.json_io import load_json, write_json


def _response(body, streaming):
    if streaming:
        packets = [
            line[5:].strip() for line in body.splitlines() if line.startswith(b"data:")
        ]
        if not packets or packets.pop() != b"[DONE]":
            raise ValueError("unfinished stream")
        chunks = list(map(json.loads, packets))
        usage = next(obj["usage"] for obj in reversed(chunks) if obj.get("usage"))
    else:
        chunks = [json.loads(body)]
        usage = chunks[0]["usage"]
    total = usage["total_tokens"]
    if type(total) is not int or total <= 0:
        raise ValueError("missing usage")
    tools = {}
    for chunk in chunks:
        for choice in chunk.get("choices", []):
            message = choice.get("delta" if streaming else "message") or {}
            for i, call in enumerate(message.get("tool_calls") or []):
                slot = (choice.get("index", 0), call.get("index", i))
                tool = tools.setdefault(slot, {"id": "", "arguments": ""})
                tool["id"] += call.get("id") or ""
                tool["arguments"] += call.get("function", {}).get("arguments") or ""
    calls = []
    for tool in tools.values():
        if not tool["id"]:
            raise ValueError("missing tool id")
        try:
            args = json.loads(tool["arguments"])
        except ValueError:
            args = tool["arguments"]
        calls.append(
            {
                "id_digest": stable_digest(tool["id"]),
                "input_digest": stable_digest(args),
            }
        )
    return (
        total,
        calls,
        {
            k: usage[k]
            for k in ("prompt_tokens", "completion_tokens")
            if type(usage.get(k)) is int
        },
    )


def _links(messages, rows):
    # A repeated conversation prefix is not a second tool execution.
    origins = {}
    for row in rows:
        for tool in row.get("tool_calls", []):
            origins.setdefault(tool["id_digest"], []).append(row["id"])
    for msg in messages:
        ids = origins.get(msg["id_digest"], [])
        if len(ids) == 1:
            msg["origin_request"] = ids[0]
        else:
            msg["unmatched"] = "ambiguous" if ids else "unknown"


def _stats(state):
    roles = {}
    for call in state["calls"]:
        stats = roles.setdefault(
            call.get("role", "unscoped"), {"requests": 0, "tokens": 0}
        )
        stats["requests"] += 1
        stats["tokens"] += call.get("tokens", 0)
    return roles


@contextmanager
def gateway(
    path, base, key, model, requests, tokens, *, live=False, context_limit=None
):
    url = urlsplit(base)
    if not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ValueError("invalid endpoint")
    if live:
        if url.scheme != "https":
            raise ValueError("live requires HTTPS")
    elif url.scheme != "http" or url.hostname != "127.0.0.1":
        raise ValueError("mock requires http://127.0.0.1")
    if min(requests, tokens) < 1 or not key or not model:
        raise ValueError("invalid budget or model settings")
    if (live or context_limit is not None) and (
        type(context_limit) is not int or context_limit < 1
    ):
        raise ValueError("a guaranteed total context limit is required")
    scopes = {}
    policy = {
        "context_limit": context_limit,
        "endpoint": stable_digest(base),
        "model": model,
        "request_limit": requests,
        "token_threshold": tokens,
        "provenance": "external_unverified" if live else "local_mock",
    }
    ticket = secrets.token_hex(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def setup(self):
            super().setup()
            self.connection.settimeout(15)

        def reply(self, value):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(value).encode())

        def do_POST(self):
            auth = self.headers.get("Authorization")
            if (
                self.path == "/v1/scope"
                and auth == "Bearer " + ticket
                and context_limit
            ):
                try:
                    size = int(self.headers["Content-Length"])
                    if not 0 < size <= 2048:
                        raise ValueError
                    scope = json.loads(self.rfile.read(size))
                    if set(scope) != {
                        "run_id",
                        "role",
                        "invocation_id",
                        "attempt_id",
                    } or not all(isinstance(v, str) for v in scope.values()):
                        raise ValueError
                except (ValueError, TypeError, AttributeError):
                    return self.send_error(400)
                token = secrets.token_hex(32)
                scopes["Bearer " + token] = scope
                return self.reply({"token": token, "ledger_id": state["ledger_id"]})
            if self.path == "/v1/finish" and auth in scopes:
                scope = scopes.pop(auth)
                return self.reply(
                    {
                        "requests": [
                            r
                            for r in state["calls"]
                            if r.get("invocation_id") == scope["invocation_id"]
                        ]
                    }
                )
            scope = scopes.get(auth, {})
            if self.path != "/v1/chat/completions" or not (
                scope or (not context_limit and auth == "Bearer " + ticket)
            ):
                return self.send_error(403)
            if (
                state["blocked"]
                or len(state["calls"]) >= requests
                or state["tokens"] + (context_limit or 1) > tokens
            ):
                state["denied"] = state.get("denied", 0) + 1
                write_json(path, state)
                return self.send_error(403, "budget unavailable")
            try:
                size = int(self.headers["Content-Length"])
                if not 0 < size <= 32_000_000:
                    raise ValueError
                data = json.loads(self.rfile.read(size))
                if data["model"] != model or not isinstance(data["messages"], list):
                    raise ValueError
                if context_limit and (
                    type(data.get("n", 1)) is not int
                    or data.get("n", 1) != 1
                    or "best_of" in data
                ):
                    raise ValueError
                stream = data.get("stream", False)
                if stream:
                    data.setdefault("stream_options", {})["include_usage"] = True
                tools = [
                    {
                        "id_digest": stable_digest(m.get("tool_call_id")),
                        "content_digest": stable_digest(m.get("content")),
                    }
                    for m in data["messages"]
                    if m.get("role") == "tool"
                ]
            except (ValueError, TypeError, KeyError, AttributeError):
                return self.send_error(400)
            _links(
                tools,
                [
                    r
                    for r in state["calls"]
                    if r.get("invocation_id") == scope.get("invocation_id")
                ],
            )
            row = {
                **scope,
                "reserved_tokens": context_limit,
                "id": uuid4().hex,
                "input_digest": stable_digest(data),
                "tool_messages": tools,
                "status": "reserved",
            }
            state["calls"].append(row)
            state["blocked"] = True
            write_json(path, state)
            conn = (HTTPSConnection if live else HTTPConnection)(
                url.hostname, url.port, timeout=120
            )
            try:
                conn.request(
                    "POST",
                    url.path.rstrip("/") + "/chat/completions",
                    json.dumps(data).encode(),
                    {
                        "Authorization": "Bearer " + key,
                        "Content-Type": "application/json",
                    },
                )
                response = conn.getresponse()
                if response.status != 200:
                    raise ValueError("upstream error")
                body = response.read(32_000_001)
                if len(body) > 32_000_000:
                    raise ValueError("response too large")
                used, calls, breakdown = _response(body, stream)
            except (
                HTTPException,
                OSError,
                TypeError,
                ValueError,
                KeyError,
                AttributeError,
                StopIteration,
            ) as exc:
                row.update(status="unknown_usage", error_type=type(exc).__name__)
                write_json(path, state)
                return self.send_error(502, "usage unavailable")
            finally:
                conn.close()
            row.update(
                status="returned",
                tokens=used,
                tool_calls=calls,
                **breakdown,
                output_digest=stable_digest(body.decode()),
            )
            state["tokens"] += used
            state["blocked"] = bool(context_limit and used > context_limit)
            if state["blocked"]:
                row["status"] = "context_contract_exceeded"
            write_json(path, state)
            if state["blocked"]:
                return self.send_error(502, "context contract exceeded")
            self.send_response(200)
            self.send_header(
                "Content-Type", "text/event-stream" if stream else "application/json"
            )
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(path) + ".lock", timeout=0):
        state = (
            load_json(path)
            if path.exists()
            else {
                "ledger_id": uuid4().hex,
                "policy": policy,
                "calls": [],
                "tokens": 0,
                "blocked": False,
            }
        )
        if state["policy"] != policy or state["blocked"]:
            raise ValueError("budget policy changed or usage unknown")
        write_json(path, state)
        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever, args=(0.05,))
            thread.start()
            try:
                yield f"http://127.0.0.1:{server.server_port}/v1", ticket
            finally:
                server.shutdown()
                thread.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--requests", type=int, required=True)
    parser.add_argument("--token-threshold", type=int, required=True)
    parser.add_argument(
        "--context-limit",
        type=int,
        required=True,
        help="Guaranteed upper bound on total charged tokens per request",
    )
    parser.add_argument("--live", action="store_true")
    parser.add_argument("command", nargs="+")
    args = parser.parse_args()
    env = os.environ.copy()
    with gateway(
        args.ledger,
        env["OPENAI_API_BASE"],
        env["OPENAI_API_KEY"] if args.live else "mock",
        env["MODEL_NAME"],
        args.requests,
        args.token_threshold,
        live=args.live,
        context_limit=args.context_limit,
    ) as (base, ticket):
        env.update(
            OPENAI_API_BASE=base,
            OPENAI_BASE_URL=base,
            OPENAI_API_KEY=ticket,
            NO_PROXY="127.0.0.1",
            no_proxy="127.0.0.1",
        )
        result = subprocess.run(args.command, env=env, check=False)
    state = load_json(args.ledger)
    print(
        json.dumps(
            {
                "roles": _stats(state),
                "requests": len(state["calls"]),
                "tokens": state["tokens"],
                "blocked": state["blocked"],
                "denied": state.get("denied", 0),
            }
        )
    )
    raise SystemExit(
        result.returncode
        or int(
            bool(state.get("denied"))
            or state["blocked"]
            or state["tokens"] > args.token_threshold
        )
    )


if __name__ == "__main__":
    main()

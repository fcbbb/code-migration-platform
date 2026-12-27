from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from component_method.workflow.json_io import load_json
from component_method.workspace.codemeepo import controller, evidence, review


def test_redacted_trace_and_failure(tmp_path, monkeypatch):
    root = tmp_path / "codemeepo"
    for name in ("OPENAI_API_KEY", "OPENAI_API_BASE", "MODEL_NAME"):
        monkeypatch.setenv(
            name, "fixture-model" if name == "MODEL_NAME" else "private-input"
        )

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        def chat(self, system, body):
            return SimpleNamespace(
                content='{"analysis":"private-output"}', usage={"prompt_tokens": 42}
            )

    def run(folder, library, spec):
        spec["_on_result"](
            SimpleNamespace(
                status="Submitted",
                model_calls=2,
                final_output="private-output",
                tool_calls=[
                    {
                        "tool": "controlled_bash",
                        "input": "private-input",
                        "result": "private-output",
                    }
                ],
            )
        )

    monkeypatch.setattr(evidence, "metered", lambda row: nullcontext(("mock", "mock")))
    monkeypatch.setattr(review, "DeepSeekClient", Client)
    monkeypatch.setattr(controller.migration, "_agent", run)
    with evidence.capture(root):
        review.ask("Analyzer", "describe", {"text": "private-input"})
        controller._translate(
            tmp_path / "attempt",
            "image",
            [
                {
                    "id": "M1",
                    "instructions": "private-input",
                    "write_paths": ["lib.py"],
                    "introduced_tests": ["A"],
                }
            ],
            None,
        )
        with pytest.raises(TimeoutError), evidence.invocation("Planner", "test", {}):
            raise TimeoutError("private-output")
    rows = {
        row["role"]: row
        for path in (root / "invocations").glob("*.json")
        if (row := load_json(path))
    }
    assert "private-" not in str(rows)
    assert rows["Planner"]["status"] == "error"
    assert rows["Analyzer"]["input_tokens"] == 42
    assert rows["Translator"]["attempt_id"] == "attempt"
    assert rows["Translator"]["tools"][0]["returned"]
    assert all(r["provenance"] == "unverified" for r in rows.values())


def test_mismatched_tool_result_not_counted_as_verified():
    row = {
        "tools": [
            {
                "id_digest": "id",
                "input_digest": "args",
                "result_digest": "actual",
                "returned": True,
            }
        ],
        "requests": [
            {
                "id": "a",
                "tool_calls": [{"id_digest": "id", "input_digest": "args"}],
                "tool_messages": [],
            },
            {
                "id": "b",
                "tool_messages": [
                    {
                        "origin_request": "a",
                        "id_digest": "id",
                        "content_digest": "different",
                    }
                ],
            },
        ],
    }
    evidence._correlate(row)
    assert row["tools"][0]["link"] == "different_result"

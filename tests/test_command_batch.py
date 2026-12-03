"""Offline tests for bounded command batches; no real CLI is launched."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from dcc_mcp_lightcraft import command_batch as batch
from dcc_mcp_lightcraft.cli_transport import CliError


class FakeTransport:
    """Record the CLI invocation and read the JSON-lines script it was given."""

    def __init__(self, replies):
        self.replies = replies
        self.calls = []
        self.scripts = []

    def run(self, args, *, timeout_secs=None):
        self.calls.append(args)
        assert args[0:2] == ["run", "--script"]
        script = Path(args[2])
        assert script.is_file()
        self.scripts.append([json.loads(line) for line in script.read_text(encoding="utf-8").splitlines()])
        return "\n".join(json.dumps(reply) for reply in self.replies)


def steps(*commands):
    return [{"command": command, "params": {"index": index}} for index, command in enumerate(commands)]


def replies(*outcomes):
    return [
        {"command": command, "ok": ok, "ms": 3, **({"result": {"value": index}} if ok else {"error": "bad"})}
        for index, (command, ok) in enumerate(outcomes)
    ]


def test_serialization_and_successful_batch():
    transport = FakeTransport(replies(("library.info", True), ("photo.inspect", True)))
    report = batch.execute_command_batch(transport, steps("library.info", "photo.inspect"))
    assert report["ok"] is True
    assert report["status"] == "completed"
    assert report["failed_steps"] == []
    assert report["completed_steps"] == [0, 1]
    assert report["retry_safe"] is False
    assert report["steps"] == [
        {"command": "library.info", "ok": True, "ms": 3, "result": {"value": 0}},
        {"command": "photo.inspect", "ok": True, "ms": 3, "result": {"value": 1}},
    ]
    assert transport.calls[0][-1] == "--keep-going"
    assert transport.scripts[0] == [
        {"command": "library.info", "params": {"index": 0}},
        {"command": "photo.inspect", "params": {"index": 1}},
    ]


def test_keep_going_captures_results_and_errors_without_replay():
    transport = FakeTransport(replies(("library.info", True), ("app.export", False), ("photo.inspect", True)))
    report = batch.execute_command_batch(transport, steps("library.info", "app.export", "photo.inspect"))
    assert report["ok"] is False and report["status"] == "partial"
    assert report["completed_steps"] == [0, 2] and report["failed_steps"] == [1]
    assert report["steps"][1] == {"command": "app.export", "ok": False, "ms": 3, "error": "bad"}
    assert report["steps"][2]["result"] == {"value": 2}
    assert report["retry_safe"] is False
    assert len(transport.calls) == 1  # failed step is not replayed
    assert not any(call[0] != "run" for call in transport.calls)


@pytest.mark.parametrize(
    "bad_steps",
    [
        [],
        steps(*["library.info"] * 33),
        "library.info",
        [{"command": "library.info"}],
        [{"command": "library.info", "params": {}, "extra": 1}],
        [{"command": "", "params": {}}],
        [{"command": "1bad", "params": {}}],
        [{"command": "bad command", "params": {}}],
        [{"command": "x" * 65, "params": {}}],
        [{"command": "library.info", "params": []}],
    ],
)
def test_invalid_steps_rejected(bad_steps):
    transport = FakeTransport([])
    with pytest.raises(CliError):
        batch.execute_command_batch(transport, bad_steps)
    assert not transport.calls


def test_ref_like_keys_and_non_finite_numbers_rejected():
    for params in ({"$ref": "x"}, {"nested": {"$dynamicRef": "x"}}, {"list": [{"$recursiveRef": "y"}]}):
        with pytest.raises(CliError, match="disallowed key"):
            batch.validate_steps([{"command": "library.info", "params": params}])
    for value in (float("nan"), float("inf"), -float("inf")):
        with pytest.raises(CliError):
            batch.validate_steps([{"command": "library.info", "params": {"opacity": value}}])


def test_oversized_batch_rejected():
    payload = {"blob": "x" * (batch.MAX_SERIALIZED_BYTES + 1)}
    with pytest.raises(CliError, match="size budget"):
        batch.validate_steps([{"command": "library.info", "params": payload}])


def test_validated_steps_are_detached_from_caller():
    params = {"value": 1}
    original = [{"command": "library.info", "params": params}]
    validated = batch.validate_steps(original)
    params["value"] = 2
    original.append({"command": "photo.inspect", "params": {}})
    assert validated == [{"command": "library.info", "params": {"value": 1}}]


def test_malformed_or_incomplete_replies_rejected():
    with pytest.raises(CliError, match="did not reply"):
        batch.execute_command_batch(FakeTransport([]), steps("library.info"))
    broken = SimpleNamespace(run=lambda args, **kwargs: "not json\n")
    with pytest.raises(CliError, match="non-JSON"):
        batch.execute_command_batch(broken, steps("library.info"))

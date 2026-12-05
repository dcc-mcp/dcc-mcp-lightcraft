"""Bounded, library-centric command batches for the LightCraft headless CLI.

LightCraft has no document model: state lives in a library folder with
``catalog.snap`` and ``catalog.log``. A batch is therefore just a short,
ordered list of engine command ids with plain parameter objects. Commands are
resolved against the host's live table (``lightcraft-cli commands --json``),
never against a list hardcoded here.

The CLI's ``run --script`` form reads JSON-lines requests and prints one JSON
reply per line. Batches are dispatched once with ``--keep-going``: a failed
step does not stop later steps, and a failure is never retried automatically
because earlier steps may already have mutated a library.
"""

from __future__ import annotations

import json
import math
import re
import tempfile
from pathlib import Path
from typing import Any

from .cli_transport import CliError, CliTransport

MAX_STEPS = 32
MAX_SERIALIZED_BYTES = 256 * 1024
MAX_COMMAND_LENGTH = 64
MAX_KEY_LENGTH = 128
COMMAND_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9._-]{0,63}$")
REF_KEYS = frozenset({"$ref", "$dynamicRef", "$recursiveRef", "$id", "$anchor"})


def _validate_value(value: Any) -> None:
    """Reject JSON values that are unsafe to hand to the CLI script reader."""
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str) or not key or len(key) > MAX_KEY_LENGTH or key in REF_KEYS:
                raise CliError("batch parameters contain a disallowed key")
            _validate_value(child)
    elif isinstance(value, list):
        for child in value:
            _validate_value(child)
    elif isinstance(value, float) and not math.isfinite(value):
        raise CliError("batch parameters contain a non-finite number")


def validate_steps(steps: Any) -> list[dict[str, Any]]:
    """Validate and return a detached copy of a bounded command-step list."""
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
        raise CliError(f"steps must be a list of 1 to {MAX_STEPS} command steps")
    for step in steps:
        if not isinstance(step, dict) or set(step) != {"command", "params"}:
            raise CliError("each step must have exactly a command and params field")
        command = step["command"]
        if not isinstance(command, str) or not COMMAND_PATTERN.fullmatch(command):
            raise CliError("each command must be a short identifier")
        params = step["params"]
        if not isinstance(params, dict):
            raise CliError("each step's params must be an object")
        _validate_value(params)
    try:
        serialized = json.dumps(steps, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise CliError("steps must contain finite JSON values") from exc
    if len(serialized.encode("utf-8")) > MAX_SERIALIZED_BYTES:
        raise CliError("batch exceeds its serialized size budget")
    # Round-trip so caller mutations and exotic dict subclasses cannot change
    # the preflighted request between validation and serialization.
    return json.loads(serialized)


def _parse_replies(output: str, count: int) -> list[dict[str, Any]]:
    """Read one JSON reply per non-blank stdout line, in dispatch order."""
    replies: list[dict[str, Any]] = []
    for raw in output.splitlines():
        line = raw.strip()
        if not line:
            continue
        try:
            reply = json.loads(line)
        except json.JSONDecodeError as exc:
            raise CliError("lightcraft-cli run --script emitted a non-JSON reply") from exc
        if not isinstance(reply, dict):
            raise CliError("lightcraft-cli run --script emitted a malformed reply")
        replies.append(reply)
    if len(replies) != count:
        raise CliError("lightcraft-cli run --script did not reply to every step")
    return replies


def _record(step: dict[str, Any], reply: dict[str, Any]) -> dict[str, Any]:
    """Build the per-step report from one CLI reply."""
    ok = reply.get("ok") is True
    record: dict[str, Any] = {
        "command": step["command"],
        "ok": ok,
        "ms": reply.get("ms"),
    }
    if ok:
        record["result"] = reply.get("result")
    else:
        record["error"] = reply.get("error") or "unknown error"
    return record


def execute_command_batch(transport: CliTransport, steps: Any) -> dict[str, Any]:
    """Run a bounded command list once, keep going on failures, and report.

    The report always carries a ``retry_safe`` flag: it is false whenever any
    step may have mutated a library, so a caller never auto-replays a partial
    batch. Per-step replies are matched to their step by dispatch order.
    """
    validated = validate_steps(steps)
    with tempfile.TemporaryDirectory(prefix="lightcraft-command-batch-") as directory:
        script = Path(directory) / "steps.jsonl"
        with script.open("w", encoding="utf-8") as stream:
            for step in validated:
                stream.write(json.dumps({"command": step["command"], "params": step["params"]}) + "\n")
        output = transport.run(["run", "--script", str(script), "--keep-going"])
    replies = _parse_replies(output, len(validated))
    records = [_record(step, reply) for step, reply in zip(validated, replies)]
    failed = [index for index, record in enumerate(records) if not record["ok"]]
    completed = [index for index, record in enumerate(records) if record["ok"]]
    ok = not failed
    return {
        "ok": ok,
        "status": "completed" if ok else "partial",
        "steps": records,
        "failed_steps": failed,
        "completed_steps": completed,
        # Any step could have changed a library; never replay a partial batch.
        "retry_safe": False,
    }

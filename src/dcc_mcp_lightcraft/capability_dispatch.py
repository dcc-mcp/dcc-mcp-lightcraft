"""Route skill actions to LightCraft's headless CLI or its control channel.

Every action declared in the shipped skill catalog lands here. The routing is
deliberately thin: the adapter owns process lifecycle, argument encoding and
error normalization, while the command set itself stays owned by upstream and is
discovered at runtime. That split is what keeps this adapter from becoming a
second, drifting copy of LightCraft's tool table.

Actions that only read or write files run through ``lightcraft-cli``, which needs
no window and therefore works in CI. Actions that need the live UI are forwarded
to the running desktop app's control channel and fail with an actionable message
when no instance is attached, rather than silently doing nothing.
"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any

from .cli_transport import CliError, CliNotFound, CliTransport
from .control_channel import ControlChannelError, ControlChannelUnavailable
from .env import ENV_CONTROL_PORT, cli_path

# Actions that drive the running desktop application rather than a headless
# session. Everything else runs through the CLI.
UI_ACTIONS = frozenset({"ui_screenshot", "ui_inspect", "ui_state", "ui_menu_list"})

# Control-channel methods, keyed by action name. The names are LightCraft's, from
# ``docs/control-protocol.md`` (and ``crates/ui-egui/src/control.rs``).
UI_METHODS = {
    "ui_screenshot": "ui.screenshot",
    "ui_inspect": "ui.inspect",
    "ui_state": "ui.inspect",
    "ui_menu_list": "ui.menu.list",
}


active_server: ContextVar[Any] = ContextVar("lightcraft_active_server", default=None)


class ActionError(RuntimeError):
    """An action could not be completed against the host."""


def _transport() -> CliTransport:
    """Build a CLI transport from the configured (or discovered) binary."""
    instance = active_server.get()
    if instance is not None:
        return CliTransport(instance.cli_binary)
    return CliTransport(cli_path())


def _server():
    """Return the running server, which owns the control channel."""
    from . import server

    instance = active_server.get() or server._server
    if instance is None:  # noqa: SLF001 - module-global access is the lifecycle contract
        raise ControlChannelUnavailable("no LightCraft server is running")
    return instance


def dispatch(action_name: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run one action and return a structured result envelope."""
    params = dict(params or {})
    if action_name in UI_ACTIONS:
        return _dispatch_ui(action_name, params)
    if action_name == "list_control_methods":
        return _dispatch_methods()
    return _dispatch_cli(action_name, params)


def _dispatch_methods() -> dict[str, Any]:
    """List the running app's control methods (requires a live control port)."""
    try:
        channel = _server().control_channel()
        methods = channel.call("engine.commands", {})
    except ControlChannelError as exc:
        raise ActionError(str(exc)) from exc
    return {"action": "list_control_methods", "methods": methods}


def _dispatch_ui(action_name: str, params: dict[str, Any]) -> dict[str, Any]:
    method = UI_METHODS[action_name]
    try:
        channel = _server().control_channel()
    except ControlChannelUnavailable as exc:
        raise ActionError(
            f"{action_name} needs the running LightCraft desktop app; {exc}. "
            f"Start it with `lightcraft --control <port>` and set {ENV_CONTROL_PORT}."
        ) from exc
    try:
        result = channel.call(method, params)
    except ControlChannelError as exc:
        # The base class, not just the unavailable subclass: a reply carrying
        # ``ok: false``, a malformed line and an id mismatch all raise the base
        # class, and callers catch ``ActionError``. Catching only the subclass
        # would leak the other three as raw errors.
        raise ActionError(str(exc)) from exc
    return {"action": action_name, "method": method, "result": result}


def _dispatch_cli(action_name: str, params: dict[str, Any]) -> dict[str, Any]:
    try:
        transport = _transport()
    except CliNotFound as exc:
        raise ActionError(str(exc)) from exc

    try:
        if action_name in {"list_commands", "list_lightcraft_commands"}:
            return {"action": action_name, "commands": transport.commands()}

        if action_name in {"list_controls", "list_lightcraft_controls"}:
            return {"action": action_name, "controls": transport.controls()}

        if action_name == "library_info":
            return {"action": action_name, "result": transport.library_info(params.get("library"))}

        if action_name == "execute_lightcraft_command_batch":
            from .command_batch import execute_command_batch

            if set(params) != {"steps"}:
                raise ActionError("execute_lightcraft_command_batch requires only a steps argument")
            return {"action": action_name, "result": execute_command_batch(transport, params["steps"])}

        # Every other action name is a LightCraft engine command id, resolved
        # against the table upstream publishes rather than against a local list.
        return {"action": action_name, "result": transport.run_command(action_name, params)}
    except CliError as exc:
        raise ActionError(str(exc)) from exc

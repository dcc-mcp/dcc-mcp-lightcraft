"""Adapter-owned MCP actions that are not part of the LightCraft command table.

The shipped skill catalog carries the LightCraft-owned actions. The actions
registered here are the adapter's own: they report what the host exposes and
how healthy it is, and they are the ones an agent calls first to decide what
else it can do.
"""

from __future__ import annotations

from typing import Any

from .capability_dispatch import ActionError, dispatch
from .host import probe


def _envelope(result: Any) -> dict[str, Any]:
    return {"ok": True, "result": result}


def _error(exc: Exception) -> dict[str, Any]:
    return {"ok": False, "error": str(exc), "error_type": type(exc).__name__}


def host_status() -> dict[str, Any]:
    """Report the detected LightCraft binaries and version.

    Safe to call when LightCraft is absent: a missing host is a reportable state,
    not a failure, so an agent can distinguish "not installed" from "broken".
    """
    status = probe()
    return _envelope({"available": status.cli_available, "detail": status.describe()})


def list_lightcraft_commands() -> dict[str, Any]:
    """List the engine command table that the installed LightCraft publishes.

    The list is read from the host at call time. Upstream grows this table
    continuously, so a cached or hardcoded copy would be stale on the next
    release.
    """
    try:
        return _envelope(dispatch("list_commands"))
    except ActionError as exc:
        return _error(exc)


def list_lightcraft_controls() -> dict[str, Any]:
    """List develop-control ids and ranges from ``lightcraft-cli controls``.

    Control ids are upstream-owned; this adapter never mirrors them in source.
    """
    try:
        return _envelope(dispatch("list_controls"))
    except ActionError as exc:
        return _error(exc)


def list_control_methods() -> dict[str, Any]:
    """List the methods the running app's control channel accepts.

    Requires a live LightCraft instance started with ``--control <port>`` and a
    configured control port. Headless CLI work does not need this action.
    """
    try:
        return _envelope(dispatch("list_control_methods"))
    except ActionError as exc:
        return _error(exc)


def library_info(library: str | None = None) -> dict[str, Any]:
    """Inspect a LightCraft library (``catalog.snap`` / ``catalog.log`` folder).

    LightCraft is library-centric: there is no per-document ``.lcraft`` file and
    no ``doc.open`` command, so library state is read with ``library.info``.
    """
    try:
        return _envelope(dispatch("library_info", {"library": library} if library else {}))
    except ActionError as exc:
        return _error(exc)


ADAPTER_ACTIONS = {
    "host_status": host_status,
    "list_lightcraft_commands": list_lightcraft_commands,
    "list_lightcraft_controls": list_lightcraft_controls,
    "list_control_methods": list_control_methods,
    "library_info": library_info,
}


def register_actions(server: Any) -> None:
    """Register the adapter-owned actions on a server instance.

    The dict is exposed as attributes so Core's skill machinery and tests can
    reach them by name. Registration is additive: any failure to register one
    action must not prevent the rest from being served, so each is attached in
    its own step.
    """
    for name, func in ADAPTER_ACTIONS.items():
        setattr(server, name, func)

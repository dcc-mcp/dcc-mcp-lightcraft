"""One reviewed PNG/develop workflow in an exclusively owned LightCraft library."""

from __future__ import annotations

import copy
import json
import math
import threading
from dataclasses import asdict, dataclass
from pathlib import Path

from .catalog import canonical_settings, settings_token, validate_closed_catalog
from .files import FileWorkspace, png_name
from .host import resolve_cli
from .library import AdmissionError, OwnedLibrary
from .sdk import ManagedMcpSession, StdioMcpConfig

REVIEWED_TOOLS = frozenset(
    {"doc_inspect", "query_photos", "get_develop", "set_develop", "import", "export", "run_command"}
)


@dataclass(frozen=True)
class SessionConfig:
    cli: Path | str | None
    workspace: Path | str
    timeout: float = 30.0

    def __post_init__(self):
        if type(self.timeout) not in {int, float} or not math.isfinite(self.timeout) or not 0.1 <= self.timeout <= 30:
            raise ValueError("native profile timeout must be finite and between0.1 and30 seconds")


def result_object(raw: dict) -> dict:
    """Read completed object replies without treating a tool error as success."""
    if raw.get("isError"):
        raise RuntimeError("native tool returned a completed error")
    value = raw.get("structuredContent")
    if isinstance(value, dict):
        return copy.deepcopy(value)
    blocks = [block for block in raw.get("content", []) if block.get("type") == "text"]
    if len(blocks) != 1:
        raise ValueError("native readback is not one JSON object")
    value = json.loads(blocks[0]["text"])
    if not isinstance(value, dict):
        raise ValueError("native readback is not an object")
    return value


def closed_arguments(arguments: dict, allowed: set, required: set = frozenset()) -> None:
    if not isinstance(arguments, dict) or set(arguments) - allowed or not required <= set(arguments):
        raise ValueError("arguments exceed the reviewed LightCraft operation")


class NativeSession:
    def __init__(self, config: SessionConfig):
        self.config = config
        self.binary, self.binary_source = resolve_cli(config.cli)
        if self.binary is None:
            raise FileNotFoundError("LightCraft CLI not found; configure LIGHTCRAFT_CLI or cli explicitly")
        self.owned_library = OwnedLibrary(Path(config.workspace))
        self.workspace = FileWorkspace(Path(config.workspace), self.owned_library)
        self._lock = threading.RLock()
        self._staged: dict[str, dict] = {}
        self._ids: set[int] = set()
        self._import_attempted = False
        self._exports_attempted: set[str] = set()
        self._phases: list[dict] = []
        self._verified = False
        self._settings: list[dict] = []
        self._edits = 0
        self.session = self._new_session()

    def _new_session(self):
        return ManagedMcpSession(
            StdioMcpConfig(
                product="lightcraft",
                binary=self.binary,
                args=["mcp", "--headless", "--compact", "--library", str(self.owned_library.library)],
                cwd=self.owned_library.private,
                timeout=self.config.timeout,
                environment=self.owned_library.child_environment(),
            )
        )

    @property
    def state(self):
        state = self.session.state
        if state == "indeterminate":
            self.owned_library.revoke()
        if self.owned_library.state == "revoked":
            return "indeterminate" if state != "closed" else "closed"
        return state if self._verified else "new"

    @property
    def server_info(self):
        return copy.deepcopy(self.session.server_info)

    @property
    def phase_receipts(self):
        return copy.deepcopy(self._phases)

    def _invalidate(self, reason):
        self._verified = False
        self.owned_library.revoke()
        self.session.invalidate(reason)

    def _check_info(self, raw=None) -> dict:
        raw = self.session.call("run_command", {"command": "library.info"}) if raw is None else raw
        info = result_object(raw)
        load = info.get("load")
        if (
            not {"persistent", "path", "photos", "lastError", "unsavedError", "unsavedOps", "settingsWarnings", "load"}
            <= set(info)
            or info.get("persistent") is not True
            or info.get("path") != str(self.owned_library.library)
            or type(info.get("photos")) is not int
            or info["photos"] != len(self._ids)
            or info.get("lastError") is not None
            or info.get("unsavedError") is not None
            or type(info.get("unsavedOps")) is not int
            or info["unsavedOps"] != 0
            or info.get("settingsWarnings") != []
            or not isinstance(load, dict)
            or not {"damaged", "tornBytes", "created"} <= set(load)
            or type(load.get("created")) is not bool
            or load.get("damaged") is not None
            or type(load.get("tornBytes")) is not int
            or load["tornBytes"] != 0
        ):
            raise AdmissionError("native library is not the healthy owned persistent workflow")
        return {"native": raw, "info": info}

    def _ensure_ready(self):
        peer_state = self.session.state
        if peer_state in {"closed", "indeterminate"}:
            self.owned_library.revoke()
        if self.owned_library.state == "revoked":
            raise RuntimeError("the owned LightCraft workflow is closed or revoked; edits are not replayed")
        if not self._verified:
            try:
                self.session.list_tools()
                if self.session.server_info.get("version") != "0.14.0":
                    raise AdmissionError("native MCP version is outside the reviewed LightCraft0.14.0 profile")
                child = self.owned_library.verify_live_child(self.binary)
                info = self._check_info()
                self._phases.append({"phase": len(self._phases), "child": asdict(child), "library_info": info["info"]})
                self._verified = True
            except BaseException as original:
                self._invalidate("native startup, ownership or persistent-library verification failed")
                try:
                    self.session.close()
                except BaseException as cleanup:
                    raise original from cleanup
                raise
        else:
            try:
                self.owned_library.verify_live_child(self.binary)
            except BaseException:
                self._invalidate("owned child/lock identity changed")
                raise

    def _capture_settings(self, expected=None):
        raw = self.session.call("get_develop", {"id": next(iter(self._ids))})
        if self._phases:
            self._phases[-1]["last_settings_readback"] = copy.deepcopy(raw)
        settings = canonical_settings(result_object(raw))
        if expected is not None and settings_token(settings) != settings_token(expected):
            raise ValueError("native develop changed fields beyond the submitted exposure operation")
        return settings

    def list_tools(self):
        with self._lock:
            self._ensure_ready()
            return [dict(tool, adapter_callable=tool["name"] in REVIEWED_TOOLS) for tool in self.session.list_tools()]

    def describe_tool(self, name):
        with self._lock:
            self._ensure_ready()
            return dict(self.session.describe_tool(name), adapter_callable=name in REVIEWED_TOOLS)

    def stage_input(self, source, name=None):
        with self._lock:
            if self.session.state != "new" or self._staged:
                raise ValueError("this minimal workflow accepts one PNG staged before native startup")
            filename = png_name(name if name is not None else Path(source).name)
            receipt = self.workspace.stage(Path(source), filename)
            self._staged[filename] = receipt
            return copy.deepcopy(receipt)

    def _id(self, value):
        if type(value) is not int or value not in self._ids:
            raise ValueError("photo id must belong to this workflow's one imported original")
        return value

    def _prepare(self, name, arguments):
        if name not in REVIEWED_TOOLS:
            raise ValueError("native tool is discoverable but not callable in this reviewed profile")
        if name == "import":
            closed_arguments(arguments, {"paths"}, {"paths"})
            paths = arguments["paths"]
            if not isinstance(paths, list) or len(paths) != 1 or not isinstance(paths[0], str):
                raise ValueError("import requires exactly one staged logical PNG")
            filename = png_name(paths[0])
            if filename not in self._staged or self._import_attempted:
                raise ValueError("import accepts the staged original once; failed edits are not replayed")
            return {
                "paths": [str(self.workspace.inputs / filename)],
                "mode": "copy",
                "destination": str(self.owned_library.library / "Originals"),
                "organize": "flat",
            }
        if name in {"doc_inspect", "run_command"}:
            if name == "run_command":
                closed_arguments(arguments, {"command"}, {"command"})
                if arguments["command"] != "library.info":
                    raise ValueError("only the read-only library.info command is admitted")
            else:
                closed_arguments(arguments, set())
            return arguments
        if name == "query_photos":
            closed_arguments(arguments, {"offset", "limit"})
            if type(arguments.get("offset", 0)) is not int or arguments.get("offset", 0) != 0:
                raise ValueError("only the owned one-image view is admitted")
            if type(arguments.get("limit", 1)) is not int or arguments.get("limit", 1) != 1:
                raise ValueError("the minimal workflow queries one photo")
            return {"offset": 0, "limit": 1}
        if name == "get_develop":
            closed_arguments(arguments, {"id"}, {"id"})
            return {"id": self._id(arguments["id"])}
        if name == "set_develop":
            if self._edits >= 8:
                raise ValueError("the reviewed owned workflow accepts at most eight exposure edits")
            closed_arguments(arguments, {"id", "values"}, {"id", "values"})
            values = arguments["values"]
            if not isinstance(values, dict) or set(values) != {"light.exposure"}:
                raise ValueError("only the reviewed scalar exposure control is admitted")
            exposure = values["light.exposure"]
            if type(exposure) not in {int, float} or not math.isfinite(exposure) or not -2 <= exposure <= 2:
                raise ValueError("exposure must be finite and between -2 and2")
            return {"id": self._id(arguments["id"]), "values": {"light.exposure": exposure}}
        closed_arguments(arguments, {"id", "path"}, {"id", "path"})
        filename = png_name(arguments["path"])
        if filename in self._exports_attempted:
            raise ValueError("an export attempt always consumes its logical output name")
        return {
            "id": self._id(arguments["id"]),
            "path": str(self.workspace.export_path(filename)),
            "format": "png",
            "longEdge": 0,
            "bitDepth": 8,
            "colorSpace": "srgb",
            "metadata": "none",
            "addToPhotos": False,
            "hdr": False,
            "sharpen": "none",
        }

    def call(self, name, arguments=None):
        with self._lock:
            original = {} if arguments is None else copy.deepcopy(arguments)
            prepared = self._prepare(name, original)
            self._ensure_ready()
            if name == "import":
                self._import_attempted = True
            if name == "export":
                self._exports_attempted.add(original["path"])
            try:
                raw = self.session.call(name, prepared)
            except BaseException:
                if self.session.state == "indeterminate":
                    self.owned_library.revoke()
                raise
            output = {"native": raw, "validation": {"ok": True}}
            if raw.get("isError"):
                # Official NotSaved errors can leave the edit applied in memory
                # and queued for a later flush. A completed write error is not
                # a rollback guarantee and cannot authorize another export.
                if name in {"import", "set_develop", "export"}:
                    self._invalidate("completed native write failed; its library is not reused")
                return {
                    "native": raw,
                    "outcome": "native_error",
                    "validation": {"ok": False, "error": "completed native error"},
                }
            try:
                if name == "import":
                    imported = result_object(raw).get("imported")
                    if not isinstance(imported, list) or len(imported) != 1 or type(imported[0]) is not int:
                        raise ValueError("native import did not identify exactly one original")
                    self._ids.add(imported[0])
                    self.workspace.verify_copied_original(next(iter(self._staged.values())))
                    self._check_info()
                    self._settings.append(self._capture_settings())
                elif name == "set_develop":
                    expected = copy.deepcopy(self._settings[-1])
                    expected["light"]["exposure"] = original["values"]["light.exposure"]
                    self._settings.append(self._capture_settings(expected))
                    self._edits += 1
                elif name == "get_develop":
                    if settings_token(result_object(raw)) != settings_token(self._settings[-1]):
                        raise ValueError("native settings differ from this workflow's captured exposure state")
                elif name == "export":
                    output["receipt"] = self.workspace.publish(original["path"], next(iter(self._staged.values())))
                elif name == "run_command":
                    self._check_info(raw)
            except Exception as error:
                self._invalidate("native completed but output or persistence readback could not be verified")
                return {
                    "native": raw,
                    "outcome": "completed_unverified",
                    "validation": {"ok": False, "error": str(error)[:1500]},
                }
            return output

    def reopen_owned_library(self):
        with self._lock:
            self._ensure_ready()
            if len(self._ids) != 1:
                raise ValueError("reopen requires this workflow's completed one-image import")
            try:
                before = self._check_info()
                original = self.workspace.verify_copied_original(next(iter(self._staged.values())))
                settings = self._capture_settings(self._settings[-1])
                self._verified = False
                self.session.close()
                sealed = self.owned_library.seal_after_sdk_shutdown()
                catalog = validate_closed_catalog(
                    self.owned_library.closed_catalog(), next(iter(self._ids)), original, self._settings
                )
                self.owned_library.admit_fresh_reopen()
                self.session = self._new_session()
                self._ensure_ready()
                self.workspace.verify_copied_original(next(iter(self._staged.values())))
                self._capture_settings(settings)
                return {
                    "reopened": True,
                    "origin": "adapter_owned_lifecycle",
                    "native_catalog_tool": False,
                    "sealed": sealed,
                    "catalog": catalog,
                    "before": before["info"],
                    "phase": len(self._phases) - 1,
                }
            except BaseException as original:
                self.owned_library.revoke()
                try:
                    self.session.close()
                except BaseException as cleanup:
                    raise original from cleanup
                raise

    def close(self):
        with self._lock:
            self._verified = False
            self.owned_library.revoke()
            self.session.close()

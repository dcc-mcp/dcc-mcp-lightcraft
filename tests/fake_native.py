"""Real owned stdio/lock fixture for tests; not LightCraft vendor evidence."""

import argparse
import fcntl
import json
import os
import shutil
import sys
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("command", choices=["mcp"])
parser.add_argument("--headless", action="store_true")
parser.add_argument("--compact", action="store_true")
parser.add_argument("--library", type=Path, required=True)
args = parser.parse_args()
library = args.library
assert Path(os.environ["LIGHTCRAFT_CONFIG_DIR"]).parent == library.parent
lock = (library / "catalog.lock").open("a+b")
fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
owner = library / "catalog.lock.owner"
owner.write_text(json.dumps({"pid": os.getpid(), "version": "0.14.0", "program": "LightCraft"}))
catalog = library / "catalog.log"
snapshot = library / "catalog.snap"
created = not snapshot.exists()
if snapshot.exists():
    saved = json.loads(snapshot.read_text())["catalog"]["photos"]["1"]
    state = {"photo": saved["file_name"], "exposure": saved["develop"]["light"]["exposure"]}
else:
    state = {"photo": None, "exposure": 0.0}
properties = {
    "doc_inspect": {},
    "query_photos": {"offset": {"type": "integer"}, "limit": {"type": "integer"}},
    "get_develop": {"id": {"type": "integer"}},
    "set_develop": {"id": {"type": "integer"}, "values": {"type": "object"}},
    "import": {key: {} for key in ("paths", "mode", "destination", "organize")},
    "export": {
        key: {}
        for key in (
            "id",
            "path",
            "format",
            "longEdge",
            "bitDepth",
            "colorSpace",
            "metadata",
            "addToPhotos",
            "hdr",
            "sharpen",
        )
    },
    "run_command": {"command": {"type": "string"}},
    "unreviewed_model_download": {"url": {"type": "string"}},
}


def info():
    return {
        "persistent": True,
        "path": str(library),
        "photos": int(state["photo"] is not None),
        "lastError": None,
        "unsavedError": None,
        "unsavedOps": 0,
        "settingsWarnings": [],
        "load": {"created": created, "damaged": None, "tornBytes": 0},
    }


def execute(name, values):
    if name == "run_command":
        assert values == {"command": "library.info"}
        return info()
    if name == "import":
        assert values["mode"] == "copy" and values["organize"] == "flat"
        source = Path(values["paths"][0])
        destination = Path(values["destination"])
        assert destination == library / "Originals"
        destination.mkdir()
        shutil.copyfile(source, destination / source.name)
        state["photo"] = source.name
        return {"imported": [1]}
    if name == "set_develop":
        state["exposure"] = values["values"]["light.exposure"]
    if name in {"set_develop", "get_develop"}:
        return {"process": 2, "light": {"exposure": float(state["exposure"])}}
    if name == "export":
        shutil.copyfile(library / "Originals" / state["photo"], values["path"])
        return {"path": values["path"], "width": 8, "height": 6}
    if name == "query_photos":
        return {"total": 1, "photos": [{"id": 1, "width": 8, "height": 6}]}
    if name == "doc_inspect":
        return info()
    raise ValueError("not implemented by this fixture")


try:
    for line in sys.stdin:
        request = json.loads(line)
        if "id" not in request:
            continue
        method, params = request["method"], request.get("params", {})
        if method == "initialize":
            result = {
                "protocolVersion": "2025-06-18",
                "serverInfo": {"name": "lightcraft", "version": "0.14.0"},
                "capabilities": {"tools": {}},
            }
        elif method == "tools/list":
            result = {
                "tools": [
                    {
                        "name": name,
                        "inputSchema": {"type": "object", "properties": allowed, "additionalProperties": False},
                    }
                    for name, allowed in properties.items()
                ]
            }
        elif method == "tools/call":
            try:
                value = execute(params["name"], params.get("arguments", {}))
                catalog.write_text(json.dumps(state))
                result = {
                    "content": [{"type": "text", "text": json.dumps(value)}],
                    "structuredContent": value,
                    "isError": False,
                }
            except Exception as exc:
                result = {"content": [{"type": "text", "text": str(exc)}], "isError": True}
        else:
            result = {}
        print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), flush=True)
finally:
    photos = {}
    if state["photo"] is not None:
        photos["1"] = {
            "id": 1,
            "file_name": state["photo"],
            "source": {"type": "file", "path": str(library / "Originals" / state["photo"])},
            "kind": "image",
            "format": "png",
            "width": 8,
            "height": 6,
            "deleted": False,
            "versions": [],
            "history": [],
            "develop": {"process": 2, "light": {"exposure": float(state["exposure"])}},
        }
    snapshot.write_text(
        json.dumps(
            {
                "format": "lightcraft-catalog",
                "version": 9,
                "seq": 4,
                "catalog": {"photos": photos, "albums": {}, "next_photo": 2, "next_album": 1, "next_stack": 1},
            }
        )
    )
    catalog.write_bytes(b"")
    owner.unlink()
    lock.close()

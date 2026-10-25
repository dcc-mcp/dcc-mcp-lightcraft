"""A known Python-only ownership fixture; never a vendor qualification peer."""

import fcntl
import json
import os
import sys
from pathlib import Path

library, mode = Path(sys.argv[1]), sys.argv[2]
lock = (library / "catalog.lock").open("a+b")
if mode != "unlocked":
    fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
owner = {"pid": os.getpid(), "version": "0.14.0", "program": "LightCraft"}
if mode == "parent-owner":
    owner["pid"] = os.getppid()
if mode == "wrong-version":
    owner["version"] = "0.13.0"
(library / "catalog.lock.owner").write_text(json.dumps(owner), encoding="utf-8")
(library / "catalog.log").write_bytes(b"fixture-only persistent bytes\n")
print("ready", flush=True)
sys.stdin.readline()
# Match the official v0.14 LibraryLock::drop: remove this child's owner
# metadata before releasing its lock. Never delete catalog.lock itself.
(library / "catalog.lock.owner").unlink()
lock.close()

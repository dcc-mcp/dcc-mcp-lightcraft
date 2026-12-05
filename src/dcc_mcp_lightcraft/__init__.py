"""LightCraft adapter for DCC-MCP.

LightCraft has no embedded Python interpreter, so unlike the Maya, Blender or
Houdini adapters this package never runs inside the host. It drives LightCraft
from an external process over two surfaces:

* ``lightcraft-cli`` -- headless subprocess; the primary path, and the only one
  that works without a window.
* the desktop app's loopback control channel -- started with
  ``lightcraft --control <port>``, unauthenticated and bound to loopback, used
  only for actions that need the live UI.

Both are optional at import time. Nothing here imports a host module, so skill
discovery and ``--help`` work on a machine where LightCraft is not installed.
"""

from .__version__ import __version__
from .actions import ADAPTER_ACTIONS
from .server import LightCraftMcpServer, start_server, stop_server

__all__ = [
    "ADAPTER_ACTIONS",
    "LightCraftMcpServer",
    "__version__",
    "start_server",
    "stop_server",
]

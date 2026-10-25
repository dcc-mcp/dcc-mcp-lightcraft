"""Independent LightCraft adapter candidate using public Core and the official MCP SDK."""

__version__ = "0.1.0.dev0"

from .library import AdmissionError, OwnedLibrary

__all__ = ["AdmissionError", "OwnedLibrary"]


def __getattr__(name):
    if name == "LightCraftMcpServer":
        from .server import LightCraftMcpServer

        return LightCraftMcpServer
    raise AttributeError(name)

"""Environment variables the adapter honours.

This module exists so that the transport layer can read configuration without
importing the server: the server imports the transports, so a transport that
imported the server back would be circular. Keeping the names here lets both
sides share one definition.

The control channel is intentionally unauthenticated upstream. LightCraft binds
it to loopback only and documents that the port must be enabled only when
needed, so this adapter never invents a token handshake: sending an unexpected
first frame to LightCraft's control server is rejected as a malformed request.
"""

from __future__ import annotations

import os

# Path to the ``lightcraft-cli`` binary, for installs where it is not on PATH.
ENV_CLI = "LIGHTCRAFT_CLI"

# Path to the desktop app binary, which hosts the control channel.
ENV_APP = "LIGHTCRAFT_APP"

# The port the running app's control channel listens on. LightCraft takes this
# as ``--control <port>`` at launch (or the same value in
# ``LIGHTCRAFT_CONTROL_PORT``); there is no control file to re-read.
ENV_CONTROL_PORT = "LIGHTCRAFT_CONTROL_PORT"

# Optional override for LightCraft's settings directory. Upstream honours this
# to isolate preferences and logs; it does not change the default library path.
ENV_CONFIG_DIR = "LIGHTCRAFT_CONFIG_DIR"

# Optional library path override. ``lightcraft-cli run --library DIR`` and
# ``--demo`` are the headless equivalents; this variable is read by the host
# wrapper when opening a scratch library for introspection.
ENV_LIBRARY = "LIGHTCRAFT_LIBRARY"


def cli_path() -> str | None:
    """Return the configured CLI path, or ``None`` to fall back to discovery."""
    return os.environ.get(ENV_CLI)


def app_path() -> str | None:
    """Return the configured desktop app path, or ``None``."""
    return os.environ.get(ENV_APP)


def control_port() -> str | None:
    """Return the configured control port, or ``None``."""
    return os.environ.get(ENV_CONTROL_PORT)


def config_dir() -> str | None:
    """Return the configured settings-directory override, or ``None``."""
    return os.environ.get(ENV_CONFIG_DIR)


def library() -> str | None:
    """Return the configured library path override, or ``None``."""
    return os.environ.get(ENV_LIBRARY)

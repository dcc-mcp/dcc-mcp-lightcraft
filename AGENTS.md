# LightCraft independent adapter candidate

Keep this product independent. Do not import or modify dcc-mcp-craft, create
a shared runtime framework or add a publisher. Public Core and the official
MCP SDK own service/transport. Remote repository/CI setup belongs to the root
after source/tests freeze; no public namespace or publication is implied.

Only a fresh library created by this process is admissible. Never accept an
arbitrary library path, delete catalog.lock, attach to a running application,
read shared user profiles or take over another process. Linux /proc reads and
lock probes are limited to the adapter's own test/vendor child and library.

No vendor binary is installed or run by local tests. Tests may start their
own explicitly created Python fixture child. Code and technical docs are in
English; preserve accurate prototype/unqualified labels until actual CI runs.

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_lightcraft.server import dispatch


@skill_entry
def main():
    return dispatch("reopen_owned_library")

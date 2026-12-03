"""Fixed entrypoint for one bounded headless command batch."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_lightcraft.capability_dispatch import dispatch


@skill_entry
def main(**params):
    return dispatch("execute_lightcraft_command_batch", params)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)

"""MCP (stdio) server exposing PseudoCheck as the agent's only tool.

The QQ agent gets this tool *instead of* a shell: whatever a student sends,
the model can only compile pseudocode and run it in the bounded runner.

    python -m pseudocheck.mcp_server

Requires the ``mcp`` package (installed with QwenPaw / AgentScope).
"""
from __future__ import annotations

import sys

from mcp.server.fastmcp import FastMCP

from . import __version__, checker, compiler_bridge, safety

server = FastMCP("pseudocheck")


@server.tool()
def check_pseudocode(
    code: str,
    inputs: list[str] | None = None,
    files: dict[str, str] | None = None,
) -> dict:
    """Compile Cambridge (CAIE 9618) pseudocode to Python and run it safely.

    Use this for every piece of pseudocode the student sends; never judge or
    run pseudocode yourself.

    Args:
        code: the pseudocode exactly as the student wrote it (after reading a photo).
        inputs: values the student types, one per INPUT executed, in order. For a lone
            FUNCTION/PROCEDURE, the first values are its arguments in parameter order.
            Leave empty on the first call.
        files: optional text files to create before running (name -> content), for
            programs that use OPENFILE / READFILE.

    Returns JSON. Send its `report` to the student and follow its `instruction`.
    `action` is one of: syntax_error, need_input, need_params, executed,
    compile_only, invalid_request.
    """
    return checker.check(code, inputs, files)


def main() -> None:
    print(f"pseudocheck {__version__}: compiler {compiler_bridge.compiler_version()} "
          f"at {compiler_bridge.compiler_root()}", file=sys.stderr)
    safety.runner_is_contained()  # check once at start-up, logged to stderr
    server.run()


if __name__ == "__main__":
    main()

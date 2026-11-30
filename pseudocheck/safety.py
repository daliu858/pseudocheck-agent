"""PseudoCheck's own safety layer, independent of the compiler version.

Strangers on QQ write the code this agent runs, so it does not rely on the
compiler alone:

1. ``identifier_violations`` -- names must start with a letter (9618 guide
   2.3).  Python's ``__dunder__`` attributes, the usual way out of a
   restricted ``exec``, all start with an underscore, so such programs are
   refused before anything runs, whatever the compiler accepted.
2. ``runner_is_contained`` -- once per process, a known escape is tried
   inside the compiler's runner.  If it is not blocked (an older or changed
   compiler checkout), PseudoCheck compiles but does not run programs.
"""
from __future__ import annotations

import functools
from pathlib import Path
import sys
import tempfile

from .compiler_bridge import Compilation, Diagnostic, run_python

# Reaches the os module through object.__subclasses__(), then tries file
# access outside the workspace and process creation.  A contained runner
# stops it with an error; an open one prints ESCAPED.
_ESCAPE_PROBE = """\
found = [c for c in ().__class__.__base__.__subclasses__() if c.__name__ == '_wrap_close']
if not found:
    print('INCONCLUSIVE')
else:
    os_globals = found[0].__init__.__globals__
    os_globals['listdir']('..')
    os_globals['system']('exit 0')
    print('ESCAPED')
"""


def identifier_violations(compilation: Compilation) -> list[Diagnostic]:
    """Errors for names that do not start with a letter, unless already reported."""
    reported = {(d.line, d.column) for d in compilation.errors}
    violations = []
    for spelling, line, column in compilation.identifiers:
        if spelling[:1] == "_" and (line, column) not in reported:
            violations.append(Diagnostic(
                "error", line, column,
                f"Identifier '{spelling}' must start with a letter.",
                "Remove the leading underscore.",
            ))
    return violations


@functools.lru_cache(maxsize=1)
def runner_is_contained() -> bool:
    with tempfile.TemporaryDirectory(prefix="pseudocheck-probe-") as folder:
        result = run_python(_ESCAPE_PROBE, "", entrypoint=None, workspace=Path(folder),
                            timeout_seconds=5.0, max_output_bytes=4096)
    contained = "ESCAPED" not in result["stdout"] and "INCONCLUSIVE" not in result["stdout"]
    print(f"pseudocheck: runner containment check {'passed' if contained else 'FAILED'}",
          file=sys.stderr)
    return contained

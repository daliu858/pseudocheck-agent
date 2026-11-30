"""Turn compiler errors into the problems a beginner should look at.

Two habits of parser diagnostics confuse students:

* a token missing at the end of a line is reported on the *next* line, where
  the parser noticed it -- ``relocate`` moves it back;
* one mistake produces more errors after it, because the parser resumes in
  the wrong place -- ``knock-on`` errors.  When the first error is a missing
  token, PseudoCheck inserts it, compiles again and marks every later error
  that disappears.  A block's closing keyword reported as unexpected after
  an earlier error (ENDIF, NEXT...) is marked as well.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import re
from typing import Callable

from .compiler_bridge import Diagnostic

_MISSING_TOKEN = re.compile(r"^Expected '([^']+)'")
_STRAY_CLOSER = re.compile(r"^Unexpected token '([A-Z]+)' at start of statement")
_BLOCK_OPENERS = {
    "ENDIF": "IF", "ELSE": "IF", "ENDWHILE": "WHILE", "NEXT": "FOR",
    "UNTIL": "REPEAT", "ENDCASE": "CASE", "OTHERWISE": "CASE",
    "ENDPROCEDURE": "PROCEDURE", "ENDFUNCTION": "FUNCTION",
    "ENDTYPE": "TYPE", "ENDCLASS": "CLASS",
}
_KNOCK_ON = "probably caused by the error above; fix that first"


@dataclass(frozen=True)
class Problem:
    diagnostic: Diagnostic
    knock_on: bool = False  # probably caused by an earlier error

    def as_dict(self) -> dict:
        d = self.diagnostic
        return {"line": d.line, "column": d.column, "message": d.message,
                "suggestion": d.suggestion, "knock_on": self.knock_on}


def explain(errors: list[Diagnostic], source: str,
            compile_errors: Callable[[str], list[Diagnostic]] | None = None) -> list[Problem]:
    """``compile_errors(source)`` enables knock-on detection by trial repair."""
    if not errors:
        return []
    lines = source.split("\n")
    repaired = _errors_after_repair(errors[0], lines, compile_errors)

    problems = []
    for index, error in enumerate(errors):
        if index == 0:
            knock_on = False
        elif repaired is not None:  # trial repair tells us exactly
            knock_on = (error.line, error.message) not in repaired
        else:  # fall back to the common case: a block's closing keyword
            knock_on = _stray_closer(error) is not None
        problems.append(_present(relocate(error, lines), knock_on))
    return problems


def _present(error: Diagnostic, knock_on: bool) -> Problem:
    stray = _stray_closer(error)
    if stray:
        closer, opener = stray
        message = f"{closer} has no matching {opener}"
    else:
        message = error.message.rstrip(".")
    if knock_on:
        return Problem(replace(error, message=f"{message} - {_KNOCK_ON}.", suggestion=None), True)
    if stray:
        return Problem(replace(error, message=f"{message}.",
                               suggestion=f"Check the {opener} line above it, or remove this {closer}."))
    return Problem(error)


def _stray_closer(error: Diagnostic) -> tuple[str, str] | None:
    """(closer, opener) if the error is a block's closing keyword out of place."""
    match = _STRAY_CLOSER.match(error.message)
    if match and match.group(1) in _BLOCK_OPENERS:
        return match.group(1), _BLOCK_OPENERS[match.group(1)]
    return None


def relocate(error: Diagnostic, lines: list[str]) -> Diagnostic:
    """``Expected 'THEN'`` reported on the first word of line N belongs to line N-1."""
    if not _MISSING_TOKEN.match(error.message) or not 1 < error.line <= len(lines):
        return error
    current = lines[error.line - 1]
    if error.column != len(current) - len(current.lstrip()) + 1:
        return error
    previous = error.line - 1
    while previous > 0 and _blank_or_comment(lines[previous - 1]):
        previous -= 1
    if previous == 0:
        return error
    text = lines[previous - 1]
    return replace(error, line=previous, column=len(text.rstrip()) + 1, source_line=text,
                   message=error.message.rstrip(".") + " (at the end of this line).")


def _errors_after_repair(original: Diagnostic, lines: list[str],
                         compile_errors) -> set[tuple[int, str]] | None:
    """Fix the first error the obvious way, compile again, return what is left."""
    patched = _trial_repair(original, lines) if compile_errors else None
    if patched is None:
        return None
    try:
        return {(e.line, e.message) for e in compile_errors("\n".join(patched))}
    except Exception:
        return None


def _trial_repair(error: Diagnostic, lines: list[str]) -> list[str] | None:
    """Insert a missing token, or blank a stray closing keyword's line.

    Line numbers are kept, so later errors can be compared by position.
    """
    patched = list(lines)
    missing = _MISSING_TOKEN.match(error.message)
    if missing:
        relocated = relocate(error, lines)
        if relocated is error:
            return None
        patched[relocated.line - 1] = patched[relocated.line - 1].rstrip() + " " + missing.group(1)
        return patched
    if _stray_closer(error) and 1 <= error.line <= len(lines):
        patched[error.line - 1] = ""
        return patched
    return None


def _blank_or_comment(line: str) -> bool:
    stripped = line.strip()
    return not stripped or stripped.startswith("//")

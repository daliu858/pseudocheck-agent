"""Check a student's pseudocode: compile it, decide the next step, run it.

``check(code, inputs, files)`` returns a JSON-ready dict.  Its ``action``
tells the chat model what happens next, and ``report`` is a plain-text
rendering ready to send on QQ (which shows Markdown literally):

``syntax_error``     compiler errors; nothing runs
``need_input``       the program reads INPUT; ask for the values
``need_params``      a lone FUNCTION/PROCEDURE; ask for test arguments
``executed``         it ran (``run_ok`` says whether it finished cleanly)
``compile_only``     compiled, but running is disabled (see safety.py)
``invalid_request``  the request itself is unusable (empty, too long...)
"""
from __future__ import annotations

import ast
from pathlib import Path
import re
import tempfile

from . import compiler_bridge, safety
from .analysis import Entrypoint, find_entrypoint, input_variables
from .compiler_bridge import Compilation, Diagnostic

MAX_SOURCE_CHARS = 20_000
MAX_INPUT_VALUES = 200
MAX_INPUT_VALUE_CHARS = 1_000
MAX_FILES = 5
MAX_FILE_CHARS = 32_000
MAX_FILE_NAME_CHARS = 64
TIMEOUT_SECONDS = 3.0
MAX_OUTPUT_BYTES = 16 * 1024
# What fits comfortably in one QQ message.
REPORT_MAX_LINES = 40
REPORT_MAX_CHARS = 1_500

_SEND_REPORT = "Send `report` to the student unchanged, then add"


def check(code: str, inputs: list | None = None, files: dict | None = None) -> dict:
    """Compile ``code`` and run it when it needs nothing more from the student.

    ``inputs``: values typed at the keyboard, one per INPUT executed, in
    order; for a lone FUNCTION/PROCEDURE the first ones are its arguments.
    ``files``: text files (name -> content) created before the run.
    """
    problem = _validate(code, inputs, files)
    if problem:
        return {"action": "invalid_request", "error": problem,
                "report": f"⚠️ {problem}",
                "instruction": "Tell the student what is wrong with the request, in one sentence."}

    try:
        compilation = compiler_bridge.compile_source(code)
    except Exception as exc:  # a compiler crash must not take the tool down
        compilation = Compilation(None, "", (Diagnostic(
            "error", 1, 1, f"Compiler failed safely: {type(exc).__name__}: {exc}",
            "Reduce the code to a minimal example."),), ())
    errors = compilation.errors + safety.identifier_violations(compilation)
    if errors or compilation.ast is None:
        return _syntax_error(errors, compilation.warnings)

    entrypoint = find_entrypoint(compilation.ast)
    variables = input_variables(compilation.ast)
    values = [str(v) for v in (inputs or [])]
    if entrypoint and entrypoint.parameters and not values:
        return _need_params(entrypoint, compilation)
    if variables and not values:
        return _need_input(variables, compilation)

    python = _program_part(compilation.python)
    if not safety.runner_is_contained():
        return _result("compile_only", compilation, python=python, report=_join([
            "✅ Syntax is valid.", _warnings_text(compilation.warnings),
            "🐍 Python:", _clip(python),
            "(Running programs is switched off on this bot right now.)"]),
            instruction=f"{_SEND_REPORT} one sentence: running is temporarily disabled.")

    run, files_after = _run(compilation.python, values, entrypoint, files,
                            reads_files="OPENFILE" in code.upper())
    keyboard = values[len(entrypoint.parameters) if entrypoint else 0:]
    output = _echo_inputs(run["stdout"], keyboard)
    run_ok = run["exitCode"] == 0 and not run["timedOut"]
    runtime_error = None if run_ok else _runtime_error(run)
    return _result(
        "executed", compilation, python=python,
        run_ok=run_ok, output=output, runtime_error=runtime_error,
        timed_out=run["timedOut"], truncated=run["truncated"], files_after=files_after,
        report=_executed_report(compilation, python, output, run, runtime_error, files_after),
        instruction=(f"{_SEND_REPORT} at most two short sentences on what the program does."
                     if run_ok else
                     f"{_SEND_REPORT} a plain-words explanation of the runtime error and one fix."),
    )


# ── results ──

def _result(action: str, compilation: Compilation, **fields) -> dict:
    return {
        "action": action,
        "warnings": [_diagnostic_dict(w) for w in compilation.warnings],
        **fields,
    }


def _syntax_error(errors: list[Diagnostic], warnings: list[Diagnostic]) -> dict:
    if not errors:  # no AST but no diagnostic: should not happen, but say something useful
        errors = [Diagnostic("error", 1, 1, "The program could not be parsed.")]
    lines = [f"❌ {len(errors)} error{'s' if len(errors) != 1 else ''}:"]
    for error in errors:
        lines.extend(_diagnostic_lines(error))
    if warnings:
        lines.append(_warnings_text(warnings))
    return {
        "action": "syntax_error",
        "errors": [_diagnostic_dict(e) for e in errors],
        "warnings": [_diagnostic_dict(w) for w in warnings],
        "report": "\n".join(lines),
        "instruction": (f"{_SEND_REPORT} a corrected version of only the wrong lines. "
                        "Do not run the code and do not show Python."),
    }


def _need_params(entrypoint: Entrypoint, compilation: Compilation) -> dict:
    params = "\n".join(f"  {p.name} : {p.type}" for p in entrypoint.parameters)
    return _result(
        "need_params", compilation,
        entrypoint=entrypoint.runner_payload(),
        report=(f"✅ Syntax is valid.\n{entrypoint.signature()} is never called, so "
                f"give me a test value for each parameter:\n{params}"),
        instruction=(f"{_SEND_REPORT} nothing else. When the student answers, call "
                     "check_pseudocode again with the same code and the values as `inputs`, "
                     "in parameter order."),
    )


def _need_input(variables: list[str], compilation: Compilation) -> dict:
    return _result(
        "need_input", compilation,
        input_vars=variables,
        report=("✅ Syntax is valid.\nThe program reads INPUT into: "
                f"{', '.join(variables)}\nSend the values to type, in order "
                "(a loop may need several), e.g. 5, 10, -1"),
        instruction=(f"{_SEND_REPORT} nothing else. When the student answers, split the values "
                     "(commas, spaces or new lines) and call check_pseudocode again with the "
                     "same code and them as `inputs`."),
    )


def _executed_report(compilation, python, output, run, runtime_error, files_after) -> str:
    seconds = run.get("elapsedMs", 0) / 1000
    if runtime_error:
        head = f"⚠️ Stopped with an error: {runtime_error}"
    else:
        head = f"✅ Ran successfully ({seconds:.2f} s)."
    parts = [head, _warnings_text(compilation.warnings), "🐍 Python:", _clip(python),
             "▶️ Output:", _clip(output.rstrip("\n")) or "(no output)"]
    if run["truncated"]:
        parts.append("(Output was cut off at the size limit.)")
    for name, content in files_after.items():
        parts.extend([f"📄 {name}:", _clip(content.rstrip("\n")) or "(empty)"])
    return _join(parts)


def _join(parts: list[str]) -> str:
    return "\n".join(part for part in parts if part)


def _diagnostic_lines(diagnostic: Diagnostic) -> list[str]:
    lines = [f"Line {diagnostic.line}: {diagnostic.message}"]
    if diagnostic.source_line and diagnostic.source_line.strip():
        lines.append(f"  > {diagnostic.source_line.strip()}")
    if diagnostic.suggestion:
        lines.append(f"  💡 {diagnostic.suggestion}")
    return lines


def _warnings_text(warnings: list[Diagnostic]) -> str:
    if not warnings:
        return ""
    lines = ["⚠️ Warnings:"]
    for warning in warnings:
        lines.extend(_diagnostic_lines(warning))
    return "\n".join(lines)


def _diagnostic_dict(d: Diagnostic) -> dict:
    return {"line": d.line, "column": d.column, "message": d.message, "suggestion": d.suggestion}


def _clip(text: str) -> str:
    lines = text.split("\n")
    clipped = "\n".join(lines[:REPORT_MAX_LINES])[:REPORT_MAX_CHARS]
    hidden = len(text) - len(clipped)
    return clipped + (f"\n… ({hidden} more characters)" if hidden > 0 else "")


# ── running ──

def _run(python: str, values: list[str], entrypoint: Entrypoint | None,
         files: dict | None, reads_files: bool) -> tuple[dict, dict]:
    with tempfile.TemporaryDirectory(prefix="pseudocheck-") as folder:
        workspace = Path(folder)
        for name, content in (files or {}).items():
            (workspace / name).write_text(str(content), encoding="utf-8", newline="")
        stdin = "".join(v.replace("\r", "").replace("\n", " ") + "\n" for v in values)
        run = compiler_bridge.run_python(
            python, stdin,
            entrypoint=entrypoint.runner_payload() if entrypoint else None,
            workspace=workspace,
            timeout_seconds=TIMEOUT_SECONDS,
            max_output_bytes=MAX_OUTPUT_BYTES,
        )
        files_after = _read_files(workspace) if files is not None or reads_files else {}
    return run, files_after


# codegen emits input('Enter value (TYPE): ').  stdin is a pipe, so typed
# values are not echoed; put them back so the output reads like a terminal.
_INPUT_PROMPT = re.compile(r"Enter value \([A-Z]+\): ")


def _echo_inputs(output: str, values: list[str]) -> str:
    remaining = iter(values)

    def echo(match):
        value = next(remaining, None)
        return match.group(0) + ("" if value is None else value + "\n")

    return _INPUT_PROMPT.sub(echo, output).replace("\r\n", "\n")


def _runtime_error(run: dict) -> str:
    if run["timedOut"]:
        return (f"stopped after {TIMEOUT_SECONDS:g} seconds - probably an infinite loop, "
                "or the program waits for more INPUT than was given")
    lines = [line for line in run["stderr"].strip().splitlines() if line.strip()]
    last = lines[-1] if lines else f"exit code {run['exitCode']}"
    if last.startswith("EOFError"):
        return "the program asked for more INPUT values than were given"
    return last[:300]


def _read_files(workspace: Path) -> dict:
    contents = {}
    for path in sorted(workspace.iterdir())[:MAX_FILES * 2]:
        if path.is_file():
            contents[path.name] = path.read_text(encoding="utf-8", errors="replace")[:MAX_FILE_CHARS]
    return contents


def _program_part(python: str) -> str:
    """Drop the runtime helpers (``_caie_*``) codegen puts before every program."""
    try:
        body = ast.parse(python).body
    except SyntaxError:
        return python
    for node in body:
        if isinstance(node, (ast.Import, ast.ImportFrom)) and all(
                (alias.asname or alias.name).startswith("_") for alias in node.names):
            continue
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name.lower().startswith("_caie"):
            continue
        return "\n".join(python.splitlines()[node.lineno - 1:]).strip("\n")
    return python


# ── request validation ──

def _validate(code, inputs, files) -> str | None:
    if not isinstance(code, str) or not code.strip():
        return "The code is empty."
    if len(code) > MAX_SOURCE_CHARS:
        return f"The code is longer than {MAX_SOURCE_CHARS} characters."
    if inputs is not None:
        if not isinstance(inputs, list) or len(inputs) > MAX_INPUT_VALUES:
            return f"Give at most {MAX_INPUT_VALUES} input values."
        if any(len(str(v)) > MAX_INPUT_VALUE_CHARS for v in inputs):
            return f"Each input value must be at most {MAX_INPUT_VALUE_CHARS} characters."
    if files is not None:
        if not isinstance(files, dict) or len(files) > MAX_FILES:
            return f"Give at most {MAX_FILES} files."
        for name, content in files.items():
            if (not isinstance(name, str) or not name or len(name) > MAX_FILE_NAME_CHARS
                    or Path(name).name != name or name in {".", ".."}):
                return f"Invalid file name: {name!r} (use a plain name such as data.txt)."
            if len(str(content)) > MAX_FILE_CHARS:
                return f"File {name} is longer than {MAX_FILE_CHARS} characters."
    return None

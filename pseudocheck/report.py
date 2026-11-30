"""Plain-text reports for students on QQ, which shows Markdown literally.

Rendering only: ``checker`` decides what happened and ``diagnosis`` which
errors matter; this module decides how it reads on a phone.
"""
from __future__ import annotations

from .analysis import Entrypoint
from .compiler_bridge import Diagnostic
from .diagnosis import Problem

# What fits comfortably in one QQ message.
MAX_LINES = 40
MAX_CHARS = 1_500


def syntax_errors(problems: list[Problem], warnings: list[Diagnostic]) -> str:
    primary = [p for p in problems if not p.knock_on]
    knock_ons = len(problems) - len(primary)
    lines = [f"❌ {len(primary)} error{'s' if len(primary) != 1 else ''}:"]
    for problem in primary:
        lines.extend(_diagnostic_lines(problem.diagnostic))
    if knock_ons:
        lines.append(f"(The compiler also reported {knock_ons} more error"
                     f"{'s' if knock_ons != 1 else ''} after this, probably caused by it.)")
    return join(lines + [warnings_text(warnings)])


def need_params(entrypoint: Entrypoint) -> str:
    params = "\n".join(f"  {p.name} : {p.type}" for p in entrypoint.parameters)
    return (f"✅ Syntax is valid.\n{entrypoint.signature()} is never called, so "
            f"give me a test value for each parameter:\n{params}")


def need_input(variables: list[str]) -> str:
    return ("✅ Syntax is valid.\nThe program reads INPUT into: "
            f"{', '.join(variables)}\nSend the values to type, in order "
            "(a loop may need several), e.g. 5, 10, -1")


def compile_only(python: str, warnings: list[Diagnostic]) -> str:
    return join(["✅ Syntax is valid.", warnings_text(warnings), "🐍 Python:", clip(python),
                 "(Running programs is switched off on this bot right now.)"])


def executed(*, python: str, output: str, warnings: list[Diagnostic], runtime_error: str | None,
             seconds: float, truncated: bool, files_after: dict) -> str:
    head = (f"⚠️ Stopped with an error: {runtime_error}" if runtime_error
            else f"✅ Ran successfully ({seconds:.2f} s).")
    parts = [head, warnings_text(warnings), "🐍 Python:", clip(python),
             "▶️ Output:", clip(output.rstrip("\n")) or "(no output)"]
    if truncated:
        parts.append("(Output was cut off at the size limit.)")
    for name, content in files_after.items():
        parts.extend([f"📄 {name}:", clip(content.rstrip("\n")) or "(empty)"])
    return join(parts)


def warnings_text(warnings: list[Diagnostic]) -> str:
    if not warnings:
        return ""
    lines = ["⚠️ Warnings:"]
    for warning in warnings:
        lines.extend(_diagnostic_lines(warning))
    return "\n".join(lines)


def _diagnostic_lines(diagnostic: Diagnostic) -> list[str]:
    lines = [f"Line {diagnostic.line}: {diagnostic.message}"]
    if diagnostic.source_line and diagnostic.source_line.strip():
        lines.append(f"  > {diagnostic.source_line.strip()}")
    if diagnostic.suggestion:
        lines.append(f"  💡 {diagnostic.suggestion}")
    return lines


def clip(text: str) -> str:
    clipped = "\n".join(text.split("\n")[:MAX_LINES])[:MAX_CHARS]
    hidden = len(text) - len(clipped)
    return clipped + (f"\n… ({hidden} more characters)" if hidden > 0 else "")


def join(parts: list[str]) -> str:
    return "\n".join(part for part in parts if part)

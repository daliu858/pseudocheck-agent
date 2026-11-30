"""The only module that imports the PRISM compiler.

PseudoCheck does not vendor the compiler: it imports a checkout of
https://github.com/daliu858/pseudocode-translator, found through the
``PSEUDOCODE_COMPILER_ROOT`` environment variable or a sibling folder named
``pseudocode-translator``.  Everything else in this package talks to the
compiler through the small surface below, so a change in that repository
needs at most a change here.
"""
from __future__ import annotations

from dataclasses import dataclass
import contextlib
import importlib
import os
from pathlib import Path
import sys

ENV_VAR = "PSEUDOCODE_COMPILER_ROOT"
_PACKAGE_ROOT = Path(__file__).resolve().parent.parent


def compiler_root() -> Path:
    """Where the pseudocode-translator checkout is."""
    configured = os.environ.get(ENV_VAR)
    candidates = [Path(configured)] if configured else [
        _PACKAGE_ROOT.parent / "pseudocode-translator",
        _PACKAGE_ROOT / "pseudocode-translator",
    ]
    for candidate in candidates:
        if (candidate / "compiler.py").is_file():
            return candidate.resolve()
    tried = ", ".join(str(c) for c in candidates)
    raise ImportError(
        f"pseudocode-translator not found (tried {tried}). Clone "
        "https://github.com/daliu858/pseudocode-translator and set "
        f"{ENV_VAR} to its folder.")


def _import_compiler():
    root = str(compiler_root())
    if root not in sys.path:
        sys.path.insert(0, root)
    return importlib.import_module("compiler"), importlib.import_module("ide.runner")


_compiler, _runner = _import_compiler()

# AST classes the analysis needs; all are re-exported by the compiler facade.
ast_nodes = _compiler
ERROR = _compiler.ErrorSeverity.ERROR


@dataclass(frozen=True)
class Diagnostic:
    severity: str  # "error" | "warning"
    line: int
    column: int
    message: str
    suggestion: str | None = None
    source_line: str | None = None

    @property
    def is_error(self) -> bool:
        return self.severity == "error"


@dataclass(frozen=True)
class Compilation:
    ast: object | None
    python: str
    diagnostics: tuple[Diagnostic, ...]
    identifiers: tuple[tuple[str, int, int], ...]  # (spelling, line, column)

    @property
    def errors(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if d.is_error]

    @property
    def warnings(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if not d.is_error]

    @property
    def ok(self) -> bool:
        return self.ast is not None and not self.errors


def compile_source(source: str) -> Compilation:
    """Compile pseudocode with the PRISM compiler.

    The compiler is not expected to print, but stdout belongs to the MCP
    protocol, so anything it prints goes to stderr.
    """
    with contextlib.redirect_stdout(sys.stderr):
        tokens, ast, python, errors = _compiler.compile_pseudocode(source)
    return Compilation(
        ast=ast,
        python=python or "",
        diagnostics=tuple(
            Diagnostic(
                "error" if e.severity == ERROR else "warning",
                int(e.line or 1), int(e.column or 1), e.message,
                e.suggestion, e.source_line,
            )
            for e in errors
        ),
        identifiers=tuple(
            (str(t.value), t.line, t.column)
            for t in tokens
            if t.type.name in ("IDENTIFIER", "UNKNOWN") and isinstance(t.value, str)
        ),
    )


def run_python(python: str, stdin: str, *, entrypoint: dict | None, workspace: Path,
               timeout_seconds: float, max_output_bytes: int) -> dict:
    """Run generated Python in PRISM's bounded child process (``ide.runner``)."""
    return _runner.execute_python(
        python, stdin,
        entrypoint=entrypoint,
        timeout_seconds=timeout_seconds,
        max_output_bytes=max_output_bytes,
        workspace=workspace,
    )


def compiler_version() -> str:
    """Short git revision of the compiler checkout, for logs and /health."""
    head = compiler_root() / ".git" / "HEAD"
    try:
        ref = head.read_text(encoding="utf-8").strip()
        if ref.startswith("ref: "):
            ref_file = compiler_root() / ".git" / ref[5:]
            if ref_file.is_file():
                return ref_file.read_text(encoding="utf-8").strip()[:7]
            return ref[5:]
        return ref[:7]
    except OSError:
        return "unknown"

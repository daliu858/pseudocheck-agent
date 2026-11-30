"""Facts about a parsed program that decide what to ask the student.

* ``find_entrypoint`` -- is the program a lone FUNCTION/PROCEDURE that only
  runs when someone calls it with test arguments?
* ``input_variables`` -- which variables does it read with INPUT?

Built only on the AST classes the compiler exports publicly.
"""
from __future__ import annotations

from dataclasses import dataclass

from .compiler_bridge import ast_nodes as n

# Statements that only declare things: a program made of these plus one
# subroutine has nothing to run unless the subroutine is called for it.
_DECLARATIONS = (
    n.DeclarationNode, n.ConstantNode, n.RecordTypeNode, n.EnumTypeNode,
    n.PointerTypeNode, n.SetTypeNode, n.DefineNode, n.ClassNode,
)


@dataclass(frozen=True)
class Parameter:
    name: str
    type: str = "STRING"
    pass_by: str = "BYVAL"


@dataclass(frozen=True)
class Entrypoint:
    name: str
    is_function: bool
    parameters: tuple[Parameter, ...]
    return_type: str | None = None

    @property
    def kind(self) -> str:
        return "FUNCTION" if self.is_function else "PROCEDURE"

    def signature(self) -> str:
        params = ", ".join(f"{p.name} : {p.type}" for p in self.parameters)
        returns = f" RETURNS {self.return_type}" if self.is_function else ""
        return f"{self.kind} {self.name}({params}){returns}"

    def runner_payload(self) -> dict:
        """The shape PRISM's runner expects for calling the subroutine."""
        return {
            "name": self.name,
            "kind": self.kind.lower(),
            "parameters": [
                {"name": p.name, "type": p.type, "passBy": p.pass_by}
                for p in self.parameters
            ],
            "returnType": self.return_type,
        }


def find_entrypoint(ast) -> Entrypoint | None:
    if ast is None:
        return None
    subroutines = []
    for statement in ast.statements:
        if isinstance(statement, (n.FunctionDefNode, n.ProcedureNode)):
            subroutines.append(statement)
        elif not isinstance(statement, _DECLARATIONS):
            return None  # something else runs, so the program is self-contained
    if len(subroutines) != 1:
        return None
    routine = subroutines[0]
    is_function = isinstance(routine, n.FunctionDefNode)
    return Entrypoint(
        name=routine.name,
        is_function=is_function,
        parameters=tuple(
            Parameter(p["name"], p.get("type", "STRING"), p.get("pass_by", "BYVAL"))
            for p in routine.params
        ),
        return_type=routine.return_type if is_function else None,
    )


def input_variables(ast) -> list[str]:
    """Variables read by INPUT, in source order, without duplicates."""
    found: list[str] = []

    def visit(node) -> None:
        if isinstance(node, n.InputNode):
            name = _variable_name(node.identifier)
            if name not in found:
                found.append(name)
            return
        for child in vars(node).values():
            for item in child if isinstance(child, list) else (child,):
                if hasattr(item, "__dict__"):
                    visit(item)

    for statement in getattr(ast, "statements", []):
        visit(statement)
    return found


def _variable_name(target) -> str:
    """``a`` for INPUT targets ``a``, ``a[i]`` and ``a.field``."""
    name = getattr(target, "name", None)
    if isinstance(name, str):
        return name
    for attribute in ("identifier", "obj"):
        inner = getattr(target, attribute, None)
        if inner is not None:
            return _variable_name(inner)
    return type(target).__name__

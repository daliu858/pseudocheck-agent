"""Tests for the program facts PseudoCheck derives from the AST."""
from __future__ import annotations

import unittest

from pseudocheck.analysis import find_entrypoint, input_variables
from pseudocheck.compiler_bridge import compile_source


def parse(code: str):
    compilation = compile_source(code)
    assert compilation.ok, compilation.errors
    return compilation.ast


class EntrypointTests(unittest.TestCase):
    def test_lone_procedure_with_byref(self):
        entrypoint = find_entrypoint(parse(
            "PROCEDURE Swap(BYREF a : INTEGER, b : INTEGER)\n  OUTPUT a\nENDPROCEDURE"))
        self.assertEqual(entrypoint.signature(), "PROCEDURE Swap(a : INTEGER, b : INTEGER)")
        self.assertEqual([p.pass_by for p in entrypoint.parameters], ["BYREF", "BYREF"])
        self.assertEqual(entrypoint.runner_payload()["kind"], "procedure")

    def test_declarations_do_not_count_as_running_code(self):
        entrypoint = find_entrypoint(parse(
            "CONSTANT Rate = 2\nFUNCTION Twice(n : INTEGER) RETURNS INTEGER\n"
            "  RETURN n * Rate\nENDFUNCTION"))
        self.assertTrue(entrypoint.is_function)
        self.assertEqual(entrypoint.return_type, "INTEGER")

    def test_a_called_function_is_not_an_entrypoint(self):
        self.assertIsNone(find_entrypoint(parse(
            "FUNCTION One() RETURNS INTEGER\n  RETURN 1\nENDFUNCTION\nOUTPUT One()")))

    def test_two_subroutines_are_not_an_entrypoint(self):
        self.assertIsNone(find_entrypoint(parse(
            "PROCEDURE A()\n  OUTPUT 1\nENDPROCEDURE\nPROCEDURE B()\n  OUTPUT 2\nENDPROCEDURE")))


class InputVariableTests(unittest.TestCase):
    def test_order_without_duplicates_including_arrays(self):
        ast = parse(
            "DECLARE n : INTEGER\nDECLARE a : ARRAY[1:3] OF INTEGER\nDECLARE i : INTEGER\n"
            "INPUT n\nFOR i <- 1 TO 3\n  INPUT a[i]\nNEXT i\nINPUT n")
        self.assertEqual(input_variables(ast), ["n", "a"])

    def test_no_input(self):
        self.assertEqual(input_variables(parse("OUTPUT 1")), [])


if __name__ == "__main__":
    unittest.main()

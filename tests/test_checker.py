"""Tests for the check_pseudocode tool (no QQ, LLM or MCP needed).

Needs a pseudocode-translator checkout: set PSEUDOCODE_COMPILER_ROOT or clone
it next to this repository.
"""
from __future__ import annotations

import unittest
from unittest import mock

from pseudocheck import checker, report, safety
from pseudocheck.compiler_bridge import Compilation

RUNNING_TOTAL = """\
DECLARE total : INTEGER
DECLARE value : INTEGER
total <- 0
INPUT value
WHILE value <> -1
    total <- total + value
    INPUT value
ENDWHILE
OUTPUT total"""

MAXIMUM = """\
FUNCTION Maximum(a : INTEGER, b : INTEGER) RETURNS INTEGER
    IF a > b THEN
        RETURN a
    ELSE
        RETURN b
    ENDIF
ENDFUNCTION"""


class CheckerTests(unittest.TestCase):
    def test_runs_a_straight_line_program(self):
        result = checker.check("DECLARE x : INTEGER\nx <- 6 * 7\nOUTPUT x")
        self.assertEqual(result["action"], "executed")
        self.assertTrue(result["run_ok"])
        self.assertEqual(result["output"].strip(), "42")
        self.assertTrue(result["python"].startswith("x = "))  # runtime helpers hidden
        self.assertIn("✅ Ran successfully", result["report"])
        self.assertIn("42", result["report"])

    def test_syntax_error_report_points_at_the_line_to_fix(self):
        result = checker.check("DECLARE x : INTEGER\nIF x > 1\n  OUTPUT x\nENDIF")
        self.assertEqual(result["action"], "syntax_error")
        self.assertIn("Line 2: Expected 'THEN'", result["report"])
        self.assertIn("> IF x > 1", result["report"])
        self.assertTrue(result["report"].startswith("❌ 1 error:"))  # ENDIF is a knock-on
        self.assertNotIn("A statement must start with", result["report"])
        self.assertNotIn("python", result)

    def test_input_is_asked_for_then_echoed(self):
        first = checker.check(RUNNING_TOTAL)
        self.assertEqual(first["action"], "need_input")
        self.assertEqual(first["input_vars"], ["value"])

        second = checker.check(RUNNING_TOTAL, ["3", "4", "-1"])
        self.assertEqual(second["output"].splitlines(), [
            "Enter value (INTEGER): 3",
            "Enter value (INTEGER): 4",
            "Enter value (INTEGER): -1",
            "7",
        ])

    def test_too_few_inputs_is_explained(self):
        code = "DECLARE a : INTEGER\nDECLARE b : INTEGER\nINPUT a\nINPUT b\nOUTPUT a + b"
        result = checker.check(code, ["1"])
        self.assertFalse(result["run_ok"])
        self.assertIn("more INPUT", result["runtime_error"])
        self.assertIn("⚠️ Stopped", result["report"])

    def test_lone_function_asks_for_arguments(self):
        first = checker.check(MAXIMUM)
        self.assertEqual(first["action"], "need_params")
        self.assertIn("FUNCTION Maximum(a : INTEGER, b : INTEGER) RETURNS INTEGER",
                      first["report"])

        second = checker.check(MAXIMUM, ["12", "7"])
        self.assertTrue(second["run_ok"])
        self.assertIn("12", second["output"])

    def test_infinite_loop_is_stopped(self):
        result = checker.check("DECLARE i : INTEGER\ni <- 0\nWHILE TRUE\n  i <- i + 1\nENDWHILE")
        self.assertTrue(result["timed_out"])
        self.assertIn("infinite loop", result["report"])

    def test_files_live_in_a_private_folder(self):
        code = (
            'DECLARE line : STRING\nOPENFILE "in.txt" FOR READ\nOPENFILE "out.txt" FOR WRITE\n'
            'WHILE NOT EOF("in.txt")\n  READFILE "in.txt", line\n  WRITEFILE "out.txt", line & "!"\n'
            'ENDWHILE\nCLOSEFILE "in.txt"\nCLOSEFILE "out.txt"'
        )
        result = checker.check(code, files={"in.txt": "a\nb\n"})
        self.assertTrue(result["run_ok"], result.get("runtime_error"))
        self.assertEqual(result["files_after"]["out.txt"].split(), ["a!", "b!"])
        self.assertIn("📄 out.txt:", result["report"])

    def test_long_output_is_clipped_in_the_report(self):
        result = checker.check("DECLARE i : INTEGER\nFOR i <- 1 TO 500\n  OUTPUT i\nNEXT i")
        self.assertTrue(result["run_ok"])
        self.assertIn("500", result["output"])
        self.assertIn("more characters", result["report"])
        self.assertLess(len(result["report"]), 4 * report.MAX_CHARS)

    def test_bad_requests_are_refused(self):
        self.assertEqual(checker.check("")["action"], "invalid_request")
        self.assertEqual(checker.check("OUTPUT 1", files={"../x.txt": "x"})["action"],
                         "invalid_request")
        big = "OUTPUT 1\n" * (checker.MAX_SOURCE_CHARS // 4)
        self.assertEqual(checker.check(big)["action"], "invalid_request")

    def test_compile_only_when_the_runner_is_not_contained(self):
        with mock.patch.object(safety, "runner_is_contained", return_value=False):
            result = checker.check("OUTPUT 1")
        self.assertEqual(result["action"], "compile_only")
        self.assertNotIn("output", result)
        self.assertIn("switched off", result["report"])


class SafetyTests(unittest.TestCase):
    def test_underscore_identifiers_are_refused_whatever_the_compiler_says(self):
        compilation = Compilation(ast=object(), python="", diagnostics=(),
                                  identifiers=(("x", 1, 1), ("__class__", 3, 9)))
        violations = safety.identifier_violations(compilation)
        self.assertEqual([(v.line, v.column) for v in violations], [(3, 9)])
        self.assertIn("must start with a letter", violations[0].message)

    def test_dunder_escape_never_runs(self):
        result = checker.check("DECLARE x : INTEGER\nx <- 1\nOUTPUT x.__class__.__base__")
        self.assertEqual(result["action"], "syntax_error")
        self.assertIn("must start with a letter", result["report"])

    def test_the_compiler_runner_blocks_a_known_escape(self):
        safety.runner_is_contained.cache_clear()
        self.assertTrue(safety.runner_is_contained())


if __name__ == "__main__":
    unittest.main()

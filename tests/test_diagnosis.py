"""Tests for turning compiler errors into the problems a beginner should fix."""
from __future__ import annotations

import unittest

from pseudocheck import diagnosis, report
from pseudocheck.checker import check
from pseudocheck.compiler_bridge import Diagnostic


def error(line, column, message, suggestion=None, source_line=None):
    return Diagnostic("error", line, column, message, suggestion, source_line)


SOURCE = "x <- 1\nIF x > 1   \n\n// note\n  OUTPUT x\nENDIF"
MISSING_THEN = error(5, 3, "Expected 'THEN' after IF condition.", source_line="  OUTPUT x")


class RelocateTests(unittest.TestCase):
    def test_missing_token_moves_to_the_end_of_the_previous_code_line(self):
        d = diagnosis.relocate(MISSING_THEN, SOURCE.split("\n"))
        self.assertEqual((d.line, d.column), (2, 9))  # skips the blank and comment lines
        self.assertEqual(d.source_line, "IF x > 1   ")
        self.assertIn("(at the end of this line)", d.message)

    def test_mid_line_errors_stay_where_they_are(self):
        original = error(5, 10, "Expected ')', but got 'x'.")
        self.assertEqual(diagnosis.relocate(original, SOURCE.split("\n")), original)


class KnockOnTests(unittest.TestCase):
    def test_errors_that_vanish_after_the_trial_repair_are_knock_ons(self):
        later = error(6, 1, "Expected '<-' for assignment.")
        seen = []

        def compile_errors(patched):
            seen.append(patched)
            return []  # inserting THEN fixes everything

        problems = diagnosis.explain([MISSING_THEN, later], SOURCE, compile_errors)
        self.assertIn("IF x > 1 THEN", seen[0])
        self.assertEqual([p.knock_on for p in problems], [False, True])
        self.assertIn("fix that first", problems[1].diagnostic.message)

    def test_errors_that_survive_the_repair_are_real(self):
        later = error(6, 1, "Something else is wrong.")
        problems = diagnosis.explain([MISSING_THEN, later], SOURCE,
                                     lambda patched: [later])
        self.assertEqual([p.knock_on for p in problems], [False, False])

    def test_closing_keyword_after_an_error_is_a_knock_on(self):
        problems = diagnosis.explain([
            error(2, 1, "Something is wrong."),
            error(6, 1, "Unexpected token 'ENDIF' at start of statement.", "long list"),
        ], SOURCE)
        self.assertEqual([p.knock_on for p in problems], [False, True])
        self.assertIn("ENDIF has no matching IF", problems[1].diagnostic.message)
        self.assertIsNone(problems[1].diagnostic.suggestion)

    def test_a_stray_closing_keyword_on_its_own_gets_a_clear_message(self):
        [problem] = diagnosis.explain(
            [error(1, 1, "Unexpected token 'NEXT' at start of statement.", "long list")], "NEXT i")
        self.assertFalse(problem.knock_on)
        self.assertEqual(problem.diagnostic.message, "NEXT has no matching FOR.")
        self.assertIn("FOR line above", problem.diagnostic.suggestion)


class EndToEndTests(unittest.TestCase):
    """With the real compiler: one mistake is reported as one error."""

    def test_missing_then_is_one_error_on_the_if_line(self):
        for body in ('  OUTPUT "big"', "  OUTPUT x"):
            result = check(f"DECLARE x : INTEGER\nx <- 5\nIF x > 3\n{body}\nENDIF")
            self.assertTrue(result["report"].startswith("❌ 1 error:"), result["report"])
            self.assertIn("Line 3: Expected 'THEN'", result["report"])
            self.assertNotIn("A statement must start with", result["report"])

    def test_stray_endif_inside_a_loop_is_one_error(self):
        result = check("DECLARE i : INTEGER\nFOR i <- 1 TO 3\n  OUTPUT i\nENDIF\nNEXT i")
        self.assertTrue(result["report"].startswith("❌ 1 error:"), result["report"])
        self.assertIn("Line 4: ENDIF has no matching IF.", result["report"])


class ClipTests(unittest.TestCase):
    def test_short_text_is_unchanged(self):
        self.assertEqual(report.clip("a\nb"), "a\nb")

    def test_long_text_says_how_much_is_hidden(self):
        clipped = report.clip("\n".join(str(i) for i in range(report.MAX_LINES + 10)))
        self.assertEqual(len(clipped.split("\n")), report.MAX_LINES + 1)
        self.assertIn("more characters", clipped)


if __name__ == "__main__":
    unittest.main()

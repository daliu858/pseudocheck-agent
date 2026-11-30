---
name: pseudocode_compiler
description: "Check and run CAIE 9618 pseudocode with the check_pseudocode tool (compile to Python, bounded execution, INPUT values, FUNCTION/PROCEDURE arguments, text files)."
metadata:
  {
    "builtin_skill_version": "2.1",
    "copaw":
      {
        "emoji": "🔧",
        "requires": {}
      }
  }
---

# CAIE Pseudocode Compiler

One MCP tool, `check_pseudocode`, is the only way to check or run
pseudocode.

## Parameters

- `code`: the pseudocode exactly as the student wrote it
- `inputs`: strings typed at the keyboard, in the order INPUT reads them;
  for a lone FUNCTION/PROCEDURE, its arguments in parameter order.
  Leave empty on the first call; the tool says when values are needed.
- `files`: optional `{"name.txt": "text"}` created before running

## Result

- `action`: syntax_error, need_input, need_params, executed, compile_only
  or invalid_request
- `report`: plain text for the student. Send it unchanged.
- `instruction`: what to do next. Always follow it.
- Details for your explanation: `errors`, `warnings`, `input_vars`,
  `entrypoint`, `python`, `output`, `run_ok`, `runtime_error`,
  `timed_out`, `truncated`, `files_after`

## Limits

About 3 seconds and 16 KB of output per run; no imports beyond what the
compiler emits; files only in a temporary folder deleted after the run.

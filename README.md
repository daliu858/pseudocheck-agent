# PseudoCheck

A QQ chat agent that checks Cambridge (CAIE 9618) pseudocode. Students send
code as text or **as a photo**; PseudoCheck replies with compiler
diagnostics, the generated Python, and, once it has any `INPUT` values or test
arguments it needs, the program's output.

All checking is done by the [PRISM](https://github.com/daliu858/pseudocode-translator)
compiler. This repository contains no compiler code; it imports a PRISM
checkout and adds the agent around it: the tool, the prompts, the safety
layer and the deployment.

```text
QQ open platform
  └─ QwenPaw agent runtime (fork daliu858/CoPaw, branch pseudocheck)
       ├─ model: any OpenAI-compatible model that reads images (default Kimi K3.1 Pro)
       └─ agent prompts                                    agent/
            └─ one MCP tool: check_pseudocode              pseudocheck/mcp_server.py
                 └─ checker: decides the next step          pseudocheck/checker.py
                      ├─ diagnosis: which errors matter     pseudocheck/diagnosis.py
                      ├─ report: plain text for QQ          pseudocheck/report.py
                      ├─ safety layer                       pseudocheck/safety.py
                      ├─ program facts (entrypoint, INPUT)  pseudocheck/analysis.py
                      └─ compiler_bridge ──import──▶ PRISM: compiler + ide.runner
```

## What a conversation looks like

| The tool says (`action`) | The student sees |
|---|---|
| `syntax_error` | each error with its line, the line itself and a hint; a corrected version |
| `need_input` | which variables INPUT reads; a request for the values |
| `need_params` | the lone FUNCTION/PROCEDURE signature; a request for test arguments |
| `executed` | the Python, the output with typed values echoed like a terminal, any runtime error explained |

The tool returns a plain-text `report` that is ready for QQ (QQ shows
Markdown literally), plus an `instruction`. The model sends the report and
adds at most a few sentences. Replies stay consistent and short, and the
model generates less text, so answers come back faster.

Syntax errors are presented for beginners:

```text
❌ 1 error:
Line 3: Expected 'THEN' after IF condition (at the end of this line).
  > IF x > 3
(The compiler also reported 1 more error after this, probably caused by it.)
```

A token missing at the end of a line is shown on that line, not on the next
line where the parser noticed it. Errors caused by an earlier one are
recognised by trial repair: PseudoCheck fixes the first error the obvious
way (insert the missing `THEN`, drop a stray `ENDIF`), compiles again, and
any later error that disappears is counted as a knock-on, not listed.

## Safety

Anyone on QQ can message the bot, so the code it runs comes from strangers.
The protections are layered:

1. **One tool, no shell.** The agent's built-in tools (shell, files,
   browser, screenshots, other agents) and all other skills are disabled.
2. **Slash commands gated** (CoPaw fork): strangers can use only `/new`,
   `/clear` and `/stop`; `/model`, `/daemon`, `/mission`… are for the local
   console.
3. **Own identifier check.** Names must start with a letter (guide 2.3), so
   Python `__dunder__` attributes can never appear in a program, whatever the
   compiler version accepts.
4. **Runner self-test.** At start-up PseudoCheck tries a known sandbox escape
   in PRISM's runner. If it is not blocked, programs are compiled but not run.
5. **PRISM's bounded runner.** Each run uses a fresh `python -I` child with
   allow-listed builtins and imports, a 3-second limit, an output budget, an
   audit hook, and a temporary folder for files.

This is still not an OS-level sandbox: run the bot as a normal user.
Student messages, photos included, go to the model provider.

## Run your own (bring your own keys)

No credentials are included or shared. You need your own QQ bot
(`app_id` / `client_secret` from <https://q.qq.com>) and your own API key.

```bash
# side by side
git clone https://github.com/daliu858/pseudocode-translator.git
git clone https://github.com/daliu858/pseudocheck-agent.git
git clone -b pseudocheck https://github.com/daliu858/CoPaw.git
python -m pip install -e CoPaw        # Python 3.10-3.13; provides qwenpaw and mcp
qwenpaw init

# put the QQ app_id / client_secret into the agent's qq channel
# (see deploy/config.example.json), then, with QwenPaw stopped:
export MOONSHOT_API_KEY=sk-...        # Windows: set MOONSHOT_API_KEY=sk-...
python pseudocheck-agent/deploy/configure_qwenpaw.py \
    --workspace ~/.qwenpaw/workspaces/default \
    --compiler-root pseudocode-translator

QWENPAW_COMMAND_ADMINS=none qwenpaw app --host 127.0.0.1 --port 8088
```

`configure_qwenpaw.py` copies the prompts, registers the MCP server, turns off
the other tools and skills, makes QQ reconnect forever and selects the
model (`--provider` / `--model` to use another one).

On Windows, `deploy/windows/run-supervised.ps1` restarts the app whenever it
exits and keeps rotating logs. `register-task.ps1` starts it at logon, hidden
and with no time limit, also on battery, and a 5-minute watchdog trigger
brings the supervisor back if it is killed. `stop-supervised.ps1` stops
everything.

## Try it without QQ

```bash
cd pseudocheck-agent
python -m pseudocheck program.txt                       # report as the student sees it
python -m pseudocheck program.txt --input 5 --input -1  # with INPUT values
python -m pseudocheck program.txt --json                # the full tool result
```

## Development

```bash
python -m unittest discover -s tests -t .
```

Tests need a PRISM checkout: next to this repository, or set
`PSEUDOCODE_COMPILER_ROOT`. CI checks out PRISM's latest `main`, so a change
there that breaks the agent shows up here.

`pseudocheck/compiler_bridge.py` is the only module that imports PRISM; it
uses PRISM's public API (`compile_pseudocode`, the AST classes and
`ide.runner.execute_python`). Updating the compiler is `git pull` in the
PRISM checkout and a restart.

This project grew out of the `qq-agent/` prototype in PRISM and is developed
here from version 0.2.

## License

[MIT](LICENSE)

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

No credentials are included or shared. To run your own PseudoCheck you
need:

1. **A computer that stays on**, with Python 3.10–3.13 and git. The bot
   is online only while it runs.
2. **Your own QQ bot.** Create one on the QQ Open Platform
   (<https://q.qq.com>) and copy its **AppID** and **AppSecret**. Check
   the platform's rules on which users and groups can reach the bot.
3. **Your own model API key.** The default is Moonshot's Kimi K3.1 Pro.
   It must be a model that reads images, so students can send photos. Any
   OpenAI-compatible model that does can be chosen in the web console.

### Install and configure

The three repositories go side by side:

```bash
git clone https://github.com/daliu858/pseudocode-translator.git  # the compiler
git clone https://github.com/daliu858/pseudocheck-agent.git      # this agent
git clone -b pseudocheck https://github.com/daliu858/CoPaw.git   # the agent runtime
python -m pip install -e CoPaw          # provides the qwenpaw command and mcp
qwenpaw init --defaults --accept-security
```

Then, with QwenPaw not running:

```bash
export MOONSHOT_API_KEY=sk-...          # your model key
export QQ_BOT_SECRET=...                # your QQ bot's AppSecret
python pseudocheck-agent/deploy/configure_qwenpaw.py \
    --workspace ~/.qwenpaw/workspaces/default \
    --compiler-root pseudocode-translator \
    --qq-app-id 1234567890              # your QQ bot's AppID
QWENPAW_COMMAND_ADMINS=none qwenpaw app --host 127.0.0.1 --port 8088
```

In Windows PowerShell:

```powershell
$env:MOONSHOT_API_KEY = "sk-..."
$env:QQ_BOT_SECRET = "..."
python pseudocheck-agent\deploy\configure_qwenpaw.py `
    --workspace $HOME\.qwenpaw\workspaces\default `
    --compiler-root pseudocode-translator --qq-app-id 1234567890
$env:QWENPAW_COMMAND_ADMINS = "none"
qwenpaw app --host 127.0.0.1 --port 8088
```

`configure_qwenpaw.py` does the rest:
- copies the prompts and enables the `pseudocode_compiler` skill;
- registers the MCP tool and turns off every other tool and skill;
- skips QwenPaw's first-run "who am I?" conversation;
- connects QQ with automatic reconnection;
- stores the key encrypted and selects the model.

It ends with a list of anything still missing. Run it again at any time;
it backs up `agent.json` and `skill.json` first. Use `--provider` and
`--model` to choose another built-in provider.

To check the bot before telling anyone about it, open
<http://127.0.0.1:8088/> and send some pseudocode in the web console, or
send it a message on QQ.

### Good to know

- **Why the CoPaw fork:** the fork adds the slash-command gate and handles
  image-only QQ messages. Upstream QwenPaw also runs PseudoCheck, but then
  anyone on QQ can use `/model` or `/daemon` and switch your model or
  read your logs.
- **`QWENPAW_COMMAND_ADMINS`:** `none` means nobody on QQ may run admin
  commands. To manage the bot from QQ, list your QQ user id instead. On
  Windows an empty variable counts as unset, which turns the gate off, so
  always write `none`, not an empty value.
- **An older `~/.copaw` folder:** QwenPaw then uses it instead of
  `~/.qwenpaw`, so pass `--workspace ~/.copaw/workspaces/default`.
- **Cost:** each student message is one or two model calls. With Kimi
  K3.1 Pro that came to roughly CNY 0.04 per message on the author's bot.
- **Keeping it running:** on Windows, `deploy/windows/run-supervised.ps1`
  restarts the app whenever it exits and rotates the logs.
  `register-task.ps1` starts it at logon: hidden, with no time limit and
  also on battery, plus a 5-minute watchdog that brings the supervisor back
  if it is killed. `stop-supervised.ps1` stops everything. On Linux, use a
  systemd service or tmux (no script provided).
- **Updating:** `git pull` in `pseudocode-translator` or `pseudocheck-agent`,
  then restart QwenPaw.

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

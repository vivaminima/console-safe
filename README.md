# Console Safe

*Part of the [Vivaminima tools](https://github.com/vivaminima) for Claude Code users.*

<img src="https://raw.githubusercontent.com/vivaminima/vivaminima/main/img/run/console-safe.png" width="760" alt="console-safe: real output on a made-up sample">

**Install in Claude Code:** `/plugin install console-safe --marketplace vivaminima/vivaminima`

The file and line of every console-encoding crash in your Python tool, three ways to fix that line, and a CI job that keeps it fixed.

**Now the full version, free and MIT-licensed.**

## New to this? Start here

**Who it is for.** You ship a Python command-line tool - by yourself or with Claude writing the code - and you want to know
where it crashes under cp949 or ascii.

**The problem.** A plain table only says *that* it crashes. The traceback is long, half of it is Python's own
files, and the message says `'\u2014'` instead of "the dash in your title". You want to know which line of
*your* code, which character, and what to type to fix it - and you want the next person who adds a check mark
to be stopped before a user finds it.

**Four steps in the Claude desktop app, Code tab.**

1. Download this repository (green **Code** button → **Download ZIP**) and unzip it. In the Code tab, choose the unzipped folder as the working folder.
2. Type the sentence below.
3. Claude asks to run one `python` command. Allow it. (Python 3.8 or newer must be installed; nothing else.)
4. Claude tells you the file, the line and the character, and offers to apply one of the three fixes.

**Say this to Claude.**

> Run `python engine/consolesafe_pro.py -- python examples/sample_cli.py`, tell me which line crashes and why, and show me the smallest fix.

**What you get back.** This is what that command printed (the sample prints an em dash and a check mark):

```
Console Safe Pro 2.0.0 (checker 1.0.0)
Command: python examples/sample_cli.py

encoding    exit  result      detail
utf-8          0  OK          yardstick
cp949          1  CRASH       UnicodeEncodeError: 'cp949' codec can't encode character '\u2014' in position 14: illegal multiby...
ascii          1  CRASH       UnicodeEncodeError: 'ascii' codec can't encode character '\u2014' in position 14: ordinal not in ...

2 of 3 runs did not behave like the utf-8 run.

CRASH 1 - under cp949, ascii
  Where: examples/sample_cli.py, line 8, in render
  Code:  print("Weekly report \u2014 Acme Studio")          # an em dash
  What:  U+2014 EM DASH

  Fix 1. errors="replace" - for this one line
    Encode with errors="replace" where the text is written, so a character the console cannot hold becomes '?' and the program carries on. In examples/sample_cli.py line 8:
      enc = sys.stdout.encoding or "utf-8"
      print(text.encode(enc, errors="replace").decode(enc))

  Fix 2. sys.stdout.reconfigure - once, for the whole program
    Put this at the very start of the program (Python 3.7 or newer). Every later print is safe. Use encoding="utf-8" as well if other programs read the output.
      import sys
      for stream in (sys.stdout, sys.stderr):
          stream.reconfigure(errors="replace")        # or: reconfigure(encoding="utf-8")

  Fix 3. An ASCII character instead
    Change the text itself in examples/sample_cli.py line 8: write '-' instead of U+2014 EM DASH. Plain ASCII prints everywhere.
      text = text.replace('\u2014', '-')

Tested here: Python 3.10.11 on win32, output captured, encodings utf-8, cp949, ascii. Nothing else is claimed.
```

One place to fix, although two encodings crash there. `examples/sample_cli_fixed.py` is the sample with fix 2
applied; run the same command on it and every row says `OK`. What Claude says about the result is Claude's own
wording; the lines above are the tool's.

## What it does

- Runs a command under several encodings; a table of OK / CRASH / DIFFERENT per encoding.
- **Where**: file, line, function and the line of code, from the traceback - your code, not Python's.
- **What**: the character by name (`U+2014 EM DASH`).
- **Three fixes** written for that line: `errors="replace"`, `sys.stdout.reconfigure`, an ASCII character.
- **GitHub Actions**: annotations on the failing line, and a ready workflow for `windows-latest`.
- JSON and a one-file HTML report.

## Use

Run it from your project folder, so that the paths in the report are relative to it (`python3` on macOS and
Linux).

```
python engine/consolesafe_pro.py -- python mytool.py --report
python engine/consolesafe_pro.py --encodings cp949,cp1252,ascii -- python mytool.py
python engine/consolesafe_pro.py --format html --out console-safe.html --open -- python mytool.py
python engine/consolesafe_pro.py --format github -- python mytool.py
python engine/consolesafe_pro.py --format json -- python mytool.py
```

```
--encodings LIST   comma-separated encodings to try (default: utf-8,cp949,ascii); utf-8 is always the yardstick
--timeout SECONDS  how long to wait for each run (default 60)
--format FORMAT    text (default) | json | html | github
--out FILE         write the report here; an existing file is not replaced unless --force. Needed for html
--open             with --format html: open the page in the browser
--show-paths       full paths in the report (default: relative to the folder you run it from)
```

Exit codes: `0` every run behaved like the utf-8 run, `1` at least one did not, `2` bad usage or the command
could not be started.

## The three fixes

Every crash comes with all three, filled in for its line. Which one to take:

| Fix | Take it when | What it costs |
|---|---|---|
| **1. `errors="replace"`** on the one line | One message is the problem and you want the smallest change | The character becomes `?` on consoles that cannot show it |
| **2. `sys.stdout.reconfigure(...)`** once at the start | The tool prints user data, file names or anything you do not control | Needs Python 3.7 or newer. With `errors="replace"`: `?` where a character does not fit. With `encoding="utf-8"`: correct bytes, but an old console window may show them garbled |
| **3. An ASCII character** instead | The character is decoration in your own message - a dash, a tick, an arrow | Nothing. `-`, `OK` and `->` print everywhere |

The tool suggests the ASCII stand-in when there is an obvious one (dashes, ticks, arrows, quotes, the ellipsis,
accented Latin letters). For text that has no ASCII form - Korean, Japanese, emoji - it says so and points to
fix 1 or 2.

## GitHub Actions

`examples/github-actions/console-safe.yml` is a workflow for `windows-latest`. Copy it to
`.github/workflows/` in your repository, copy the `engine` folder to `tools/console-safe/`, and change the
command on the last line to yours. It runs your command under `utf-8`, `cp949` and `ascii`; with
`--format github` each crash shows up as an annotation on the line that printed the character, and the job
fails.

The runner's own code page is not changed. The check works the same way as on your machine: it sets
`PYTHONIOENCODING` for the command and captures its output.

## What we ran it on

- Windows 11, Python 3.10.11.
- Encodings `utf-8`, `cp949`, `ascii`, set through `PYTHONIOENCODING`, with the command's output captured
  through a pipe - including a project folder whose own name cannot be written in the encoding under test.
- 23 tests (1 skipped inside the ZIP), including each of the three fixes applied and re-checked, and this tool
  itself run under cp949 and ascii.

## Limits

- It reads Python tracebacks. A program that catches the error and hides the traceback shows up as `DIFFERENT`
  (or not at all), without a line.
- It runs your command for real, once per encoding. Do not point it at a command that deletes or sends things.
- Only Python programs react to `PYTHONIOENCODING`.
- One command per call; call it for each path through your tool that prints something.
- The line it names is the one that printed the character. The character may come from data read elsewhere.

`engine/consolesafe.py` is the checker (1.0.0); `engine/consolesafe_pro.py` adds the file and line, the fixes and the reports. MIT licence, see LICENSE. Changes: CHANGELOG.md.

## More from Vivaminima

- **Token Audit Kit ($19)** — see how many tokens your CLAUDE.md and its @imports cost before your first prompt, and a step-by-step guide to split it. Free script: https://github.com/vivaminima/context-file-audit · Paid kit: https://vivastory4.gumroad.com/l/token-audit-kit
- **Pro - Everything ($49)**: all 16 Pro tools in one bundle, one payment: https://vivastory4.gumroad.com/l/pro-everything?utm_source=github-readme&utm_campaign=bundle
- Free tools: [skill-audit-kit](https://github.com/vivaminima/skill-audit-kit) · [secret-map](https://github.com/vivaminima/secret-map) · [inbox-ledger](https://github.com/vivaminima/inbox-ledger) · [release-gate](https://github.com/vivaminima/release-gate) · [release-diff](https://github.com/vivaminima/release-diff) · [skill-install-gate](https://github.com/vivaminima/skill-install-gate) · [console-safe](https://github.com/vivaminima/console-safe) · [checklist-stop](https://github.com/vivaminima/checklist-stop) · [handoff-check](https://github.com/vivaminima/handoff-check) · [llm-budget-router-lite](https://github.com/vivaminima/llm-budget-router-lite) · [go-no-go-verdict-skill](https://github.com/vivaminima/go-no-go-verdict-skill) · [ai-company-starter-kit](https://github.com/vivaminima/ai-company-starter-kit) · [beginner-readme-section](https://github.com/vivaminima/beginner-readme-section)

Vivaminima is not affiliated with, endorsed by or sponsored by Anthropic.

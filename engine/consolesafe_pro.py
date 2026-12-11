#!/usr/bin/env python3
"""Console Safe Pro - the file and line of every encoding crash, three ways to fix it, and a CI job.

  consolesafe_pro.py -- python mytool.py --report
  consolesafe_pro.py --format html --out console-safe.html -- python mytool.py
  consolesafe_pro.py --format github -- python mytool.py          (annotations for GitHub Actions)

Runs the command once per encoding with the free checker (consolesafe.py, next to this file),
then reads each crash's traceback: which file, which line, which character - and prints the
three fixes for exactly that line. Standard library only. No network.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import sys
import unicodedata
import webbrowser
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import consolesafe as core  # noqa: E402

VERSION = "2.0.0"
TOOL = "Console Safe Pro"
FRAME = re.compile(r'^\s+File "(.+?)", line (\d+), in (.+?)\r?\n(?:\s+(\S.*?)\r?\n)?', re.M)
CHARACTER = re.compile(r"character '(\\u[0-9a-fA-F]{4}|\\U[0-9a-fA-F]{8}|\\x[0-9a-fA-F]{2})'")
CODEC = re.compile(r"'([A-Za-z0-9_\-]+)' codec")
LIBRARY = re.compile(r"[\\/](?:lib|Lib)[\\/](?:python[\d.]*[\\/])?(?:encodings|site-packages|codecs\.py|io\.py)|<frozen ")
ASCII_FOR = {
    "—": "-", "–": "-", "‒": "-", "―": "-", "−": "-", "…": "...", "✓": "OK",
    "✔": "OK", "✅": "OK", "✗": "X", "✘": "X", "❌": "X", "→": "->", "←": "<-",
    "⇒": "=>", "•": "*", "·": "*", "“": '"', "”": '"', "‘": "'", "’": "'",
    "×": "x", "≥": ">=", "≤": "<=", "≠": "!=", "°": " deg", "©": "(c)", "™": "(TM)",
    "®": "(R)", " ": " ", "→️": "->", "⚠": "!", "ℹ": "i",
}


def char_from(text):
    """The character a UnicodeEncodeError message names, or None."""
    match = CHARACTER.search(text)
    if not match:
        return None
    try:
        return chr(int(match.group(1)[2:], 16))
    except ValueError:
        return None


def describe_char(ch):
    if ch is None:
        return None
    try:
        name = unicodedata.name(ch)
    except ValueError:
        name = "(no name)"
    return "U+%04X %s" % (ord(ch), name)


def ascii_for(ch):
    """A plain ASCII stand-in for a character, or None when there is no obvious one."""
    if ch is None:
        return None
    if ch in ASCII_FOR:
        return ASCII_FOR[ch]
    plain = unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode("ascii")
    return plain or None


def shown(path, cwd, show_paths=False):
    """A traceback path as it is written in a report: relative to the working folder, never a full
    path outside it unless asked."""
    if show_paths:
        return path
    try:
        return Path(os.path.abspath(path)).relative_to(os.path.abspath(str(cwd))).as_posix()
    except ValueError:
        pass
    # The folder names above may have been mangled by the encoding under test. Find the file by the
    # end of its path instead: the longest tail that exists under the working folder.
    parts = [p for p in re.split(r"[\\/]", path) if p]
    for start in range(1, len(parts)):
        tail = Path(*parts[start:])
        try:
            if (Path(str(cwd)) / tail).is_file():
                return tail.as_posix()
        except (OSError, ValueError):
            break
    return parts[-1] if parts else path


def locate(stderr, cwd, show_paths=False):
    """Where a crash happened: the last traceback frame that is in the user's own code."""
    frames = [{"file": m.group(1), "line": int(m.group(2)), "function": m.group(3).strip(),
               "code": (m.group(4) or "").strip()} for m in FRAME.finditer(stderr)]
    if not frames:
        return None
    own = [f for f in frames if not LIBRARY.search(f["file"])]
    frame = dict((own or frames)[-1])
    frame["file"] = shown(frame["file"], cwd, show_paths)
    return frame


def fixes_for(crash):
    """The three fixes, written for this crash."""
    ch, where = crash["char"], crash["where"]
    spot = "%s line %d" % (where["file"], where["line"]) if where else "the line that prints it"
    plain = ascii_for(ch)
    fixes = [
        {"title": "1. errors=\"replace\" - for this one line",
         "text": "Encode with errors=\"replace\" where the text is written, so a character the console cannot hold "
                 "becomes '?' and the program carries on. In %s:" % spot,
         "code": "enc = sys.stdout.encoding or \"utf-8\"\n"
                 "print(text.encode(enc, errors=\"replace\").decode(enc))"},
        {"title": "2. sys.stdout.reconfigure - once, for the whole program",
         "text": "Put this at the very start of the program (Python 3.7 or newer). Every later print is safe. "
                 "Use encoding=\"utf-8\" as well if other programs read the output.",
         "code": "import sys\n"
                 "for stream in (sys.stdout, sys.stderr):\n"
                 "    stream.reconfigure(errors=\"replace\")        # or: reconfigure(encoding=\"utf-8\")"},
    ]
    if plain is not None and ch is not None:
        fixes.append({"title": "3. An ASCII character instead",
                      "text": "Change the text itself in %s: write %r instead of %s. Plain ASCII prints everywhere."
                              % (spot, plain, describe_char(ch)),
                      "code": "text = text.replace(%s, %r)" % (ascii(ch), plain)})
    else:
        fixes.append({"title": "3. An ASCII character instead",
                      "text": "Change the text itself in %s so that messages your tool prints are plain ASCII. "
                              "There is no obvious ASCII stand-in for this character; keep it out of console "
                              "messages, or use fix 1 or 2." % spot,
                      "code": "text = text.encode(\"ascii\", errors=\"replace\").decode(\"ascii\")"})
    return fixes


def analyse(command, encodings=core.DEFAULT_ENCODINGS, timeout=60.0, cwd=None, show_paths=False):
    """The free check, plus for every crash: where, which character, and the fixes."""
    cwd = cwd or os.getcwd()
    report = core.check(command, encodings, timeout, cwd)
    crashes = []
    for run in report["runs"]:
        if run["result"] != "CRASH":
            continue
        ch = char_from(run["detail"])
        codec = CODEC.search(run["detail"])
        crash = {"encoding": run["encoding"], "error": run["detail"], "char": ch, "char_name": describe_char(ch),
                 "codec": codec.group(1) if codec else run["encoding"], "where": locate(run["stderr"], cwd, show_paths)}
        crash["fixes"] = fixes_for(crash)
        crashes.append(crash)
    report.update(tool=TOOL, version=VERSION, engine_version=core.VERSION, crashes=crashes, show_paths=show_paths,
                  command_shown=core.command_line(report["command"], show_paths),
                  generated=datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M"),
                  python="%d.%d.%d" % sys.version_info[:3], platform=sys.platform)
    return report


def spots(report):
    """Distinct (file, line, character) places that crash, with the encodings that crash there."""
    out = {}
    for c in report["crashes"]:
        key = ((c["where"] or {}).get("file"), (c["where"] or {}).get("line"), c["char"])
        out.setdefault(key, {"crash": c, "encodings": []})["encodings"].append(c["encoding"])
    return list(out.values())


def render_text(report):
    lines = [core.render_text(dict(report, tool=core.TOOL, version=core.VERSION), closing=False)
             .replace("%s %s" % (core.TOOL, core.VERSION), "%s %s (checker %s)" % (TOOL, VERSION, report["engine_version"]), 1)]
    for number, spot in enumerate(spots(report), 1):
        c, where = spot["crash"], spot["crash"]["where"]
        lines += ["", "CRASH %d - under %s" % (number, ", ".join(spot["encodings"]))]
        if where:
            lines.append("  Where: %s, line %d, in %s" % (where["file"], where["line"], where["function"]))
            if where["code"]:
                lines.append("  Code:  %s" % where["code"])
        else:
            lines.append("  Where: no traceback was printed; see the error below")
        lines.append("  What:  %s" % (c["char_name"] or c["error"]))
        for fix in c["fixes"]:
            lines += ["", "  Fix %s" % fix["title"], "    " + fix["text"]] + ["      " + l for l in fix["code"].split("\n")]
    lines += ["", "Tested here: Python %s on %s, output captured, encodings %s. Nothing else is claimed."
              % (report["python"], report["platform"], ", ".join(r["encoding"] for r in report["runs"]))]
    return "\n".join(lines)


def render_github(report):
    """One annotation per crashing place, in the format GitHub Actions turns into a file annotation."""
    def esc(text):
        return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    lines = []
    for spot in spots(report):
        c, where = spot["crash"], spot["crash"]["where"]
        message = esc("%s cannot be printed under %s. Fix: errors=\"replace\", sys.stdout.reconfigure, or an ASCII "
                      "character." % (c["char_name"] or c["error"], ", ".join(spot["encodings"])))
        if where:
            lines.append("::error file=%s,line=%d,title=Console Safe::%s" % (
                where["file"].replace(",", "%2C"), where["line"], message))
        else:
            lines.append("::error title=Console Safe::%s" % message)
    for r in report["runs"]:
        if r["result"] in ("DIFFERENT", "TIMEOUT", "NOT STARTED"):
            lines.append("::error title=Console Safe::%s under %s: %s" % (r["result"], r["encoding"], esc(r["detail"])))
    if not lines:
        lines.append("::notice title=Console Safe::All %d runs behaved the same (%s)." % (
            report["total"], ", ".join(r["encoding"] for r in report["runs"])))
    return "\n".join(lines)


def as_json(report):
    clean = dict(report)
    clean["command"] = clean.pop("command_shown")
    clean["runs"] = [{k: v for k, v in r.items() if k != "stderr"} for r in report["runs"]]
    return clean


CSS = """
:root{--bg:#f7f7f5;--card:#fff;--ink:#1d1d1f;--sub:#5f6368;--line:#e3e3df;--ok:#1a7f37;--okbg:#e6f4ea;
--warn:#8a5a00;--warnbg:#fdf3d8;--bad:#c62828;--badbg:#fdecea;--mutedbg:#eeeeec;
--mono:ui-monospace,"Cascadia Mono",Consolas,Menlo,monospace}
@media (prefers-color-scheme:dark){:root{--bg:#141416;--card:#1e1f22;--ink:#ececec;--sub:#a0a4ab;--line:#33353a;
--ok:#5cc87a;--okbg:#18301f;--warn:#e7b54a;--warnbg:#352b12;--bad:#ff7b72;--badbg:#3a1c1b;--mutedbg:#2a2b2f}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,"Segoe UI",Roboto,"Malgun Gothic",
"Apple SD Gothic Neo",sans-serif}
main{max-width:980px;margin:0 auto;padding:28px 16px 60px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:19px;margin:34px 0 10px}h3{font-size:15px;margin:16px 0 4px}
.sub{color:var(--sub);font-size:13px}
.chip{display:inline-block;border-radius:999px;padding:1px 9px;font-size:12px;font-weight:600;white-space:nowrap}
.OK{color:var(--ok);background:var(--okbg)}.CRASH{color:var(--bad);background:var(--badbg)}
.other{color:var(--warn);background:var(--warnbg)}
.wrap{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:10px}
table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:12px;color:var(--sub);font-weight:600}
tr:last-child td{border-bottom:0}
code,pre,td.m{font-family:var(--mono);font-size:12.5px}
pre{background:var(--mutedbg);border-radius:6px;padding:8px 10px;margin:6px 0;white-space:pre-wrap;overflow-wrap:anywhere}
.crash{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:10px 0}
footer{margin-top:40px;color:var(--sub);font-size:12px}
@media print{body{background:#fff}.crash{break-inside:avoid}}
"""


def render_html(report):
    rows = "".join("<tr><td class=m>%s</td><td>%s</td><td><span class=\"chip %s\">%s</span></td><td>%s</td></tr>" % (
        escape(r["encoding"]), "-" if r["exit"] is None else r["exit"], r["result"] if r["result"] in ("OK", "CRASH") else "other",
        escape(r["result"]), escape(r["detail"])) for r in report["runs"])
    cards = []
    for number, spot in enumerate(spots(report), 1):
        c, where = spot["crash"], spot["crash"]["where"]
        place = "<code>%s</code>, line %d, in <code>%s</code>" % (escape(where["file"]), where["line"],
                                                                 escape(where["function"])) if where else \
            "no traceback was printed"
        code = "<pre>%s</pre>" % escape(where["code"]) if where and where["code"] else ""
        fixes = "".join("<h3>Fix %s</h3><div>%s</div><pre>%s</pre>" % (escape(f["title"]), escape(f["text"]),
                                                                    escape(f["code"])) for f in c["fixes"])
        cards.append('<div class=crash><div><b>Crash %d</b> &middot; under %s</div><div>Where: %s</div>%s'
                     '<div>What: %s</div><div class=sub>%s</div>%s</div>' % (
                         number, escape(", ".join(spot["encodings"])), place, code,
                         escape(c["char_name"] or "see the error"), escape(c["error"]), fixes))
    body = "".join(cards) if cards else "<p class=sub>No encoding crash in these runs.</p>"
    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Console safe report</title><style>%s</style></head><body><main>
<h1>Console safe report</h1>
<div class=sub>%s &middot; %s %s</div>
<p>Command: <code>%s</code></p>
<h2 id="runs">1. Runs</h2>
<div class=wrap><table><thead><tr><th>Encoding</th><th>Exit</th><th>Result</th><th>Detail</th></tr></thead>
<tbody>%s</tbody></table></div>
<h2 id="crashes">2. Crashes and fixes</h2>%s
<footer>Made offline by %s %s. Tested here: Python %s on %s, with the output captured, under the encodings in the
table above. That is all this page says - it does not claim the program is safe on every console.</footer>
</main></body></html>
""" % (CSS, escape(report["generated"]), escape(TOOL), escape(VERSION), escape(report["command_shown"]), rows, body,
       escape(TOOL), escape(VERSION), escape(report["python"]), escape(report["platform"]))


def write_new(path, text, force=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w" if force else "x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return path


def open_in_browser(path):
    try:
        return bool(webbrowser.open(Path(path).resolve().as_uri()))
    except Exception:                                   # no browser is not an error; the path is printed
        return False


def main(argv=None):
    core.safe_stdio()
    parser = core.build_parser(prog="consolesafe_pro", version="%s %s" % (TOOL, VERSION))
    parser.description = "Find encoding crashes in a Python command, with file, line and fixes."
    parser.add_argument("--format", choices=("text", "json", "html", "github"), default="text")
    parser.add_argument("--out", help="write the report to this file (needed for --format html)")
    parser.add_argument("--force", action="store_true", help="allow --out to replace an existing file")
    parser.add_argument("--open", action="store_true", help="with --format html: open the page in the browser")
    parser.add_argument("--show-paths", action="store_true", help="full paths in the report (default: relative)")
    args = parser.parse_args(argv)
    command, encodings = core.read_command(args, parser)
    if command is None:
        return 2
    if args.format == "html" and not args.out:
        print("ERROR: --format html needs --out FILE", file=sys.stderr)
        return 2
    report = analyse(command, encodings, args.timeout, show_paths=args.show_paths)
    rendered = {"text": render_text, "github": render_github, "html": render_html,
                "json": lambda r: json.dumps(as_json(r), ensure_ascii=True, indent=2)}[args.format](report)
    if args.out:
        try:
            write_new(args.out, rendered if rendered.endswith("\n") else rendered + "\n", args.force)
        except FileExistsError:
            print("ERROR: %s already exists (use --force to replace it)" % Path(args.out).name, file=sys.stderr)
            return 2
        except OSError as exc:
            print("ERROR: cannot write the report (%s)" % type(exc).__name__, file=sys.stderr)
            return 2
        if args.format == "html":
            print(render_text(report))
            print("")
            print("Report: %s" % (args.out if args.show_paths else Path(args.out).name))
            if args.open:
                open_in_browser(args.out)
    else:
        print(rendered)
    if all(r["result"] == "NOT STARTED" for r in report["runs"]):
        return 2
    return 1 if report["not_ok"] else 0


if __name__ == "__main__":
    sys.exit(main())

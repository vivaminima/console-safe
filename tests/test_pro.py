"""Tests for Console Safe Pro 2.0.0. Run:  python -m unittest discover -s tests"""
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

PKG = Path(__file__).resolve().parents[1]
ENGINE = PKG / "engine"
sys.path.insert(0, str(ENGINE))
import consolesafe as core
import consolesafe_pro as pro

PY = sys.executable
ABS = re.compile(r"[A-Za-z]:\\|/Users/|/home/|/tmp/|/var/")
BAD = ('def render(title):\n'
       '    print(title)\n\n\n'
       'def main():\n'
       '    render("report \\u2014 done")\n\n\n'
       'main()\n')
TWO = 'print("ok")\nprint("first \\u2713")\n'
KOREAN = 'print("\\ud55c\\uae00")\n'
GOOD = 'print("plain")\n'
EVIL = 'print("<img src=x onerror=alert(1)> \\u2014")\n'


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "tool 도구"
        (self.root / "src").mkdir(parents=True)
        self._cwd = os.getcwd()
        os.chdir(str(self.root))

    def tearDown(self):
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def script(self, text, name="src/tool.py"):
        (self.root / name).write_text(text, encoding="utf-8")
        return [PY, name]

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = pro.main([str(a) for a in args])
        return code, out.getvalue(), err.getvalue()


class Location(Base):
    def test_file_line_function_and_code_of_the_crash(self):
        report = pro.analyse(self.script(BAD))
        self.assertEqual([c["encoding"] for c in report["crashes"]], ["cp949", "ascii"])
        where = report["crashes"][0]["where"]
        self.assertEqual((where["file"], where["line"], where["function"], where["code"]),
                         ("src/tool.py", 2, "render", "print(title)"))

    def test_character_is_named(self):
        crash = pro.analyse(self.script(BAD))["crashes"][0]
        self.assertEqual((crash["char"], crash["char_name"], crash["codec"]), ("\u2014", "U+2014 EM DASH", "cp949"))
        crash = pro.analyse(self.script(TWO))["crashes"][0]
        self.assertEqual((crash["char_name"], crash["where"]["line"]), ("U+2713 CHECK MARK", 2))

    def test_same_place_under_two_encodings_is_one_crash_to_fix(self):
        report = pro.analyse(self.script(BAD))
        (spot,) = pro.spots(report)
        self.assertEqual(spot["encodings"], ["cp949", "ascii"])
        report = pro.analyse(self.script(KOREAN))
        self.assertEqual([s["encodings"] for s in pro.spots(report)], [["ascii"]])

    def test_path_is_relative_even_when_the_folder_name_cannot_be_written_in_the_encoding(self):
        # the working folder has Korean in its name: under ascii the traceback path is mangled
        report = pro.analyse(self.script(BAD))
        self.assertEqual({c["where"]["file"] for c in report["crashes"]}, {"src/tool.py"})
        text = pro.render_text(report)
        self.assertIsNone(ABS.search(text), ABS.search(text))
        self.assertNotIn(self._tmp.name, text)
        shown = pro.render_text(pro.analyse(self.script(BAD), show_paths=True))
        self.assertIn("tool.py", shown)

    def test_script_outside_the_working_folder_is_shown_by_name_only(self):
        other = Path(self._tmp.name) / "elsewhere"
        other.mkdir()
        (other / "x.py").write_text(TWO, encoding="utf-8")
        report = pro.analyse([PY, str(other / "x.py")])
        self.assertEqual(report["crashes"][0]["where"]["file"], "x.py")

    def test_no_crash_no_crashes(self):
        report = pro.analyse(self.script(GOOD))
        self.assertEqual((report["crashes"], report["not_ok"]), ([], 0))


class Fixes(Base):
    def test_three_fixes_for_the_exact_line(self):
        crash = pro.analyse(self.script(BAD))["crashes"][0]
        titles = [f["title"] for f in crash["fixes"]]
        self.assertEqual(len(titles), 3)
        self.assertIn('errors="replace"', titles[0])
        self.assertIn("sys.stdout.reconfigure", titles[1])
        self.assertIn("ASCII", titles[2])
        self.assertIn("src/tool.py line 2", crash["fixes"][0]["text"])
        self.assertIn("write '-' instead of U+2014 EM DASH", crash["fixes"][2]["text"])
        self.assertEqual(crash["fixes"][2]["code"], "text = text.replace('\\u2014', '-')")

    def test_ascii_stand_ins(self):
        for ch, plain in (("\u2014", "-"), ("\u2713", "OK"), ("\u2026", "..."), ("\u2192", "->"), ("\u00e9", "e"),
                          ("\u201c", '"'), ("\u00a0", " ")):
            self.assertEqual(pro.ascii_for(ch), plain, repr(ch))
        self.assertIsNone(pro.ascii_for("\ud55c"))                              # no ASCII stand-in for Hangul
        crash = pro.analyse(self.script(KOREAN))["crashes"][0]
        self.assertIn("There is no obvious ASCII stand-in", crash["fixes"][2]["text"])

    def test_each_fix_really_stops_the_crash(self):
        # 1. errors="replace" for the one line
        fixed = BAD.replace("    print(title)\n", '    import sys\n    enc = sys.stdout.encoding or "utf-8"\n'
                                                  '    print(title.encode(enc, errors="replace").decode(enc))\n')
        self.assertEqual(pro.analyse(self.script(fixed, "src/fix1.py"))["not_ok"], 0)
        # 2. sys.stdout.reconfigure once
        fixed = 'import sys\nfor stream in (sys.stdout, sys.stderr):\n    stream.reconfigure(errors="replace")\n' + BAD
        self.assertEqual(pro.analyse(self.script(fixed, "src/fix2.py"))["not_ok"], 0)
        # 3. an ASCII character instead
        fixed = BAD.replace("    print(title)\n", "    print(title.replace('\\u2014', '-'))\n")
        self.assertEqual(pro.analyse(self.script(fixed, "src/fix3.py"))["not_ok"], 0)


class Output(Base):
    def test_text_report(self):
        code, out, _ = self.run_main("--", *self.script(BAD))
        self.assertEqual(code, 1)
        for text in ("Console Safe Pro 2.0.0 (checker 1.0.0)", "CRASH 1 - under cp949, ascii",
                     "  Where: src/tool.py, line 2, in render", "  Code:  print(title)", "  What:  U+2014 EM DASH",
                     'Fix 1. errors="replace"', "Fix 2. sys.stdout.reconfigure", "Fix 3. An ASCII character instead"):
            self.assertIn(text, out)
        self.assertNotIn("are in Pro", out)
        self.assertRegex(out, r"Tested here: Python \d+\.\d+\.\d+ on \w+, output captured, encodings utf-8, cp949, ascii\. "
                              r"Nothing else is claimed\.")

    def test_clean_run_exits_0_and_claims_nothing_more(self):
        code, out, _ = self.run_main("--", *self.script(GOOD))
        self.assertEqual(code, 0)
        self.assertNotIn("CRASH 1", out)
        self.assertIn("nothing more.", out)

    def test_github_annotations(self):
        code, out, _ = self.run_main("--format", "github", "--", *self.script(BAD))
        self.assertEqual(code, 1)
        self.assertEqual(out.strip(), '::error file=src/tool.py,line=2,title=Console Safe::U+2014 EM DASH cannot be '
                                      'printed under cp949, ascii. Fix: errors="replace", sys.stdout.reconfigure, or an '
                                      'ASCII character.')
        code, out, _ = self.run_main("--format", "github", "--", *self.script(GOOD))
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("::notice title=Console Safe::All 3 runs behaved the same"))

    def test_json_is_ascii_and_has_no_captured_output(self):
        code, out, _ = self.run_main("--format", "json", "--", *self.script(BAD))
        self.assertTrue(all(ord(c) < 128 for c in out))
        data = json.loads(out)
        self.assertEqual((data["tool"], data["version"], data["crashed"]), ("Console Safe Pro", "2.0.0", 2))
        self.assertNotIn("stderr", data["runs"][0])
        self.assertEqual(data["crashes"][0]["where"]["file"], "src/tool.py")

    def test_html_page(self):
        target = self.root / "out" / "report.html"
        code, out, _ = self.run_main("--format", "html", "--out", target, "--", *self.script(BAD))
        self.assertEqual(code, 1)
        page = target.read_text(encoding="utf-8")
        low = page.lower()
        for bad in ("<script", "<link", "url(", "@import", "<iframe", "<img", "<object", "<embed", "http://", "https://"):
            self.assertNotIn(bad, low, bad)
        self.assertIsNone(re.search(r"<[a-z][^>]*\s(src|href)\s*=", low))
        self.assertIn("default-src 'none'", page)
        for text in ('<span class="chip CRASH">CRASH</span>', '<span class="chip OK">OK</span>', "<b>Crash 1</b>",
                     "<code>src/tool.py</code>, line 2", "U+2014 EM DASH", "does not claim the program is safe on every console"):
            self.assertIn(text, page)
        self.assertIsNone(ABS.search(page), ABS.search(page))
        self.assertIn("Report: report.html", out)
        self.assertEqual(self.run_main("--format", "html", "--out", target, "--", *self.script(BAD))[0], 2)   # not replaced
        self.assertEqual(self.run_main("--format", "html", "--", *self.script(BAD))[0], 2)                    # needs --out

    def test_html_escapes_the_users_code(self):
        target = self.root / "r.html"
        self.run_main("--format", "html", "--out", target, "--", *self.script(EVIL))
        page = target.read_text(encoding="utf-8")
        self.assertNotIn("<img", page)
        self.assertIn("&lt;img src=x onerror=alert(1)&gt;", page)

    def test_browser_opens_only_when_asked(self):
        with mock.patch.object(pro.webbrowser, "open", return_value=True) as opened:
            self.run_main("--format", "html", "--out", self.root / "a.html", "--", *self.script(GOOD))
            self.assertEqual(opened.call_count, 0)
            self.run_main("--format", "html", "--out", self.root / "b.html", "--open", "--", *self.script(GOOD))
            self.assertEqual(opened.call_count, 1)


class Package(Base):
    def test_checker_is_the_free_tool(self):
        free = PKG.parents[1] / "console-safe" / "console-safe" / "consolesafe.py"
        if not free.exists():
            self.skipTest("free package not next to this one (shipped ZIP)")
        self.assertEqual(free.read_bytes(), (ENGINE / "consolesafe.py").read_bytes())

    def test_engine_uses_only_the_standard_library_and_no_network(self):
        import ast
        allowed = {"__future__", "argparse", "codecs", "datetime", "html", "json", "os", "re", "subprocess", "sys",
                   "unicodedata", "webbrowser", "pathlib", "consolesafe"}
        for path in ENGINE.glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                    [node.module] if isinstance(node, ast.ImportFrom) else []
                for name in names:
                    self.assertIn(name.split(".")[0], allowed, path.name)

    def test_the_tool_itself_survives_cp949_and_ascii_consoles(self):
        command = self.script(BAD)
        for enc in ("cp949", "ascii"):
            env = dict(os.environ, PYTHONIOENCODING=enc, PYTHONUTF8="0")
            for fmt in ("text", "github", "json"):
                r = subprocess.run([PY, str(ENGINE / "consolesafe_pro.py"), "--format", fmt, "--"] + command,
                                   capture_output=True, env=env)
                self.assertEqual(r.returncode, 1, (enc, fmt, r.stderr))
                self.assertNotIn(b"Traceback", r.stderr)

    def test_checking_itself_passes(self):
        code, out, _ = self.run_main("--", PY, str(ENGINE / "consolesafe_pro.py"), "--version")
        self.assertEqual(code, 0, out)

    def test_sample_gives_the_output_the_readme_shows(self):
        r = subprocess.run([PY, str(ENGINE / "consolesafe_pro.py"), "--", "python", "examples/sample_cli.py"],
                           capture_output=True, cwd=str(PKG), env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        text = r.stdout.decode("utf-8").replace("\r\n", "\n")
        self.assertEqual(r.returncode, 1, r.stderr)
        readme = (PKG / "README.md").read_text(encoding="utf-8")
        for line in text.split("\n"):
            if line.strip() and not line.startswith("Tested here:"):
                self.assertIn(line.rstrip(), readme, line)

    def test_workflow_example_runs_on_windows_with_cp949_and_calls_the_tool(self):
        text = (PKG / "examples" / "github-actions" / "console-safe.yml").read_text(encoding="utf-8")
        for phrase in ("windows-latest", "cp949", "consolesafe_pro.py", "--format github", "actions/checkout",
                       "actions/setup-python"):
            self.assertIn(phrase, text)
        self.assertNotIn("\t", text)
        self.assertNotIn("secrets.", text)

    def test_readme_starts_with_the_beginner_block_and_names_only_what_was_tested(self):
        text = (PKG / "README.md").read_text(encoding="utf-8")
        self.assertLess(text.index("New to this? Start here"), 800)
        for phrase in ("Who it is for", "The problem", "Code tab", "Say this to Claude", "What you get back",
                       "What we ran it on", "Windows 11", "cp949", "--format github"):
            self.assertIn(phrase, text)
        low = text.lower()
        for claim in ("works on all", "safe on every", "any windows", "all windows", "guarantee"):
            self.assertNotIn(claim, low)
        for word in ("re" + "fund", "money" + " back", "buy now", "$" + "19", "http://", "https://"):
            # the page top and the footer of this repository README carry links on purpose; check the body only
            self.assertNotIn(word, low[low.index("new to this? start here"):].split("## more from vivaminima")[0])


if __name__ == "__main__":
    unittest.main()

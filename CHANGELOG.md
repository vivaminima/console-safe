# Changelog

## 2.0.0 — full version released free on GitHub (2026-12-11)

The full version, formerly sold separately, is now free and MIT-licensed in this repository.

### Earlier notes for 2.0.0
First release of Console Safe. Built on the Console Safe 1.0.0 checker (`engine/consolesafe.py`, unchanged).

- For every crash: file, line, function and code line from the traceback (your code, not Python's), and the
  character by name.
- Three fixes written for that line: `errors="replace"`, `sys.stdout.reconfigure`, an ASCII character (with the
  stand-in suggested when there is an obvious one).
- `--format github`: annotations for GitHub Actions. `examples/github-actions/console-safe.yml` is a ready workflow
  for `windows-latest`.
- `--format json` and `--format html` (one self-contained file). Paths are relative unless `--show-paths`.
- 23 tests.

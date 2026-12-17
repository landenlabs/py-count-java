#!/usr/bin/env python3
# ----------------------------------------------------------------------
# Copyright (c) 2026 LanDen Labs - Dennis Lang
# https://landenlabs.com
# ----------------------------------------------------------------------
"""Unit tests for count-java.py, using the sample files under tests/samples/.

Run with:
    python3 -m unittest discover -s tests -v
or:
    python3 tests/test_count_java.py
"""

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(TESTS_DIR)
SAMPLES_DIR = os.path.join(TESTS_DIR, "samples")
SCRIPT_PATH = os.path.join(PROJECT_DIR, "count-java.py")

spec = importlib.util.spec_from_file_location("count_java", SCRIPT_PATH)
pcj = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pcj)


def read(*parts):
    with open(os.path.join(SAMPLES_DIR, *parts), "r", encoding="utf-8") as f:
        return f.read()


class TestCountCodeLines(unittest.TestCase):
    """Verifies count_code_lines()/count_physical_lines() against hand-counted
    samples -- each expected value was cross-checked with `wc -l` and a manual
    tally of terminal semicolons/braces before being hardcoded here."""

    def test_locjava_wiki_example(self):
        # The exact example from https://sourceforge.net/p/locjava/wiki/Home/ :
        # 4 semicolons + 2 right braces = 6.
        text = read("basic", "Snoopy.java")
        self.assertEqual(pcj.count_code_lines(text), 6)
        self.assertEqual(pcj.count_physical_lines(text), 9)

    def test_for_header_semicolons_excluded(self):
        # Both semicolons inside for(int i=0, j=helper(1,2); i<10; i++) are
        # excluded, even with a nested function-call paren in the header.
        text = read("basic", "ForLoop.java")
        self.assertEqual(pcj.count_code_lines(text), 8)
        self.assertEqual(pcj.count_physical_lines(text), 14)

    def test_comments_are_ignored(self):
        # Semicolons/braces inside //, /* */ comments (including one on the
        # same line as real code) must not be counted.
        text = read("basic", "Comments.java")
        self.assertEqual(pcj.count_code_lines(text), 7)
        self.assertEqual(pcj.count_physical_lines(text), 15)

    def test_string_and_char_literals_are_skipped(self):
        # ';' and '}' inside string/char literals and a """ text block must
        # not be counted -- including a bare '}' char literal, which is the
        # easiest case to accidentally double-count as a right brace.
        text = read("basic", "Strings.java")
        self.assertEqual(pcj.count_code_lines(text), 7)
        self.assertEqual(pcj.count_physical_lines(text), 12)

    def test_nested_for_and_if_blocks(self):
        text = read("nested", "Nested.java")
        self.assertEqual(pcj.count_code_lines(text), 7)
        self.assertEqual(pcj.count_physical_lines(text), 12)

    def test_non_java_text_still_gets_a_count(self):
        # Not valid Java, but the scanner never parses -- it just counts
        # tokens, so plain text still produces a result.
        text = read("NotJava.txt")
        self.assertEqual(pcj.count_code_lines(text), 2)
        self.assertEqual(pcj.count_physical_lines(text), 1)

    def test_empty_text_has_no_lines_or_code(self):
        self.assertEqual(pcj.count_code_lines(""), 0)
        self.assertEqual(pcj.count_physical_lines(""), 0)


CLASSES_SAMPLE = """\
package demo;

// class InComment {
/* public class InBlockComment { */
public class WxDataAtak {
    private String s = "class InString {";
    private Class<?> k = WxDataAtak.class;
    private static final class UasCellProduct<T extends BaseWeatherData> {
    }
    interface Listener { void on(); }
    enum Mode { A, B }
    Runnable r = new Runnable() { public void run() {} };
}
"""


class TestFindClasses(unittest.TestCase):
    """Verifies find_classes() picks up the main class and inner classes,
    while ignoring comments, strings, .class literals and anonymous classes."""

    def test_main_and_inner_classes(self):
        found = pcj.find_classes(CLASSES_SAMPLE)
        self.assertEqual(found, [
            (5, "public class WxDataAtak {"),
            (8, "private static final class UasCellProduct<T extends BaseWeatherData> {"),
            (10, "interface Listener { void on(); }"),
            (11, "enum Mode { A, B }"),
        ])

    def test_no_classes(self):
        self.assertEqual(pcj.find_classes(read("NotJava.txt")), [])
        self.assertEqual(pcj.find_classes(""), [])

    def test_sample_files_have_one_class_each(self):
        for parts in (("basic", "Snoopy.java"), ("nested", "Nested.java")):
            text = read(*parts)
            self.assertLessEqual(len(pcj.find_classes(text)), 1, parts)


class TestArgs(unittest.TestCase):
    """Verifies --action abbreviations and --details optional count."""

    def test_action_abbreviations(self):
        for v in ("lines", "line", "lin", "l", "LINES"):
            self.assertEqual(pcj.parse_action(v), "lines")
        for v in ("classes", "class", "clas", "c"):
            self.assertEqual(pcj.parse_action(v), "classes")

    def test_action_invalid(self):
        for v in ("", "x", "linesx", "classesx"):
            with self.assertRaises(Exception):
                pcj.parse_action(v)

    def test_details_default_and_explicit(self):
        parser = pcj.build_parser()
        parse = lambda argv: parser.parse_args(pcj.normalize_details_arg(argv))
        self.assertIsNone(parse(["src"]).details)
        a = parse(["--details", "src"])
        self.assertEqual((a.details, a.paths), (10, ["src"]))
        a = parse(["src", "--details"])
        self.assertEqual((a.details, a.paths), (10, ["src"]))
        a = parse(["--details", "3", "src"])
        self.assertEqual((a.details, a.paths), (3, ["src"]))
        self.assertEqual(parse(["--details=4", "src"]).details, 4)
        self.assertEqual(parse(["src"]).action, "lines")
        self.assertEqual(parse(["--action", "clas", "src"]).action, "classes")


class TestFilterFiles(unittest.TestCase):
    """Verifies --include/--exclude-file/-path semantics."""

    FILES = ["src/main/WxData.java", "src/main/Other.java",
             "src/test/WxDataTest.java", "build/gen/WxGen.java"]

    def run_filter(self, **kw):
        import re
        compiled = {k: [re.compile(p) for p in v] for k, v in kw.items()}
        return pcj.filter_files(self.FILES, **compiled)

    def test_no_filters_keeps_everything(self):
        self.assertEqual(self.run_filter(), self.FILES)

    def test_include_file_matches_name_only(self):
        # "main" is in the path but not the name, so nothing matches.
        self.assertEqual(self.run_filter(include_file=["main"]), [])
        self.assertEqual(self.run_filter(include_file=["^Wx"]),
                         ["src/main/WxData.java", "src/test/WxDataTest.java", "build/gen/WxGen.java"])

    def test_exclude_file(self):
        self.assertEqual(self.run_filter(exclude_file=[r"Test\.java$"]),
                         ["src/main/WxData.java", "src/main/Other.java", "build/gen/WxGen.java"])

    def test_include_and_exclude_path(self):
        self.assertEqual(self.run_filter(include_path=["^src/"], exclude_path=["/test/"]),
                         ["src/main/WxData.java", "src/main/Other.java"])

    def test_multiple_includes_are_or_kinds_are_and(self):
        self.assertEqual(
            self.run_filter(include_path=["/main/", "/gen/"], include_file=["^Wx"]),
            ["src/main/WxData.java", "build/gen/WxGen.java"],
        )

    def test_exclude_wins_over_include(self):
        self.assertEqual(self.run_filter(include_file=["^Wx"], exclude_path=["^build/"],
                                         exclude_file=["Test"]),
                         ["src/main/WxData.java"])

    def test_bad_regex_is_rejected(self):
        with self.assertRaises(Exception):
            pcj.parse_regex("([")


class TestFindFiles(unittest.TestCase):
    """Verifies file/directory resolution and extension filtering."""

    def test_directory_scan_is_recursive_and_filters_by_extension(self):
        found = pcj.find_files([SAMPLES_DIR], {".java"})
        names = sorted(os.path.basename(p) for p in found)
        self.assertEqual(
            names, ["Comments.java", "ForLoop.java", "Nested.java", "Snoopy.java", "Strings.java"]
        )

    def test_explicit_file_is_counted_regardless_of_extension(self):
        not_java = os.path.join(SAMPLES_DIR, "NotJava.txt")
        found = pcj.find_files([not_java], {".java"})
        self.assertEqual(found, [not_java])

    def test_missing_path_is_skipped_not_raised(self):
        missing = os.path.join(SAMPLES_DIR, "does-not-exist.java")
        found = pcj.find_files([missing], {".java"})
        self.assertEqual(found, [])


class TestCli(unittest.TestCase):
    """End-to-end check that main() aggregates per-file counts correctly."""

    def test_summary_totals_across_sample_directory(self):
        result = subprocess.run(
            [sys.executable, SCRIPT_PATH, SAMPLES_DIR],
            capture_output=True, text=True, check=True,
        )
        # files=5, lines=62 (9+14+15+12+12), code=35 (6+8+7+7+7)
        self.assertIn("Java", result.stdout)
        java_line = next(line for line in result.stdout.splitlines() if line.startswith("Java"))
        self.assertEqual(java_line.split(), ["Java", "5", "62", "35"])

    def test_lines_details_lists_top_files(self):
        result = subprocess.run(
            [sys.executable, SCRIPT_PATH, "--details", "2", SAMPLES_DIR],
            capture_output=True, text=True, check=True,
        )
        out = result.stdout.splitlines()
        i = out.index("Top 2 files by code lines:")
        rows = [line.split() for line in out[i + 2:i + 4]]
        # ForLoop.java has the most code (8); four files tie at 7, path order breaks the tie.
        self.assertEqual(rows[0][:2], ["8", "14"])
        self.assertTrue(rows[0][2].endswith("ForLoop.java"))
        self.assertEqual(rows[1][0], "7")

    def test_classes_action_with_details(self):
        result = subprocess.run(
            [sys.executable, SCRIPT_PATH, "--action", "cl", "--details", SAMPLES_DIR],
            capture_output=True, text=True, check=True,
        )
        self.assertIn("classes", result.stdout.splitlines()[1])
        self.assertIn("Top 5 files by classes:", result.stdout)

    def _write_list(self, content):
        f = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False)
        f.write(content)
        f.close()
        self.addCleanup(os.remove, f.name)
        return f.name

    def _java_row(self, args, **kw):
        result = subprocess.run([sys.executable, SCRIPT_PATH] + args,
                                capture_output=True, text=True, check=True, **kw)
        return next(line for line in result.stdout.splitlines() if line.startswith("Java")).split()

    def test_path_list_file(self):
        # One file, one directory, a comment and a blank line.
        list_file = self._write_list(
            "# sample list\n\n%s\n  %s  \n" % (
                os.path.join(SAMPLES_DIR, "basic", "Snoopy.java"),
                os.path.join(SAMPLES_DIR, "nested"),
            )
        )
        # Snoopy (9 lines, 6 code) + Nested (12 lines, 7 code)
        self.assertEqual(self._java_row(["--path-list-file", list_file]), ["Java", "2", "21", "13"])
        # Short form, combined with a positional path (duplicates are de-duped).
        self.assertEqual(
            self._java_row(["--path", list_file, os.path.join(SAMPLES_DIR, "nested")]),
            ["Java", "2", "21", "13"],
        )

    def test_path_list_from_stdin(self):
        stdin = os.path.join(SAMPLES_DIR, "basic", "Snoopy.java") + "\n"
        self.assertEqual(self._java_row(["--path", "-"], input=stdin), ["Java", "1", "9", "6"])

    def test_missing_path_list_file_exits_nonzero(self):
        result = subprocess.run(
            [sys.executable, SCRIPT_PATH, "--path", os.path.join(SAMPLES_DIR, "nope.txt")],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("could not read path list", result.stderr)

    def test_cli_filters(self):
        # basic/ has Comments(15/7) ForLoop(14/8) Snoopy(9/6) Strings(12/7); nested/ has Nested(12/7).
        self.assertEqual(
            self._java_row([SAMPLES_DIR, "--exclude-path", "/nested/", "--exclude-file", "^S"]),
            ["Java", "2", "29", "15"],
        )
        self.assertEqual(
            self._java_row([SAMPLES_DIR, "--include-file", "^(Snoopy|Nested)"]),
            ["Java", "2", "21", "13"],
        )

    def test_no_paths_at_all_is_an_error(self):
        result = subprocess.run([sys.executable, SCRIPT_PATH], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)

    def test_missing_path_exits_nonzero(self):
        result = subprocess.run(
            [sys.executable, SCRIPT_PATH, os.path.join(SAMPLES_DIR, "nope")],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 1)


if __name__ == "__main__":
    unittest.main()

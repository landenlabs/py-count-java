#!/usr/bin/env python3
# ----------------------------------------------------------------------
# Copyright (c) 2026 LanDen Labs - Dennis Lang
# https://landenlabs.com
# ----------------------------------------------------------------------
"""count-java - Count Java "lines of code" (locjava rule set) or classes per file.

Reimplements the counting rule described by the locjava tool
(https://sourceforge.net/p/locjava/wiki/Home/):

    The number of lines is computed as the number of terminal semicolons
    and right braces.  Semicolons within a for statement are not counted.
    Comment statements are ignored.

The scanner does a lexical pass rather than a full parse, so it also
tracks string/char literals and comments closely enough to avoid counting
semicolons or braces that only appear inside them.  Since it never
validates grammar, it will happily produce a count for C code, pseudocode,
or any plain text file -- same as the original tool.

With --action classes it instead counts class / interface / enum
declarations per file (a top-level class plus any inner classes), using
the same comment/literal-aware scan so declarations inside comments or
strings are ignored.
"""

import argparse
import os
import re
import sys

VERSION = "v0.1.0"

IDENT_CHARS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_$"
)

LANGUAGE_BY_EXT = {
    ".java": "Java",
}

ACTIONS = ("lines", "classes")
DEFAULT_DETAILS = 10

# A type declaration: the class/interface/enum keyword followed by a name.
# Not preceded by an identifier char or '.', so "Foo.class" and
# "subclass" don't match.  "@interface" (annotation types) does match.
CLASS_DECL_RE = re.compile(r"(?<![\w$.])(class|interface|enum)\s+([A-Za-z_$][\w$]*)")


# ---------------------------------------------------------------------------
# Counting
# ---------------------------------------------------------------------------

def count_code_lines(text):
    """Count terminal semicolons and right braces, per the locjava rule set.

    Comments and string/char literals are skipped so that punctuation
    inside them is never counted.  Semicolons that appear directly inside
    a for-statement's own "( ... )" header are excluded; braces are always
    counted, including ones inside a for header (e.g. a lambda block).
    """
    n = len(text)
    i = 0
    code_count = 0
    paren_depth = 0
    for_header_depths = []  # stack of paren_depth values that are for(...) headers
    last_ident = ""

    while i < n:
        c = text[i]

        if c == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            last_ident = ""
            continue

        if c == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            end = text.find("*/", i)
            i = n if end == -1 else end + 2
            last_ident = ""
            continue

        if c == '"':
            # Java 15+ text block: """ ... """
            if text[i:i + 3] == '"""':
                end = text.find('"""', i + 3)
                i = n if end == -1 else end + 3
            else:
                i += 1
                while i < n and text[i] != '"':
                    i += 2 if text[i] == "\\" else 1
                i += 1
            last_ident = ""
            continue

        if c == "'":
            i += 1
            while i < n and text[i] != "'":
                i += 2 if text[i] == "\\" else 1
            i += 1
            last_ident = ""
            continue

        if c in IDENT_CHARS:
            j = i
            while j < n and text[j] in IDENT_CHARS:
                j += 1
            last_ident = text[i:j]
            i = j
            continue

        if c == "(":
            paren_depth += 1
            if last_ident == "for":
                for_header_depths.append(paren_depth)
            last_ident = ""
            i += 1
            continue

        if c == ")":
            if for_header_depths and for_header_depths[-1] == paren_depth:
                for_header_depths.pop()
            paren_depth = max(0, paren_depth - 1)
            last_ident = ""
            i += 1
            continue

        if c == ";":
            in_for_header = bool(for_header_depths) and for_header_depths[-1] == paren_depth
            if not in_for_header:
                code_count += 1
            last_ident = ""
            i += 1
            continue

        if c == "}":
            code_count += 1
            last_ident = ""
            i += 1
            continue

        if c.isspace():
            i += 1
            continue

        last_ident = ""
        i += 1

    return code_count


def mask_comments_and_literals(text):
    """Return text with comments and string/char literals replaced by spaces.

    Newlines are preserved so offsets and line numbers still line up with
    the original text.  Uses the same lexical rules as count_code_lines().
    """
    out = list(text)
    n = len(text)
    i = 0

    def blank(start, end):
        for k in range(start, min(end, n)):
            if out[k] != "\n":
                out[k] = " "

    while i < n:
        c = text[i]
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            end = text.find("\n", i)
            end = n if end == -1 else end
        elif c == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            end = n if end == -1 else end + 2
        elif c == '"' and text[i:i + 3] == '"""':
            end = text.find('"""', i + 3)
            end = n if end == -1 else end + 3
        elif c in "\"'":
            j = i + 1
            while j < n and text[j] != c:
                j += 2 if text[j] == "\\" else 1
            end = j + 1
        else:
            i += 1
            continue
        blank(i, end)
        i = end

    return "".join(out)


def find_classes(text):
    """Return a list of (line_number, source_line) for each class, interface
    or enum declaration in text -- the main class plus any inner classes.
    Anonymous classes (new Foo() { ... }) have no declaration and aren't
    counted.  source_line is the original line, stripped of whitespace.
    """
    masked = mask_comments_and_literals(text)
    lines = text.splitlines()
    found = []
    for m in CLASS_DECL_RE.finditer(masked):
        line_no = masked.count("\n", 0, m.start()) + 1
        src = lines[line_no - 1].strip() if line_no <= len(lines) else m.group(0)
        found.append((line_no, src))
    return found


def count_physical_lines(text):
    if not text:
        return 0
    return len(text.splitlines())


# ---------------------------------------------------------------------------
# File discovery
# ---------------------------------------------------------------------------

def language_for(path):
    ext = os.path.splitext(path)[1].lower()
    return LANGUAGE_BY_EXT.get(ext, ext[1:].upper() if ext else "(no extension)")


def find_files(paths, extensions):
    """Resolve explicit files and directories (scanned recursively) into a
    flat, de-duplicated list of file paths.  Explicit files are always
    included regardless of extension; directories are filtered to the
    given extensions and skip hidden (dot) subdirectories.
    """
    seen = set()
    files = []

    def add(path):
        real = os.path.realpath(path)
        if real not in seen:
            seen.add(real)
            files.append(path)

    for path in paths:
        if os.path.isfile(path):
            add(path)
        elif os.path.isdir(path):
            for root, dirs, names in os.walk(path):
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                for name in names:
                    ext = os.path.splitext(name)[1].lower()
                    if ext in extensions:
                        add(os.path.join(root, name))
        else:
            print("Warning: path not found: %s" % path, file=sys.stderr)

    return files


def read_path_list(list_file):
    """Read file/directory paths from list_file, one per line ("-" = stdin).

    Blank lines and lines starting with "#" are skipped; surrounding
    whitespace is trimmed.  Relative paths are resolved against the current
    directory, same as paths given on the command line (so the output of
    e.g. "find . -name '*.java'" can be used directly).
    """
    if list_file == "-":
        lines = sys.stdin.read().splitlines()
    else:
        with open(list_file, "r", encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    paths = []
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#"):
            paths.append(line)
    return paths


def normalized_path(path):
    """Path as matched by --include-path/--exclude-path: normalized, with
    "/" separators on every OS so one pattern works on macOS and Windows."""
    return os.path.normpath(path).replace(os.sep, "/")


def filter_files(files, include_file=(), exclude_file=(), include_path=(), exclude_path=()):
    """Keep files that pass the name/path regex filters.

    Each argument is a list of compiled regexes, matched with re.search
    (anchor with ^...$ for a whole-string match).  File patterns match the
    base name; path patterns match the normalized path.  A file is kept when
    it matches at least one include of each kind given (no includes of a
    kind = everything passes) and none of the excludes.  Excludes win.
    """
    kept = []
    for path in files:
        name = os.path.basename(path)
        full = normalized_path(path)
        if include_file and not any(r.search(name) for r in include_file):
            continue
        if include_path and not any(r.search(full) for r in include_path):
            continue
        if any(r.search(name) for r in exclude_file):
            continue
        if any(r.search(full) for r in exclude_path):
            continue
        kept.append(path)
    return kept


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------

def print_report(results, by_file, value_label="code"):
    """Print a cloc-style table.  results is a list of (path, lines, value)
    where value is the code-line count or the class count."""
    by_language = {}
    for path, lines, value in results:
        lang = language_for(path)
        agg = by_language.setdefault(lang, [0, 0, 0])
        agg[0] += 1
        agg[1] += lines
        agg[2] += value

    sep = "-" * 60
    print(sep)
    print("%-24s %10s %10s %10s" % ("Language", "files", "lines", value_label))
    print(sep)

    if by_file:
        for path, lines, value in results:
            print("%-24s %10s %10d %10d" % (path, "", lines, value))
        print(sep)

    total_files = total_lines = total_value = 0
    for lang in sorted(by_language):
        n_files, n_lines, n_value = by_language[lang]
        print("%-24s %10d %10d %10d" % (lang, n_files, n_lines, n_value))
        total_files += n_files
        total_lines += n_lines
        total_value += n_value
    print(sep)

    if len(by_language) > 1:
        print("%-24s %10d %10d %10d" % ("SUM:", total_files, total_lines, total_value))
        print(sep)


def top_n(results, n):
    """Top n results by value (descending), ties broken by path."""
    return sorted(results, key=lambda r: (-r[2], r[0]))[:max(0, n)]


def print_line_details(results, n):
    top = top_n(results, n)
    print()
    print("Top %d file%s by code lines:" % (len(top), "" if len(top) == 1 else "s"))
    print("%10s %10s  %s" % ("code", "lines", "file"))
    for path, lines, code in top:
        print("%10d %10d  %s" % (code, lines, path))


def print_class_details(results, classes_by_path, n):
    top = top_n(results, n)
    print()
    print("Top %d file%s by classes:" % (len(top), "" if len(top) == 1 else "s"))
    for path, _lines, count in top:
        print("%10d  %s" % (count, path))
        for line_no, src in classes_by_path.get(path, []):
            print("%10s  %6d: %s" % ("", line_no, src))


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

def parse_action(value):
    """Resolve an action name or unambiguous prefix ("line", "clas", "c")."""
    v = value.strip().lower()
    # Any prefix of the action name; "class" is a prefix of "classes".
    matches = [a for a in ACTIONS if v and a.startswith(v)]
    if len(matches) != 1:
        raise argparse.ArgumentTypeError(
            "invalid action %r (choose from %s; abbreviations allowed)" % (value, ", ".join(ACTIONS))
        )
    return matches[0]


def parse_regex(value):
    try:
        return re.compile(value)
    except re.error as e:
        raise argparse.ArgumentTypeError("invalid regex %r: %s" % (value, e))


def parse_details(value):
    try:
        n = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("--details expects a whole number, got %r" % value)
    if n < 1:
        raise argparse.ArgumentTypeError("--details must be at least 1, got %d" % n)
    return n


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def normalize_details_arg(argv):
    """Let "--details" take an optional count without swallowing a path.

    argparse's nargs="?" would treat "--details src/" as a count of "src/".
    If the token after --details isn't a number, insert the default count
    so the token is still parsed as a FILE_OR_DIR.
    """
    out = []
    i = 0
    while i < len(argv):
        tok = argv[i]
        out.append(tok)
        if tok == "--":
            out.extend(argv[i + 1:])
            break
        if tok == "--details":
            nxt = argv[i + 1] if i + 1 < len(argv) else None
            if nxt is None or not nxt.lstrip("-").isdigit():
                out.append(str(DEFAULT_DETAILS))
        i += 1
    return out


def build_parser():
    parser = argparse.ArgumentParser(
        prog="count-java",
        description=f"count-java {VERSION}\n"
                     "Count Java lines of code using the locjava rule set "
                     "(terminal semicolons + right braces),\n"
                     "or count class/interface/enum declarations per file.",
        epilog="""Examples:
  count-java.py file1.java file2.java
  count-java.py dir1 dir2/subdir
  count-java.py file1.java dir1 --by-file
  count-java.py --ext java,jav src/
  count-java.py --details src/                  # top 10 files by code lines
  count-java.py --action classes src/
  count-java.py --action clas --details 5 src/  # top 5 files by classes, with declarations
  count-java.py --path-list-file files.txt      # paths read from a file, one per line
  count-java.py --path files.txt src/           # short form, combined with a directory
  find src -name '*.java' | count-java.py --path -
  count-java.py --exclude-file 'Test\\.java$' --exclude-path '/build/' src/
  count-java.py --include-path '/main/' --include-file '^Wx' src/

Filters: --include-file/--exclude-file match the file name, --include-path/
--exclude-path match the path (with "/" separators). A file must match at least
one include of each kind given and no exclude; excludes win. Filters apply to
every file, including explicit FILE_OR_DIR and --path-list-file entries.
""",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument(
        "paths", nargs="*", metavar="FILE_OR_DIR",
        help="Java files and/or directories to scan (directories are scanned recursively)",
    )
    parser.add_argument(
        "--path-list-file", "--path", dest="path_list_files", action="append", default=[],
        metavar="FILENAME",
        help="Read FILE_OR_DIR paths from FILENAME, one per line (\"-\" = stdin).\n"
             "Blank lines and # comments are skipped. May be repeated and combined\n"
             "with FILE_OR_DIR arguments. Short form: --path",
    )
    parser.add_argument(
        "--action", type=parse_action, default="lines", metavar="lines|classes",
        help="What to count (default: lines). Abbreviations allowed, e.g. line, l, clas, c.\n"
             "  lines   - code lines (terminal semicolons + right braces)\n"
             "  classes - class/interface/enum declarations, incl. inner classes",
    )
    parser.add_argument(
        "--details", type=parse_details, nargs="?", const=DEFAULT_DETAILS, default=None,
        metavar="N",
        help="Also list the top N files (default N: %d) with the most code lines,\n"
             "or with --action classes, the most classes plus their declaration lines" % DEFAULT_DETAILS,
    )
    for flag, dest, what, verb in (
        ("--include-file", "include_file", "file name", "Only count files whose"),
        ("--exclude-file", "exclude_file", "file name", "Skip files whose"),
        ("--include-path", "include_path", "full path", "Only count files whose"),
        ("--exclude-path", "exclude_path", "full path", "Skip files whose"),
    ):
        parser.add_argument(
            flag, dest=dest, type=parse_regex, action="append", default=[],
            metavar="REGEX",
            help="%s %s matches REGEX (re.search; repeatable)" % (verb, what),
        )
    parser.add_argument(
        "--ext", default="java", metavar="EXT[,EXT...]",
        help="Comma-separated extensions to include when scanning directories "
             "(default: java); explicit file arguments are always counted",
    )
    parser.add_argument(
        "--by-file", action="store_true",
        help="Show a row per file in addition to the per-language totals",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    return parser


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    parser = build_parser()
    args = parser.parse_args(normalize_details_arg(argv))
    extensions = {"." + e.strip().lstrip(".").lower() for e in args.ext.split(",") if e.strip()}

    paths = list(args.paths)
    for list_file in args.path_list_files:
        try:
            paths.extend(read_path_list(list_file))
        except OSError as e:
            print("Error: could not read path list %s: %s" % (list_file, e), file=sys.stderr)
            sys.exit(1)
    if not args.paths and not args.path_list_files:
        parser.error("give at least one FILE_OR_DIR or --path-list-file FILENAME")

    files = filter_files(
        find_files(paths, extensions),
        args.include_file, args.exclude_file, args.include_path, args.exclude_path,
    )
    if not files:
        print("No files found to count.", file=sys.stderr)
        sys.exit(1)

    results = []
    classes_by_path = {}
    for path in files:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError as e:
            print("Warning: could not read %s: %s" % (path, e), file=sys.stderr)
            continue
        if args.action == "classes":
            classes = find_classes(text)
            classes_by_path[path] = classes
            results.append((path, count_physical_lines(text), len(classes)))
        else:
            results.append((path, count_physical_lines(text), count_code_lines(text)))

    if args.action == "classes":
        print_report(results, args.by_file, value_label="classes")
        if args.details:
            print_class_details(results, classes_by_path, args.details)
    else:
        print_report(results, args.by_file)
        if args.details:
            print_line_details(results, args.details)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        sys.exit(130)

<table border="0">
  <tr>
    <td>
      <!-- VERSION -->v0.1.0<br>
      <!-- DATE -->16-Sep-2026<br>
      macOS &nbsp;|&nbsp; Windows &nbsp;|&nbsp; Linux<br>
      <a href="https://landenlabs.com">Home</a>
    </td>
    <td>
      <a href="https://landenlabs.com">
        <img src="screens/landenlabs_400.webp" width="300" alt="LanDen Labs">
      </a>
    </td>
  </tr>
</table>

<img src="icon.png" width="72" align="left" alt="py-count-java icon">

# py-count-java

A cross-platform CLI (`count-java.py`) that counts Java "lines of code" the way
[locjava](https://sourceforge.net/p/locjava/wiki/Home/) does: a line is a
terminal semicolon or a right brace, comments are ignored, and semicolons
inside a `for (...)` header don't count. Output is a `cloc`-style
files / lines / code table. It can also count classes per file
(`--action classes`) and list the biggest files (`--details`).

**By [LanDen Labs](https://github.com/landenlabs) (2026)**

---

## Counting rules

- **A line of code is a terminal `;` or a `}`.** Nothing else is counted.
- **Semicolons inside a `for (...)` header are excluded** — the two
  separators in `for (int i = 0; i < 10; i++)` don't count, but a semicolon
  ending the loop body (or a single-statement body) still does.
- **Comments are ignored.** `//` line comments, `/* ... */` block comments,
  and `"""..."""` text blocks are skipped so punctuation inside them is
  never counted.
- **String and char literals are skipped too**, so a `;` or `}` inside
  `"a;b}"` or `';'` isn't mistaken for code.
- **No real parsing happens.** This is a lexical scan, not a Java grammar
  parser, so — like the original locjava — it will happily produce a count
  for invalid Java, C-like code, or plain text.

For example, this snippet has a line count of 6 (four semicolons, two
right braces):

```java
void Snoopy()
{
    int x = 0, y = 1;
    x = x + 1; y = y + 3;
    if (x == 10)
    {
        y = 0;
    }
}
```

## Usage

```bash
count-java.py file1.java file2.java
count-java.py dir1 dir2/subdir
count-java.py file1.java dir1 --by-file
count-java.py --ext java,jav src/
count-java.py --details src/                   # + top 10 files by code lines
count-java.py --action classes src/            # count classes instead of lines
count-java.py --action clas --details 5 src/   # + top 5 files by classes, with declarations
count-java.py --path-list-file files.txt       # paths read from a file, one per line
count-java.py --path files.txt src/            # short form; combine with other paths
find src -name '*.java' | count-java.py --path -
count-java.py --exclude-file 'Test\.java$' --exclude-path '/build/' src/
count-java.py --include-path '/main/' --include-file '^Wx' src/
```

Files are counted directly regardless of extension; directories are
scanned recursively for files matching `--ext` (default `java`), skipping
hidden (dot) subdirectories.

### Options

| Flag | Purpose |
| ---- | ------- |
| `--action lines\|classes` | What to count (default `lines`). Abbreviations allowed: `line`, `l`, `clas`, `c`, ... |
| `--details [N]` | Also list the top `N` files (default 10): by code lines, or with `--action classes` by class count plus each file's class declaration lines |
| `--path-list-file FILENAME` | Read file/directory paths from `FILENAME`, one per line (`-` = stdin). Short form `--path`. Repeatable; combines with positional paths |
| `--include-file REGEX` | Only count files whose **name** matches `REGEX` (repeatable) |
| `--exclude-file REGEX` | Skip files whose **name** matches `REGEX` (repeatable) |
| `--include-path REGEX` | Only count files whose **path** matches `REGEX` (repeatable) |
| `--exclude-path REGEX` | Skip files whose **path** matches `REGEX` (repeatable) |
| `--ext EXT[,EXT...]` | Extensions to match when scanning directories (default: `java`) |
| `--by-file` | Also print a row per file, before the per-language totals |
| `--version` | Print version and exit |
| `--help` | Show full usage and examples |

### Counting classes

`--action classes` counts `class`, `interface`, `enum` (and `@interface`)
declarations in each file -- the top-level class plus any inner/nested
classes. Declarations inside comments or string literals are ignored, as are
`Foo.class` literals; anonymous classes (`new Runnable() { ... }`) have no
declaration and aren't counted. The table's last column becomes `classes`.

With `--details`, each top file is followed by its declaration lines:

```
Top 2 files by classes:
         3  src/WxDataAtak.java
                 12: public class WxDataAtak {
                 40: private static final class UasCellProduct<T extends BaseWeatherData> {
                 88: enum Mode {
         1  src/Other.java
                  5: public class Other {
```

### Path list files

`--path-list-file FILENAME` (or `--path FILENAME`) reads paths from a file,
one per line. Each entry may be a file or a directory (directories are
scanned recursively, same as on the command line). Blank lines and lines
starting with `#` are skipped, and relative paths are resolved against the
current directory, so `find` output can be used as-is. Use `-` to read the
list from stdin.

### Name and path filters

`--include-file` / `--exclude-file` match the file's base name;
`--include-path` / `--exclude-path` match its path (normalized, with `/`
separators on every OS). Patterns are Python regexes matched with
`re.search`, so they match anywhere -- anchor with `^`/`$` for a whole
match, and use `(?i)` for case-insensitive. Each option can be repeated.

A file is counted when it matches at least one include of each kind given
(no includes of a kind means everything passes) and none of the excludes --
excludes always win. Filters apply after `--ext`, to every file, including
explicit paths and `--path-list-file` entries. Directories are still walked;
`--exclude-path '/build/'` drops the files under `build/`, it doesn't prune the walk.

`--details` takes an optional count; when the next argument isn't a number
it's treated as a path, so `--details src/` means "top 10 in `src/`".

### Sample output

```
------------------------------------------------------------
Language                      files      lines       code
------------------------------------------------------------
Java                              12       3456       2100
------------------------------------------------------------
```

---

## Testing

Unit tests live under `tests/` and run on the standard library `unittest`
module -- no extra dependencies. `tests/samples/` holds a handful of small
`.java` files (plus one plain `.txt` file), each hand-verified against
`wc -l` and a manual semicolon/brace tally before being hardcoded as the
expected values in `tests/test_count_java.py`:

| Sample | Exercises |
| ------ | --------- |
| `basic/Snoopy.java` | The exact example from the locjava wiki (expected count: 6) |
| `basic/ForLoop.java` | `for (...)` header semicolon exclusion, including a nested function-call paren |
| `basic/Comments.java` | `//` and `/* ... */` comments carrying decoy `;`/`}` tokens |
| `basic/Strings.java` | String/char literals and a `"""` text block, including a bare `'}'` char literal |
| `nested/Nested.java` | Recursive directory scanning (lives in a subdirectory) |
| `NotJava.txt` | Non-`.java` files are skipped during directory scans but still counted when passed explicitly |

Run the suite from the repo root:

```bash
python3 -m unittest discover -s tests -v
```

Coverage: `count_code_lines()` / `count_physical_lines()` unit checks, `find_classes()`
(main + inner classes, ignoring comments/strings/`.class`/anonymous classes),
`--action` abbreviations, `--details` optional-count parsing, `--path-list-file` reading, `filter_files()` include/exclude rules, `find_files()`
directory-recursion / extension-filter / missing-path behavior, and subprocess-level
CLI checks (aggregate totals, `--details` output for both actions, non-zero exit on a
missing path).

---

## Project structure

```
py-count-java/
├── count-java.py                # Main script (single-file CLI; hardcodes VERSION = "vX.Y.Z")
├── VERSION                      # Bare X.Y.Z, mirrors count-java.py's VERSION literal
├── set-version.bash             # Bump version, commit, tag, push (macOS/Linux)
├── set-version.ps1              # Bump version, commit, tag, push (Windows)
├── icon.png                     # App icon: baked into the release binaries, shown in README
├── icon.icns                    # App icon baked into the macOS release build
├── icon.ico                     # App icon baked into the Windows release build
├── make-icons.py                # Regenerate icon.icns/icon.ico from icon.png
├── requirements.txt
├── README.md
├── LICENSE
├── screens/                     # Images used in this README
├── tests/                       # unittest suite + sample .java files (see Testing)
└── .github/workflows/build.yml  # Tag-triggered build + GitHub Release
```

---

## Releasing

Versions are bumped with `set-version.bash` (or `set-version.ps1` on Windows), run from
the repo root:

```bash
./set-version.bash -version 0.1.1 -message "Handle Java text blocks"
```

This updates `VERSION`, the `VERSION` literal hardcoded in `count-java.py`, and the
version/date markers at the top of this README that feed the release build above.

---

## License

Apache 2.0 © [LanDen Labs](https://github.com/landenlabs) 2026

"""Shared string, numeric and write guards for generated Cadence SKILL."""
from __future__ import annotations

import math


def quote(value: str) -> str:
    if not isinstance(value, str) or not value.isprintable() and value:
        raise ValueError(f"Invalid SKILL string: {value!r}")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def name(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Empty OA identifier: {value!r}")
    return quote(value)


def number(x: float) -> str:
    if not math.isfinite(x):
        raise ValueError(f"Non-finite SKILL number: {x}")
    return repr(float(x))


def balanced(source: str) -> bool:
    """Check generated source outside strings and line comments. Not a SKILL interpreter."""
    depth = 0
    string = escaped = comment = False
    for ch in source:
        if comment:
            comment = ch != "\n"
        elif escaped:
            escaped = False
        elif string:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                string = False
        elif ch == '"':
            string = True
        elif ch == ";":
            comment = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return False
    return not string and depth == 0


def write_guard(lib: str, cell: str, view: str, backup: str | None) -> str:
    """Require an unused backup before replacing an existing, closed target."""
    for item in (lib, cell, view):
        name(item)
    if backup is None:
        return """
    when(ddGetObj(lib cell view)
      error("Target exists. Choose a new view or provide an unused backup_view."))"""
    if backup.casefold() == view.casefold():
        raise ValueError("backup_view must differ from target view")
    bak = name(backup)
    return f"""
    when(ddGetObj(lib cell view)
      let((src bak)
        when(ddGetObj(lib cell {bak}) || dbFindOpenCellViewByName(lib cell {bak})
          error("Backup view already exists. Choose a fresh name."))
        src = dbOpenCellViewByType(lib cell view nil "r")
        unless(src error("Cannot open original for backup"))
        unwindProtect(
          progn(
            bak = dbCopyCellView(src lib cell {bak} nil nil nil)
            unless(bak error("Backup failed. Target untouched."))
            unless(dbClose(bak) error("Backup close failed")))
          dbClose(src))
        unless(ddGetObj(lib cell {bak}) error("Backup not found after copy"))))"""


# A small transport for read-only OA helpers. Strings are hex-free, printable ASCII.
# Write SKILL association lists as JSON arrays and preserve nil as an empty list.
OA_WRITE_JSON_SKILL = r"""
procedure(_schKitWriteJsonValue(fp val)
  cond(
    (listp(val) || !val
      fprintf(fp "[")
      let((sep)
        foreach(item val
          when(sep fprintf(fp ","))
          _schKitWriteJsonValue(fp item)
          sep = t))
      fprintf(fp "]"))
    (stringp(val)
      unless(rexMatchp("^[ -~]*$" val) error("Require printable ASCII for CIW JSON transport"))
      fprintf(fp "%L" val))
    (numberp(val) fprintf(fp "%L" val))
    (t error("Unsupported SKILL value in JSON export: %L" val))))

procedure(_schKitWriteJson(path val)
  let((fp)
    when(isFile(path) error("Output file already exists: %s" path))
    fp = outfile(path)
    unless(fp error("Cannot write %s" path))
    unwindProtect(
      progn(_schKitWriteJsonValue(fp val) fprintf(fp "\n"))
      close(fp))
    path))
"""

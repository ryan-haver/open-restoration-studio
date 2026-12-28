"""Shared SRT framing. Each importer applies its own clock and text policy."""

import re

from .core import Problem, require

STAMP = re.compile(r"(\d{2,}):([0-5]\d):([0-5]\d)[,.](\d{3})")


def millis(value):
    match = STAMP.fullmatch(value.strip())
    require(match, "Use plain SRT times with milliseconds.")
    h, m, s, ms = map(int, match.groups())
    return ((h * 60 + m) * 60 + s) * 1000 + ms


def entries(path):
    """Preserve physical line numbers even after extra blank separators."""
    count = 0
    block = []
    try:
        with path.open(encoding="utf-8-sig") as source:
            for number, line in enumerate(source, 1):
                if line.strip():
                    block.append((number, line.rstrip("\n")))
                elif block:
                    count += 1
                    yield parse_block(block, count)
                    block = []
    except UnicodeDecodeError as exc:
        raise Problem("Save the subtitle file as UTF-8 before importing.") from exc
    if block:
        yield parse_block(block, count + 1)
    elif not count:
        raise Problem("The subtitle file is empty.")


def parse_block(block, index):
    if block[0][1].strip().isdecimal():
        block = block[1:]
    require(
        len(block) >= 2 and block[0][1].count("-->") == 1,
        f"Check the time range of subtitle {index}.",
    )
    start, stop = map(millis, block[0][1].split("-->"))
    for number, line in block[1:]:
        if re.match(r"^\s*\d+:\d+:\d+.*?-->", line):
            raise Problem(f"Missing blank line before the subtitle at line {number}.")
    return start, stop, "\n".join(line for _, line in block[1:]).strip()

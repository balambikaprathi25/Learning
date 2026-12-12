#!/usr/bin/env python3
"""Extract the shell commands typed in an asciinema v2 recording.

Reads inventree-day1.cast, replays the output stream on a small screen
emulator, and prints every command line that follows the shell prompt.
"""

import json
import re
import sys

cast_path = sys.argv[1] if len(sys.argv) > 1 else "inventree-day1.cast"
out_path = sys.argv[2] if len(sys.argv) > 2 else ""

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07|\x1b[=>]|\x1b\([A-Za-z0-9]")

PROMPT = "\u279c"  # the arrow in the starship prompt


def load_output(path):
    chunks = []
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        fh.readline()  # header
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                _t, kind, data = json.loads(line)
            except ValueError:
                continue
            if kind == "o":
                chunks.append(data)
    return "".join(chunks)


def replay(text, width=200, max_rows=400):
    """Very small terminal: keeps a list of rows and a cursor."""
    rows = [[]]
    row = 0
    col = 0

    def ensure():
        while len(rows) <= row:
            rows.append([])

    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\x1b":
            m = ANSI.match(text, i)
            if m:
                seq = m.group(0)
                # erase in line
                if seq.endswith("K"):
                    del rows[row][col:]
                elif seq.endswith("A"):
                    row = max(0, row - 1)
                elif seq.endswith("B"):
                    row = row + 1
                    ensure()
                elif seq.endswith("J") and seq.endswith("2J"):
                    rows = [[]]
                    row = col = 0
                i = m.end()
                continue
            i += 1
            continue
        if ch == "\r":
            col = 0
        elif ch == "\n":
            row += 1
            ensure()
            col = 0
        elif ch == "\b":
            col = max(0, col - 1)
            if col < len(rows[row]):
                del rows[row][col]
        elif ch in ("\x00", "\x07", "\x0f", "\x0e"):
            pass
        else:
            ensure()
            r = rows[row]
            while len(r) < col:
                r.append(" ")
            if col < len(r):
                r[col] = ch
            else:
                r.append(ch)
            col += 1
        i += 1
    return ["".join(r) for r in rows]


def main():
    plain = replay(load_output(cast_path))
    commands = []
    for line in plain:
        if PROMPT not in line:
            continue
        # Take the text after the last "$ " of the prompt
        tail = line.split(PROMPT, 1)[1]
        parts = tail.split("$ ", 1)
        if len(parts) < 2:
            continue
        cmd = parts[1].strip()
        if not cmd:
            continue
        if commands and commands[-1] == cmd:
            continue
        commands.append(cmd)

    text = "\n".join(commands) + "\n"
    if out_path:
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(f"{len(commands)} commands written to {out_path}")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()

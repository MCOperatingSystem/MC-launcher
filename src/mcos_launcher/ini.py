# SPDX-License-Identifier: GPL-3.0-or-later
"""Prism's .cfg files (QSettings INI): changes only our keys, keeps every other line as it is."""

import os


def read_lines(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().splitlines()
    except OSError:
        return []


def _section_of(line):
    s = line.strip()
    if s.startswith("[") and s.endswith("]"):
        return s[1:-1]
    return None


def get(lines, section, key):
    current = None
    for line in lines:
        name = _section_of(line)
        if name is not None:
            current = name
            continue
        if current == section and "=" in line:
            k, v = line.split("=", 1)
            if k.strip() == key:
                return v
    # Prism writes [General] keys at the top without a header too
    if section == "General":
        for line in lines:
            if _section_of(line) is not None:
                break
            if "=" in line and line.split("=", 1)[0].strip() == key:
                return line.split("=", 1)[1]
    return None


def set_values(lines, section, values):
    """Returns new lines with values set (None removes the key)."""
    out = list(lines)
    remaining = dict(values)
    current = None
    found_section = False
    last_line = None  # index after which new keys of the section go
    i = 0
    while i < len(out):
        name = _section_of(out[i])
        if name is not None:
            current = name
            if name == section:
                found_section = True
                last_line = i
            i += 1
            continue
        if current == section and "=" in out[i]:
            k = out[i].split("=", 1)[0].strip()
            if k in remaining:
                v = remaining.pop(k)
                if v is None:
                    del out[i]
                    continue
                out[i] = f"{k}={v}"
            last_line = i
        i += 1
    new = [f"{k}={v}" for k, v in remaining.items() if v is not None]
    if new:
        if not found_section:
            if out and out[-1].strip():
                out.append("")
            out.append(f"[{section}]")
            last_line = len(out) - 1
        out[last_line + 1:last_line + 1] = new
    return out


def write(path, lines):
    text = "\n".join(lines) + ("\n" if lines else "")
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return
    except OSError:
        pass
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".mcos-tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def update(path, section, values):
    write(path, set_values(read_lines(path), section, values))

#!/usr/bin/python3
"""Minimal gettext tooling, so contributors need nothing but Python.

  python3 tools/i18n.py extract     # source code → po/kokpit.pot
  python3 tools/i18n.py update      # add new strings from the .pot to every po/*.po
  python3 tools/i18n.py compile [DIR]   # po/*.po → DIR/<lang>/LC_MESSAGES/kokpit.mo (default: ./locale)
  python3 tools/i18n.py check       # list untranslated strings

Translators: copy po/kokpit.pot to po/<lang>.po, fill in the msgstr lines, run `compile`.
"""
import ast
import glob
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCES = ["kokpit.py", "hw.py", "keys.py", "display.py", "kokpit-helper"]
POT = os.path.join(ROOT, "po", "kokpit.pot")


def esc(s):
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")


def unesc(s):
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            out.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\"}.get(s[i + 1], s[i + 1]))
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def extract():
    found = {}  # msgid -> [locations]
    for name in SOURCES:
        path = os.path.join(ROOT, name)
        tree = ast.parse(open(path, encoding="utf-8").read(), name)
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_"
                    and node.args and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)):
                found.setdefault(node.args[0].value, []).append(f"{name}:{node.lineno}")
    os.makedirs(os.path.dirname(POT), exist_ok=True)
    with open(POT, "w", encoding="utf-8") as f:
        f.write('msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n')
        for msgid, locs in found.items():
            f.write(f"#: {' '.join(locs)}\nmsgid \"{esc(msgid)}\"\nmsgstr \"\"\n\n")
    print(f"{len(found)} strings → {os.path.relpath(POT, ROOT)}")
    return found


def parse_po(path):
    entries, cur, field = {}, {}, None
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line.startswith("msgid "):
            if "msgid" in cur:
                entries[cur["msgid"]] = cur.get("msgstr", "")
            cur, field = {"msgid": unesc(line[7:-1])}, "msgid"
        elif line.startswith("msgstr "):
            cur["msgstr"], field = unesc(line[8:-1]), "msgstr"
        elif line.startswith('"') and field:
            cur[field] = cur.get(field, "") + unesc(line[1:-1])
    if "msgid" in cur:
        entries[cur["msgid"]] = cur.get("msgstr", "")
    entries.pop("", None)
    return entries


def update():
    found = extract()
    for po in glob.glob(os.path.join(ROOT, "po", "*.po")):
        old = parse_po(po)
        header = open(po, encoding="utf-8").read().split("\n\n", 1)[0]
        with open(po, "w", encoding="utf-8") as f:
            f.write(header + "\n\n")
            for msgid, locs in found.items():
                f.write(f"#: {' '.join(locs)}\nmsgid \"{esc(msgid)}\"\nmsgstr \"{esc(old.get(msgid, ''))}\"\n\n")
        missing = sum(1 for m in found if not old.get(m))
        print(f"{os.path.basename(po)}: {missing} untranslated")


def write_mo(entries, path):
    """GNU .mo format: header, two offset tables, then the strings."""
    entries = {"": "Content-Type: text/plain; charset=UTF-8\n", **{k: v for k, v in entries.items() if v}}
    keys = sorted(entries)
    ids = b"".join(k.encode() + b"\0" for k in keys)
    strs = b"".join(entries[k].encode() + b"\0" for k in keys)
    n = len(keys)
    ids_start = 7 * 4 + 16 * n
    strs_start = ids_start + len(ids)
    koffs, voffs, o, p = [], [], 0, 0
    for k in keys:
        kb, vb = k.encode(), entries[k].encode()
        koffs += [len(kb), ids_start + o]
        voffs += [len(vb), strs_start + p]
        o += len(kb) + 1
        p += len(vb) + 1
    data = struct.pack("Iiiiiii", 0x950412de, 0, n, 7 * 4, 7 * 4 + 8 * n, 0, 0)
    data += struct.pack(f"{2 * n}i", *koffs) + struct.pack(f"{2 * n}i", *voffs) + ids + strs
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def compile_all(out):
    for po in glob.glob(os.path.join(ROOT, "po", "*.po")):
        lang = os.path.splitext(os.path.basename(po))[0]
        write_mo(parse_po(po), os.path.join(out, lang, "LC_MESSAGES", "kokpit.mo"))
        print(f"{lang} → {out}")


def check():
    found = extract()
    bad = 0
    for po in glob.glob(os.path.join(ROOT, "po", "*.po")):
        tr = parse_po(po)
        for m in found:
            if not tr.get(m):
                print(f"{os.path.basename(po)}: missing: {m!r}")
                bad += 1
    return bad


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "extract":
        extract()
    elif cmd == "update":
        update()
    elif cmd == "compile":
        compile_all(sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "locale"))
    elif cmd == "check":
        sys.exit(1 if check() else 0)
    else:
        print(__doc__)

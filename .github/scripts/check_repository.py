"""Validate the Git index, including files outside the backend Docker mount."""

import codecs
import io
import subprocess
import sys
import unicodedata
from pathlib import Path

# Keep the exceptions exact so new text files cannot evade validation via a NUL.
BINARY_PATHS = {
    "screenshot.png",
    "refill.toolforge.org/src/fonts/MaterialIcons-Regular.eot",
    "refill.toolforge.org/src/fonts/MaterialIcons-Regular.ttf",
    "refill.toolforge.org/src/fonts/MaterialIcons-Regular.woff",
    "refill.toolforge.org/src/fonts/MaterialIcons-Regular.woff2",
}


def path_errors(paths):
    seen = {}
    for path in paths:
        if any(c.isspace() for c in path):
            yield f"{ascii(path)}: whitespace in file or directory name"
        elif not path.isascii() or not path.isprintable():
            yield f"{ascii(path)}: names must use printable ASCII"
        # Check directory spellings even if the leaf filenames differ.
        parts = path.split("/")
        for depth in range(1, len(parts) + 1):
            prefix = "/".join(parts[:depth])
            kind = "file" if depth == len(parts) else "directory"
            previous = seen.setdefault(prefix.casefold(), (prefix, kind))
            if previous != (prefix, kind):
                name, other_kind = previous
                yield (
                    f"Case-insensitive collision between {other_kind} {ascii(name)} "
                    f"and {kind} {ascii(prefix)}"
                )
                break


def text_errors(path, data):
    label = path if path.isascii() and path.isprintable() else ascii(path)
    if data.startswith(codecs.BOM_UTF8):
        yield f"{label}:1: unexpected UTF-8 BOM (U+FEFF)"
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        number = data.count(b"\n", 0, exc.start) + 1
        yield f"{label}:{number}: invalid UTF-8 at byte {exc.start} (0x{data[exc.start]:02X})"
        return

    workflow = path.startswith(".github/workflows/") and path.endswith(
        (".yml", ".yaml")
    )
    for number, line in enumerate(text.split("\n"), 1):
        nul = line.find("\0")
        if nul >= 0:
            yield f"{label}:{number}:{nul + 1}: unexpected NUL (U+0000)"
        normalized = unicodedata.normalize("NFC", line)
        if line != normalized:
            for col, char in enumerate(line):
                if char != normalized[col : col + 1]:
                    codes = " ".join(f"U+{ord(c):04X}" for c in line[col : col + 3])
                    yield f"{label}:{number}:{col + 1}: non-NFC text starting at {codes}"
                    break
        if workflow:
            for col, char in enumerate(line, 1):
                if unicodedata.category(char) == "Cf":
                    yield (
                        f"{label}:{number}:{col}: workflow contains "
                        f"U+{ord(char):04X} {unicodedata.name(char, '')}"
                    )


def check_repository(root):
    index = subprocess.check_output(["git", "ls-files", "-z", "--stage"], cwd=root)
    paths = []
    blobs = {}
    for record in index.split(b"\0"):
        if not record:
            continue
        header, raw_path = record.split(b"\t", 1)
        mode, oid, stage = header.split()
        path = raw_path.decode("utf-8", "surrogateescape")
        if stage != b"0":
            raise ValueError(f"Unmerged index entry {ascii(path)}")
        paths.append(path)
        if mode != b"160000" and not (mode.startswith(b"100") and path in BINARY_PATHS):
            blobs[path] = oid

    yield from path_errors(paths)
    # Batch by object ID instead of opening worktree paths or following symlinks.
    output = subprocess.check_output(
        ["git", "cat-file", "--batch"],
        cwd=root,
        input=b"".join(oid + b"\n" for oid in blobs.values()),
    )
    stream = io.BytesIO(output)
    for path, oid in blobs.items():
        actual, kind, size = stream.readline().split()
        data = stream.read(int(size))
        if actual != oid or kind != b"blob" or stream.read(1) != b"\n":
            raise ValueError(f"Invalid Git blob for {ascii(path)}")
        yield from text_errors(path, data)


if __name__ == "__main__":
    errors = list(check_repository(Path(__file__).resolve().parents[2]))
    for error in errors:
        print(f"Repository check: {error}", file=sys.stderr)
    sys.exit(1 if errors else 0)

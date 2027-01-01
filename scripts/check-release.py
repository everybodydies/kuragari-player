#!/usr/bin/env python3
"""Looks for keys and private data in the files of a release, before they are uploaded.

    scripts/check-release.py Libmpv.xcframework.zip Libmpv-sources.tar

It opens archives, also the ones inside them, and AppImages. It works for other
projects too. It needs gitleaks, and unsquashfs (squashfs-tools, on a Mac "squashfs")
for an AppImage.

It looks for
- the names of whoever runs it and of their computer, and their home folder. The user
  name alone isn't looked for in the source code of other projects (see below).
- everything in ~/.config/kuragari/private-words.txt, one a line, such as a real name
  or an email address. That file stays on the computer.
- links to Claude chats
- other people's home folders, keys, files such as .DS_Store and the owners that archives
  note. Not in archives in a "bundled-sources" folder, unless they are named "kuragari…":
  that is the source code of other projects, full of test keys.

It says so when it can't open an archive. It can't see what is drawn in a picture.

Upload only if it ends with "Nothing found".
"""

import bz2
import getpass
import gzip
import io
import json
import lzma
import re
import runpy
import shutil
import socket
import struct
import subprocess
import sys
import tarfile
import tempfile
import unicodedata
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORDS = Path.home() / ".config/kuragari/private-words.txt"
LINK = runpy.run_path(str(HERE / "private-links.py"))["LINK"]
CHAT = re.compile(LINK.pattern.encode(), re.IGNORECASE | re.MULTILINE)
# Not Jellyfin's addresses, such as /Users/Me, which can run into the next text.
HOME = re.compile(rb"/(?:Users|home)/(?![Mm]e(?![a-z])|AuthenticateBy|AuthenticateWith)([A-Za-z0-9][\w.-]*)")
# Homes of build servers and examples.
NOBODY = {b"runner", b"Shared", b"user", b"username", b"builder"}
READABLE = re.compile(rb"[\t\x20-\x7e]{8,}")
# The same as UTF-16, which some of Apple's files are in.
WIDE = re.compile(rb"(?:[\t\x20-\x7e]\0){8,}|(?:\0[\t\x20-\x7e]){8,}")
STRAY = re.compile(
    r"(^|/)(\.DS_Store|\._[^/]*|__MACOSX|xcuserdata|\.git|\.env|\.netrc|id_(rsa|ed25519)|embedded\.mobileprovision"
    r"|[^/]*\.(p12|p8|pfx|keystore|jks|mobileprovision))(/|$)"
)
# Too common to look for alone. Their home folders are still found.
COMMON = {"root", "user", "admin", "runner", "ubuntu", "claude", "localhost", "macbook"}
STREAMS = {b"\x1f\x8b": gzip, b"BZh": bz2, b"\xfd7zXZ\0": lzma}
# Archives that it knows but can't open.
CLOSED = {
    b"\x28\xb5\x2f\xfd": "zstd",
    b"\x04\x22\x4d\x18": "lz4",
    b"\x5d\0\0": "lzma",
    b"\x1f\x9d": "compress",
    b"LZIP": "lzip",
    b"7z\xbc\xaf": "7z",
    b"Rar!": "rar",
    b"MSCF": "cab",
    b"xar!": "pkg",
    b"\xed\xab\xee\xdb": "rpm",
    b"!<arch>\ndebian-binary": "deb",
}
DEEPEST = 8
USER, COMPUTER = "your user name", "the computer's name"


def output(*command):
    try:
        return subprocess.run(command, capture_output=True, text=True).stdout.strip()
    except FileNotFoundError:
        return ""


def private_words():
    """What to look for, with a name for it that gives nothing away."""
    if not WORDS.exists():
        sys.exit(f"Write your real name and email addresses into {WORDS}, one a line, or leave it empty.")
    # Of two that are the same the first one counts, and USER isn't looked for everywhere.
    words = []
    for number, line in enumerate(WORDS.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip() and not line.startswith("#"):
            words.append((f"line {number} of {WORDS.name}", line.strip()))
    for email in output("git", "config", "--global", "--get-all", "user.email").splitlines():
        if not email.endswith("@users.noreply.github.com"):
            words.append(("the email address in your git settings", email))
    words += [(USER, getpass.getuser()), (COMPUTER, socket.gethostname().split(".")[0])]
    if sys.platform == "darwin":
        words += [
            ("your full name", output("id", "-F")),
            (COMPUTER, output("scutil", "--get", "ComputerName")),
            (COMPUTER, output("scutil", "--get", "LocalHostName")),
        ]
    found, left_out = {}, []
    for name, word in words:
        if len(word) < 4 or word.lower() in COMMON:
            if word:
                left_out.append(name)
        else:
            for spelling in spellings(word):
                found.setdefault(spelling, name)
    if str(Path.home()) != "/root":
        for spelling in spellings(str(Path.home())):
            found[spelling] = "your home folder"
    return found, left_out


def archive_kind(data):
    for kinds in (STREAMS, CLOSED):
        for magic, kind in kinds.items():
            if data.startswith(magic):
                return kind
    if data[-512:-508] == b"koly":
        return "dmg"
    if data.startswith(b"\x7fELF") and data[8:11] == b"AI\x02":
        return "AppImage"
    if data.startswith((b"PK\x03\x04", b"PK\x05\x06")):
        return "zip"
    return "tar" if data[257:262] == b"ustar" else None


def unwide(data):
    return b"\n".join(text.replace(b"\0", b"") for text in WIDE.findall(data)) if b"\0" in data else b""


def spellings(word):
    """The word as it can be in a file, for a search in text whose ASCII letters are
    made small, which is all that bytes can do."""
    for form in ("NFC", "NFD"):
        for same in (word, word.lower(), word.upper(), word.title()):
            for encoding in ("utf-8", "utf-16-le", "utf-16-be"):
                yield unicodedata.normalize(form, same).encode(encoding).lower()


class Check:
    def __init__(self, words, folder):
        self.words = words
        self.folder = folder
        self.found = {}
        self.closed = 0
        self.files = 0
        self.names = {}

    def add(self, what, where):
        self.found.setdefault(what, []).append(where)

    def text(self, data, where, others=False):
        """Everything that is private, whoever wrote the file. Only the name of the user is
        left out in other projects: it is often a first name, which their lists of authors
        have too."""
        lower = data.lower()
        for word, name in self.words.items():
            if word in lower and not (others and name == USER):
                self.add(name, where)
        # The first ones are only there because they are much faster.
        wide = b"c\0l\0a\0u\0d\0e" in lower and CHAT.search(unwide(data))
        if wide or ((b"claude" in lower or b"_0" in lower) and CHAT.search(data)):
            self.add("a link to a Claude chat", where)

    def name(self, name, where, others):
        self.text(name.encode(errors="replace"), where, others)
        if not others and STRAY.search(name):
            self.add("a file that doesn't belong in a release", where)

    def file(self, data, where, others, depth=0):
        self.files += 1
        self.text(data, where, others)
        if not others:
            wide = unwide(data)
            for home in {h for h in HOME.findall(data) + HOME.findall(wide) if h.rstrip(b".") not in NOBODY}:
                self.add(f"a home folder, {home.decode()}", where)
        opened = self.open(data, where, others, depth + 1)
        if not others and not opened:
            # gitleaks leaves out programs, and files by their ending and their first
            # bytes, so it gets the text inside them, and after an empty line.
            path = self.folder / f"{len(self.names)}.txt"
            if b"\0" in data:
                data = b"\n".join([*READABLE.findall(data), wide])
                where += " (text inside)"
            path.write_bytes(b"\n" + data)
            self.names[path.name] = where

    def open(self, data, where, others, depth):
        """Looks into an archive. False if it isn't one."""
        kind = archive_kind(data)
        if not kind:
            return False
        if kind in (*CLOSED.values(), "dmg") or depth > DEEPEST:
            return self.shut(where, others, kind if depth <= DEEPEST else "too deep inside others")
        try:
            self.unpack(kind, data, where, others, depth)
        except Exception as error:  # a damaged archive can raise nearly anything
            return self.shut(where, others, error)
        return True

    def shut(self, where, others, why):
        if others:
            self.closed += 1
        else:
            self.add(f"an archive that it can't open ({why})", where)
        return False

    def unpack(self, kind, data, where, others, depth):
        if kind == "AppImage":
            self.appimage(data, where, others, depth)
        elif kind == "zip":
            self.zip(data, where, others, depth)
        elif kind == "tar":
            self.tar(data, where, others, depth)
        else:
            inside = kind.decompress(data)
            if archive_kind(inside) == "tar":
                self.tar(inside, where, others, depth)
            else:
                self.file(inside, f"{where} > unpacked", others, depth)

    def inside(self, where, name, others):
        """Where a file is, and if it is from another project."""
        folder, _, file = name.rpartition("/")
        bundled = re.search(r"bundled-sources(/|$)", folder) and not file.startswith("kuragari")
        archive = re.search(r"\.(tar|tgz|zip|gz|bz2|xz)\b", file)
        return f"{where} > {name}", others or bool(bundled and archive)

    def zip(self, data, where, others, depth):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            self.text(archive.comment, where)
            for member in archive.infolist():
                path, theirs = self.inside(where, member.filename, others)
                self.name(member.filename, path, theirs)
                self.text(member.comment, path)
                if not member.is_dir():
                    self.file(archive.read(member), path, theirs, depth)

    def tar(self, data, where, others, depth):
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
            for member in archive:
                path, theirs = self.inside(where, member.name, others)
                self.name(member.name, path, theirs)
                notes = [member.linkname, member.uname, member.gname, *member.pax_headers, *member.pax_headers.values()]
                # With these names, as an owner can only be whoever packed it.
                self.text("\n".join(notes).encode(errors="replace"), path)
                if not others and {member.uname, member.gname} - {"", "root", "wheel"}:
                    self.add("the owner of a file in an archive", path)
                if member.isfile():
                    self.file(archive.extractfile(member).read(), path, theirs, depth)

    def appimage(self, data, where, others, depth):
        # The files come after the program that opens them.
        (start,) = struct.unpack_from("<Q", data, 40)
        size, count = struct.unpack_from("<HH", data, 58)
        with tempfile.TemporaryDirectory() as folder:
            image, files = Path(folder, "image"), Path(folder, "files")
            image.write_bytes(data)
            offset = str(start + size * count)
            if not shutil.which("unsquashfs"):
                sys.exit("An AppImage needs unsquashfs: brew install squashfs, or squashfs-tools on Linux")
            subprocess.run(["unsquashfs", "-q", "-n", "-o", offset, "-d", files, image], check=True, capture_output=True)
            for file in sorted(files.rglob("*")):
                name = str(file.relative_to(files))
                path, theirs = self.inside(where, name, others)
                self.name(name, path, theirs)
                if file.is_symlink():
                    self.text(str(file.readlink()).encode(), path)
                elif file.is_file():
                    self.file(file.read_bytes(), path, theirs, depth)

    def keys(self):
        report = self.folder / "report.json"
        command = ["gitleaks", "dir", self.folder, "--config", HERE.parent / ".gitleaks.toml", "--no-banner"]
        command += ["--redact", "--log-level", "error", "--exit-code", "0", "--report-path", report]
        subprocess.run(command, check=True)
        for leak in json.loads(report.read_text(encoding="utf-8")):
            where = self.names[Path(leak["File"]).name]
            self.add(f"something like a key ({leak['RuleID']})", f"{where}, line {leak['StartLine'] - 1}")


def main():
    files = [Path(file) for file in sys.argv[1:]]
    if not files or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    if not shutil.which("gitleaks"):
        sys.exit("This needs gitleaks: brew install gitleaks")
    words, left_out = private_words()
    with tempfile.TemporaryDirectory() as folder:
        check = Check(words, Path(folder))
        for file in files:
            check.name(file.name, file.name, False)
            check.file(file.read_bytes(), file.name, False)
        check.keys()
    print(f"Looked through {check.files} files.")
    if left_out:
        print(f"Too short or common to look for: {', '.join(dict.fromkeys(left_out))}.")
    if check.closed:
        print(f"Couldn't open {check.closed} archives in the source code of other projects, so only looked at them from outside.")
    for what, places in check.found.items():
        print(f"\nFound {what}:")
        for place in places[:10]:
            print(f"  {place}")
        if len(places) > 10:
            print(f"  and {len(places) - 10} more")
    if check.found:
        sys.exit("\nDon't upload this yet.")
    print("Nothing found.")


if __name__ == "__main__":
    main()

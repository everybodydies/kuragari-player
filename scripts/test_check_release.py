"""python3 -m unittest scripts/test_check_release.py (needs gitleaks)"""

import gzip
import io
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPT = Path(__file__).with_name("check-release.py")
# In parts, so that this file passes the checks itself.
KEY = "ghp" + "_" + "x7Kq2mVb9TzR4wLc8NfY1hGd6JsP3aQe5UiM"
HOME = b"/Us" + b"ers/somebody"
CHAT = "https://claude" + ".ai/code/session" + "_0123456789abcdefghij"


def tar(files, owner="", mode="w:gz"):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode=mode) as archive:
        for name, content in files.items():
            member = tarfile.TarInfo(name)
            member.size, member.uname = len(content), owner
            archive.addfile(member, io.BytesIO(content))
    return data.getvalue()


class CheckRelease(unittest.TestCase):
    def check(self, files, words="Jane Example\n"):
        with tempfile.TemporaryDirectory() as home:
            if words is not None:
                private = Path(home, ".config/kuragari/private-words.txt")
                private.parent.mkdir(parents=True)
                private.write_text(words)
            file = Path(home, "release.zip")
            with zipfile.ZipFile(file, "w") as archive:
                for name, content in files.items():
                    archive.writestr(name, content)
            answer = subprocess.run([sys.executable, SCRIPT, file], env={**os.environ, "HOME": home}, capture_output=True, text=True)
            return answer.returncode, answer.stdout + answer.stderr

    def assert_finds(self, what, files):
        code, text = self.check(files)
        self.assertEqual(code, 1, text)
        self.assertIn(f"Found {what}", text)
        self.assertNotIn("Nothing found", text)
        return text

    def test_nothing_to_find(self):
        code, text = self.check({"a.txt": b"/Users/runner/x /Users/Me. /Users/MeKeep", "b.tar.gz": tar({"c": b"hello"}, "root")})
        self.assertEqual(code, 0, text)
        self.assertIn("Nothing found.", text)

    def test_private_words_are_found_but_not_shown(self):
        text = self.assert_finds("line 1 of private-words.txt", {"a.bin": b"\0\xffJANE example\0"})
        self.assertNotIn("jane", text.lower())

    def test_other_projects_are_searched_for_private_words_and_chats_only(self):
        inner = {"lib/.DS_Store": b"", "lib/key": KEY.encode(), "lib/a.c": HOME}
        name = "bundled-sources/lib.tar.gz"
        code, text = self.check({name: tar(inner, "somebody")})
        self.assertEqual(code, 0, text)
        self.assert_finds("line 1", {name: tar({**inner, "b": gzip.compress(b"Jane Example")})})
        self.assert_finds("a link to a Claude chat", {name: tar({"b": CHAT.encode()})})

    def test_own_source_code_among_others_is_searched_for_everything(self):
        text = self.assert_finds("something like a key", {"bundled-sources/kuragari-1.tar.gz": tar({"k.txt": KEY.encode()})})
        self.assertIn("k.txt, line 1", text)
        self.assertNotIn(KEY, text)

    def test_the_rest(self):
        self.assert_finds("something like a key", {"a.txt": f"token = '{KEY}'".encode()})
        self.assert_finds("something like a key", {"tool": b"\x7fELF\0\xff" + KEY.encode() + b"\0" * 9})
        self.assert_finds("a home folder, somebody", {"a.bin": b"\0" + HOME + b"\0"})
        self.assert_finds("a home folder, meyer", {"a": HOME.replace(b"somebody", b"meyer=x")})
        self.assert_finds("a file that doesn't belong", {"a/.DS_Store": b""})
        self.assert_finds("the owner of a file", {"a.tar": tar({"b": b""}, "somebody", "w")})
        self.assert_finds("line 1", {"a.tar": tar({"jane example.txt": b""}, mode="w")})

    def test_names_in_other_spellings(self):
        for text in ("JANE EXAMPLE", "Élodie", "élodie", "ÉLODIE", "E\u0301lodie"):
            for encoding in ("utf-8", "utf-16"):
                code, answer = self.check({"a": text.encode(encoding)}, "Jane Example\nÉlodie\n")
                self.assertIn("of private-words.txt", answer, (text, encoding))
                self.assertEqual(code, 1)

    def test_keys_whatever_the_file_is_called(self):
        for name in ("a.svg", "a.pdf", "a.bin", "a.png", "package-lock.json"):
            self.assert_finds("something like a key", {name: KEY.encode()})
        self.assert_finds("something like a key", {"a.pdf": b"%PDF-1.4\n" + KEY.encode()})
        self.assert_finds("something like a key", {"a.strings": KEY.encode("utf-16")})

    def test_archives_that_cannot_be_opened_are_not_passed(self):
        self.assert_finds("an archive that it can't open", {"a.zst": b"\x28\xb5\x2f\xfdxxxx"})
        self.assert_finds("an archive that it can't open", {"a.gz": gzip.compress(b"x" * 99)[:-9]})
        self.assert_finds("an archive that it can't open", {"a.gz": gzip.compress(b"")[:10] + b"\xff" * 20})
        deep = b"Jane Example"
        for _ in range(12):
            deep = gzip.compress(deep)
        self.assert_finds("an archive that it can't open", {"a.gz": deep})
        # Other projects have damaged ones for their tests.
        code, text = self.check({"bundled-sources/a.gz": gzip.compress(b"")[:10] + b"\xff" * 20})
        self.assertEqual(code, 0, text)
        self.assertIn("Couldn't open 1 archives", text)

    def test_without_private_words_it_looks_for_the_rest(self):
        for words in (None, "", "# nothing\n"):
            code, text = self.check({"a": b"Jane Example"}, words)
            self.assertEqual(code, 0, text)
            self.assertIn("Didn't look for a real name", text)
            code, text = self.check({"a": KEY.encode() + b" " + HOME + b" " + CHAT.encode(), ".DS_Store": b""}, words)
            self.assertEqual(code, 1)
            for what in ("something like a key", "a home folder", "a link to a Claude chat", "a file that doesn't belong"):
                self.assertIn(f"Found {what}", text)


if __name__ == "__main__":
    unittest.main()

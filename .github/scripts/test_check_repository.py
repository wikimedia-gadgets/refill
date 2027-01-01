"""Offline regression tests for portable Git paths and UTF-8 source files."""

import codecs
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from check_repository import check_repository, path_errors, text_errors


class RepositoryTests(unittest.TestCase):
    def test_printable_ascii_only_in_files_and_directories(self):
        for path in ("café.txt", "日本/a.py", "a\x1fb", "dir/\x7f", "dir/\udcff"):
            with self.subTest(path=path):
                self.assertTrue(list(path_errors([path])))
        self.assertEqual(
            list(path_errors(["src/A-1.py", "docs/a-1.py", ".github/ci.yml"])), []
        )

    def test_no_whitespace_anywhere_in_path(self):
        for space in (" ", "\t", "\r", "\n", "\u00a0", "\u202f"):
            for name in (space + "a", "a" + space, "a" + space + "b"):
                for path in (name, name + "/b", "dir/" + name):
                    with self.subTest(path=path):
                        self.assertIn("whitespace", next(path_errors([path])))

    def test_case_collisions_in_both_orders(self):
        for a, b in [
            ("a/B.py", "a/b.py"),
            ("a/API/b.py", "a/api/c.py"),
            ("a/File", "a/file/sub/path"),
            ("a/path", "a/path/file"),
        ]:
            for pair in ((a, b), (b, a)):
                with self.subTest(pair=pair):
                    self.assertIn("collision", next(path_errors(pair)))

    def test_nfc_text_and_escaped_fixtures_are_allowed(self):
        text = 'École 東京 कि Q\u0307 "e\\u0301"'
        self.assertEqual(list(text_errors("messages/en.json", text.encode())), [])

    def test_encoding_errors(self):
        for data, reason in [
            (codecs.BOM_UTF8 + b"text", "1: unexpected UTF-8 BOM"),
            (b"first\n\xff", "2: invalid UTF-8"),
            (b"first\n\x00", "2:1: unexpected NUL"),
            ("first\nxe\u0301".encode(), "2:2: non-NFC text starting at U+0065 U+0301"),
        ]:
            with self.subTest(data=data):
                self.assertIn("file:" + reason, next(text_errors("file", data)))

    def test_workflow_controls_do_not_ban_language_marks_in_translations(self):
        for suffix in ("yaml", "yml"):
            for mark in ("\u200e", "\u200b", "\u202e", "\u200d"):
                data = ("name: CI\n#" + mark).encode()
                path = ".github/workflows/test." + suffix
                self.assertIn(
                    f":2:2: workflow contains U+{ord(mark):04X}",
                    next(text_errors(path, data)),
                )
                self.assertEqual(list(text_errors("messages/ar.json", data)), [])

    @patch("check_repository.subprocess.check_output")
    def test_unmerged_index_entry_fails(self, git):
        git.return_value = b"100644 abc 2\tconflict.txt\0"
        with self.assertRaisesRegex(ValueError, "Unmerged index entry"):
            list(check_repository("."))

    @patch("check_repository.subprocess.check_output")
    def test_submodule_name_is_checked_without_opening_the_commit(self, git):
        git.side_effect = [b"160000 abc 0\tvendor/bad name\0", b""]
        errors = list(check_repository("."))
        self.assertEqual(len(errors), 1)
        self.assertIn("whitespace", errors[0])
        self.assertEqual(git.call_args.kwargs["input"], b"")

    def test_case_collision_reports_both_nested_directory_spellings(self):
        paths = ["src/a/B/c/d.py", "src/a/b/e/f.py"]
        self.assertEqual(
            list(path_errors(paths)),
            [
                "Case-insensitive collision between directory 'src/a/B' and directory 'src/a/b'"
            ],
        )

    def test_shared_prefixes_and_distinct_parent_directories_are_allowed(self):
        paths = ["src/a", "src/abc/file", "src/abc/FILE.txt", "docs/ABC/file.txt"]
        self.assertEqual(list(path_errors(paths)), [])

    def test_invisible_and_lookalike_filename_characters(self):
        for mark in ("\u200b", "\ufeff", "\u202e", "\uff0f", "\u2215", "\u0301"):
            with self.subTest(mark=mark):
                self.assertIn(
                    "printable ASCII", next(path_errors([f"src/a{mark}b.py"]))
                )

    def test_malformed_utf8_sequences_after_multibyte_text(self):
        prefix = "é\r\n東京 ".encode()
        for sequence in (
            b"\x80",
            b"\xc0\xaf",
            b"\xe2\x82",
            b"\xed\xa0\x80",
            b"\xf4\x90\x80\x80",
        ):
            with self.subTest(sequence=sequence):
                self.assertIn(
                    f"file:2: invalid UTF-8 at byte {len(prefix)} ",
                    next(text_errors("file", prefix + sequence)),
                )

    def test_utf16_and_utf32_are_rejected_even_with_a_bom(self):
        for bom in (
            codecs.BOM_UTF16_LE,
            codecs.BOM_UTF16_BE,
            codecs.BOM_UTF32_LE,
            codecs.BOM_UTF32_BE,
        ):
            with self.subTest(bom=bom):
                self.assertIn("invalid UTF-8", next(text_errors("file", bom + b"A\0")))

    def test_bom_does_not_hide_later_content_errors(self):
        errors = list(
            text_errors("file", codecs.BOM_UTF8 + "A\r\n東京\0\ne\u0301".encode())
        )
        self.assertEqual(len(errors), 3)
        self.assertIn("unexpected UTF-8 BOM", errors[0])
        self.assertIn("file:2:3: unexpected NUL", errors[1])
        self.assertIn("file:3:1: non-NFC", errors[2])

    def test_nfc_covers_hangul_and_combining_mark_order(self):
        for text in ("\u1100\u1161", "Q\u0301\u0323"):
            with self.subTest(text=text):
                self.assertIn("non-NFC", next(text_errors("file", text.encode())))
        # Compatibility ligatures are valid NFC, even though NFKC changes them.
        self.assertEqual(list(text_errors("file", "가 Q\u0323\u0301 ﬁ".encode())), [])

    def test_empty_text_crlf_and_escaped_controls_are_valid(self):
        for data in (b"", b"\r\n", b"first\r\nsecond", rb"\ufeff \u0000 \u200e"):
            with self.subTest(data=data):
                self.assertEqual(
                    list(text_errors(".github/workflows/ci.yml", data)), []
                )

    def test_workflow_marks_are_reported_individually_in_globs(self):
        path = ".github/workflows/ci.yml"
        text = "paths-ignore:\n  - 'src/\u200e**\u2066'"
        errors = list(text_errors(path, text.encode()))
        self.assertEqual(len(errors), 2)
        self.assertIn(":2:10: workflow contains U+200E", errors[0])
        self.assertIn(":2:13: workflow contains U+2066", errors[1])

    @patch("check_repository.subprocess.check_output")
    def test_malformed_path_bytes_are_escaped_in_diagnostics(self, git):
        git.side_effect = [b"100644 abc 0\tsrc/\xff.py\0", b"abc blob 1\nx\n"]
        errors = list(check_repository("."))
        self.assertEqual(len(errors), 1)
        self.assertIn(r"src/\udcff.py", errors[0])
        self.assertIn("printable ASCII", errors[0])

    @patch("check_repository.subprocess.check_output")
    def test_symlinks_cannot_inherit_binary_exceptions(self, git):
        git.side_effect = [b"120000 abc 0\tscreenshot.png\0", b"abc blob 1\n\xff\n"]
        self.assertIn("screenshot.png:1: invalid UTF-8", next(check_repository(".")))

    @patch("check_repository.subprocess.check_output")
    def test_corrupt_batch_output_fails_closed(self, git):
        for record in (
            b"xyz blob 1\nx\n",
            b"abc tree 1\nx\n",
            b"abc blob 2\nx\n",
            b"abc blob 1\nx!",
        ):
            with self.subTest(record=record):
                git.side_effect = [b"100644 abc 0\tx\0", record]
                with self.assertRaisesRegex(ValueError, "Invalid Git blob"):
                    list(check_repository("."))

    def test_cli_tracks_the_index_and_returns_a_failure_status(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            script = root / ".github/scripts/check_repository.py"
            script.parent.mkdir(parents=True)
            script.write_bytes(Path(__file__).with_name(script.name).read_bytes())
            subprocess.run(["git", "init", "-q"], cwd=root, env=env, check=True)
            source = root / "example.txt"
            for data, expected_status in [
                (b"valid\n", 0),
                (b"\0", 1),
                (b"repaired\n", 0),
            ]:
                source.write_bytes(data)
                subprocess.run(
                    ["git", "add", "example.txt"], cwd=root, env=env, check=True
                )
                source.write_bytes(b"clean" if expected_status else b"\xff")
                result = subprocess.run(
                    [sys.executable, str(script)],
                    cwd=root,
                    env=env,
                    capture_output=True,
                )
                self.assertEqual(result.returncode, expected_status, result.stderr)
                if expected_status:
                    self.assertIn(b"example.txt:1:1: unexpected NUL", result.stderr)

    def test_staged_blobs_without_a_checkout(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

            def git(*args, data=b""):
                return subprocess.check_output(
                    ["git", *args], cwd=root, input=data, env=env
                )

            git("init", "-q")
            git("config", "core.ignorecase", "false")
            for mode, name, data in [
                ("100644", "src/API.py", b"pass"),
                ("100644", "src/api.py", b"pass"),
                ("100644", "bad\nname", b"text"),
                ("100644", "screenshot.png", b"\xff\0"),
                ("100644", "other.png", b"\xff"),
                ("120000", "link", b"other.png"),
            ]:
                oid = git("hash-object", "-w", "--stdin", data=data).strip().decode()
                git("update-index", "--add", "--cacheinfo", f"{mode},{oid},{name}")
            (root / "other.png").write_text("unstaged replacement", encoding="utf-8")

            with patch.dict(os.environ, env, clear=True):
                errors = list(check_repository(root))
            self.assertEqual(len(errors), 3, errors)
            self.assertTrue(any("API.py" in e and "api.py" in e for e in errors))
            self.assertTrue(any("whitespace" in e for e in errors))
            self.assertTrue(any("other.png:1: invalid UTF-8" in e for e in errors))

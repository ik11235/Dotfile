#!/usr/bin/env python3
"""save_conversation.py の保存処理のテスト（保存先の内容を失わないこと、大きすぎる jsonl の gzip 保存）。

実行: python3 -m unittest test_save_conversation（このディレクトリで）
"""

from __future__ import annotations

import contextlib
import gzip
import io
import json
import os
import tempfile
import unittest
from unittest import mock

import save_conversation as sc

SESSION = "00000000-0000-4000-8000-000000000001"


def turn(role: str, text: str) -> bytes:
    return (json.dumps({"type": role, "message": {"role": role, "content": text}}) + "\n").encode()


class SaveTests(unittest.TestCase):
    def setUp(self) -> None:
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.project = os.path.join(root.name, "project")
        self.vault = os.path.join(root.name, "vault")
        os.makedirs(self.project)
        self.src = os.path.join(self.project, f"{SESSION}.jsonl")
        self.summary = os.path.join(root.name, "summary.md")
        with open(self.summary, "w", encoding="utf-8") as f:
            f.write("要約")
        patcher = mock.patch.object(sc, "MAX_LINKED_JSONL", 1000)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_log(self, data: bytes) -> None:
        with open(self.src, "wb") as f:
            f.write(data)

    def save(self) -> str:
        argv = ["save_conversation.py", "--source", "claude", "--title", "t", "--summary-file", self.summary,
                "--session", SESSION, "--project-dir", self.project, "--dest", self.vault]
        out = io.StringIO()
        with mock.patch("sys.argv", argv), contextlib.redirect_stdout(out):
            sc.main()
        return out.getvalue()

    def saved(self) -> dict[str, bytes]:
        """保存先の jsonl 系ファイルを {名前: 展開後の中身} で返す。"""
        result = {}
        for dirpath, _, names in os.walk(self.vault):
            for name in names:
                if name.endswith(".md"):
                    continue
                opener = gzip.open if name.endswith(".gz") else open
                with opener(os.path.join(dirpath, name), "rb") as f:
                    result[name] = f.read()
        return result

    def path(self, name: str) -> str:
        for dirpath, _, names in os.walk(self.vault):
            if name in names:
                return os.path.join(dirpath, name)
        raise AssertionError(f"{name} not found")

    def test_small_log_is_hard_linked(self) -> None:
        self.write_log(turn("user", "a"))
        self.save()
        self.assertTrue(os.path.samefile(self.src, self.path(f"{SESSION}.jsonl")))
        self.assertEqual(list(self.saved()), [f"{SESSION}.jsonl"])

    def test_stale_link_of_the_same_log_is_relinked(self) -> None:
        self.write_log(turn("user", "a"))
        self.save()
        os.remove(self.src)
        data = turn("user", "a") + turn("assistant", "b")
        self.write_log(data)
        self.assertIn("relinked", self.save())
        self.assertTrue(os.path.samefile(self.src, self.path(f"{SESSION}.jsonl")))
        self.assertEqual(self.saved(), {f"{SESSION}.jsonl": data})

    def test_small_saved_log_that_differs_from_source_is_kept(self) -> None:
        current = turn("user", "a")
        # 別の内容と、元ログより先まで続いている内容
        for old in (turn("user", "保存先にしか無いログ"), current + turn("assistant", "保存先にしか無い続き")):
            with self.subTest(old):
                self.write_log(current)
                self.save()
                dst = self.path(f"{SESSION}.jsonl")
                os.remove(dst)
                with open(dst, "wb") as f:
                    f.write(old)
                self.assertIn("kept:", self.save())
                self.assertTrue(os.path.samefile(self.src, dst))
                self.assertIn(old, self.saved().values())
                count = len(self.saved())
                self.save()
                self.assertEqual(len(self.saved()), count)

    def test_failure_to_keep_a_differing_log_leaves_it_in_place(self) -> None:
        self.write_log(turn("user", "a"))
        self.save()
        dst = self.path(f"{SESSION}.jsonl")
        os.remove(dst)
        with open(dst, "wb") as f:
            f.write(turn("user", "保存先にしか無いログ"))
        before = self.saved()
        with mock.patch.object(sc.shutil, "copyfileobj"), self.assertRaises(SystemExit):
            self.save()
        self.assertEqual(self.saved(), before)

    def test_failed_relink_leaves_the_saved_log(self) -> None:
        self.write_log(turn("user", "a"))
        self.save()
        before = self.saved()
        os.remove(self.src)
        self.write_log(turn("user", "a") + turn("assistant", "b"))
        with mock.patch.object(sc.os, "link", side_effect=OSError("cross-device")), self.assertRaises(OSError):
            self.save()
        self.assertEqual(self.saved(), before)

    def test_broken_characters_do_not_stop_the_save(self) -> None:
        # json.dumps は対になっていないサロゲートを \ud83d として書くので、ログ自体は正しい JSON になる
        self.write_log(turn("user", "前\ud83d後"))
        self.save()
        with open(self.path("t.md"), encoding="utf-8") as f:
            self.assertIn("前?後", f.read())

    def test_failed_write_keeps_the_previous_markdown(self) -> None:
        self.write_log(turn("user", "a"))
        self.save()
        md = self.path("t.md")
        with open(md, encoding="utf-8") as f:
            before = f.read()
        with open(self.summary, "w", encoding="utf-8") as f:
            f.write("新しい要約")

        def fail_midway(file, *args, **kwargs):
            opened = open(file, *args, **kwargs)
            if str(file).startswith(os.path.realpath(md)):
                opened.write("途中まで")
                opened.close()
                raise OSError("disk full")
            return opened

        with mock.patch.object(sc, "open", fail_midway, create=True), self.assertRaises(OSError):
            self.save()
        with open(md, encoding="utf-8") as f:
            self.assertEqual(f.read(), before)
        self.assertEqual(sorted(os.listdir(os.path.dirname(md))), [f"{SESSION}.jsonl", "t.md"])

    def test_resaving_keeps_the_permissions_and_symlink_of_the_markdown(self) -> None:
        self.write_log(turn("user", "a"))
        self.save()
        md = self.path("t.md")
        real = os.path.join(self.project, "moved.md")
        os.rename(md, real)
        os.symlink(real, md)
        os.chmod(real, 0o600)
        with open(self.summary, "w", encoding="utf-8") as f:
            f.write("新しい要約")
        self.save()
        self.assertTrue(os.path.islink(md))
        self.assertEqual(os.stat(real).st_mode & 0o777, 0o600)
        with open(real, encoding="utf-8") as f:
            self.assertIn("新しい要約", f.read())

    def test_oversized_log_is_gzipped_and_summarized(self) -> None:
        data = turn("user", "質問" * 300) + turn("assistant", "回答")
        self.write_log(data)
        self.save()
        self.assertEqual(self.saved(), {f"{SESSION}.jsonl.gz": data})
        with open(self.path("t.md"), encoding="utf-8") as f:
            self.assertIn("回答", f.read())
        with open(self.src, "rb") as f:
            self.assertEqual(f.read(), data)

    def test_log_that_outgrew_the_limit_replaces_its_own_link(self) -> None:
        self.write_log(turn("user", "a"))
        self.save()
        with open(self.src, "ab") as f:
            f.write(turn("assistant", "b" * 2000))
        self.save()
        with open(self.src, "rb") as f:
            self.assertEqual(self.saved(), {f"{SESSION}.jsonl.gz": f.read()})

    def test_stale_copy_of_the_same_log_is_removed(self) -> None:
        self.write_log(turn("user", "a"))
        self.save()
        with open(self.src, "rb") as f:
            data = f.read() + turn("assistant", "b" * 2000)
        os.remove(self.src)
        self.write_log(data)
        self.save()
        self.assertEqual(self.saved(), {f"{SESSION}.jsonl.gz": data})

    def test_resaving_updates_grown_log_and_leaves_unchanged_one(self) -> None:
        self.write_log(turn("user", "a" * 2000))
        self.save()
        before = os.stat(self.path(f"{SESSION}.jsonl.gz"))
        self.save()
        after = os.stat(self.path(f"{SESSION}.jsonl.gz"))
        self.assertEqual((before.st_ino, before.st_mtime_ns), (after.st_ino, after.st_mtime_ns))
        with open(self.src, "ab") as f:
            f.write(turn("assistant", "続き"))
        self.save()
        with open(self.src, "rb") as f:
            self.assertEqual(self.saved(), {f"{SESSION}.jsonl.gz": f.read()})

    def test_saved_logs_that_differ_from_source_are_kept(self) -> None:
        self.write_log(turn("user", "a"))
        self.save()
        old_plain, old_gz = turn("user", "保存先にしか無いログ"), turn("user", "保存先にしか無い圧縮ログ")
        plain = self.path(f"{SESSION}.jsonl")
        os.remove(plain)
        with open(plain, "wb") as f:
            f.write(old_plain)
        with gzip.open(plain + ".gz", "wb") as f:
            f.write(old_gz)
        data = turn("user", "b" * 2000)
        self.write_log(data)
        self.save()
        saved = self.saved()
        self.assertEqual(saved.pop(f"{SESSION}.jsonl.gz"), data)
        self.assertCountEqual(saved.values(), [old_plain, old_gz])

    def test_corrupt_saved_gzip_is_kept(self) -> None:
        self.write_log(turn("user", "a" * 2000))
        self.save()
        gz = self.path(f"{SESSION}.jsonl.gz")
        with open(gz, "rb") as f:
            broken = f.read()[:-12]
        with open(gz, "wb") as f:
            f.write(broken)
        self.save()
        names = [n for n in os.listdir(os.path.dirname(gz)) if ".old-" in n]
        self.assertEqual(len(names), 1)
        with open(os.path.join(os.path.dirname(gz), names[0]), "rb") as f:
            self.assertEqual(f.read(), broken)

    def test_failed_compression_leaves_saved_files_untouched(self) -> None:
        self.write_log(turn("user", "a"))
        self.save()
        with open(self.src, "ab") as f:
            f.write(turn("assistant", "b" * 2000))
        with gzip.open(self.path(f"{SESSION}.jsonl") + ".gz", "wb") as f:
            f.write(turn("user", "別のログ"))
        before = self.saved()
        with mock.patch.object(sc.shutil, "copyfileobj"), self.assertRaises(SystemExit):
            self.save()
        self.assertEqual(self.saved(), before)

    def test_tells_that_a_gzipped_log_needs_saving_again(self) -> None:
        self.write_log(turn("user", "a"))
        self.assertNotIn("note:", self.save())
        with open(self.src, "ab") as f:
            f.write(turn("assistant", "b" * 2000))
        self.assertEqual(self.save().count("note:"), 1)
        self.assertEqual(self.save().count("note:"), 1)  # 変化なしの再保存でも出す
        # 今回の保存と関係のない gz は知らせない
        with gzip.open(os.path.join(os.path.dirname(self.path("t.md")), "other.jsonl.gz"), "wb") as f:
            f.write(turn("user", "別のログ"))
        self.assertEqual(self.save().count("note:"), 1)

    def test_kept_old_logs_are_not_reported_as_snapshots(self) -> None:
        self.write_log(turn("user", "a"))
        self.save()
        dst = self.path(f"{SESSION}.jsonl")
        os.remove(dst)
        with open(dst, "wb") as f:
            f.write(turn("user", "保存先にしか無いログ"))
        out = self.save()
        self.assertIn("kept:", out)
        self.assertNotIn("note:", out)

    def test_gzip_keeps_the_permissions_of_the_source(self) -> None:
        self.write_log(turn("user", "a" * 2000))
        os.chmod(self.src, 0o600)
        self.save()
        self.assertEqual(os.stat(self.path(f"{SESSION}.jsonl.gz")).st_mode & 0o777, 0o600)

    def test_warns_when_a_saved_file_exceeds_the_github_limit(self) -> None:
        self.write_log(turn("user", "a" * 500))
        self.assertNotIn("warning:", self.save())
        with mock.patch.object(sc, "GITHUB_FILE_LIMIT", 100):
            self.assertIn("warning:", self.save())


if __name__ == "__main__":
    unittest.main()

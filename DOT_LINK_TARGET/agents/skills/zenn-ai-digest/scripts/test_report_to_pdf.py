#!/usr/bin/env python3
"""report_to_pdf.sh のテスト。

実行: python3 -m unittest test_report_to_pdf（このディレクトリで）
変換は npx の代役で確かめる。本物の md-to-pdf でも試すときは ZENN_PDF_E2E=1 を付ける
（ポートを待ち受けるので、サンドボックスの外で実行する）。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.realpath(__file__)), "report_to_pdf.sh")
NAME = "zenn-ai-digest-20261225.md"

# 呼ばれ方を記録し、本物と同じ場所に PDF を作る代役
FAKE_NPX = f"""#!{sys.executable}
import json, os, sys
with open(os.environ["NPX_LOG"], "w") as f:
    with open(sys.argv[2]) as report:
        content = report.read()
    json.dump({{"argv": sys.argv[1:], "cwd": os.getcwd(), "stdin": sys.stdin.read(), "content": content}}, f)
if not os.environ.get("NPX_NO_PDF"):
    with open(sys.argv[2][:-3] + ".pdf", "w") as f:
        f.write("%PDF-")
"""


class ReportToPdfTests(unittest.TestCase):
    def setUp(self) -> None:
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = os.path.realpath(root.name)
        self.log = os.path.join(self.root, "npx.json")
        bin_dir = os.path.join(self.root, "bin")
        os.mkdir(bin_dir)
        with open(os.path.join(bin_dir, "npx"), "w", encoding="utf-8") as f:
            f.write(FAKE_NPX)
        os.chmod(os.path.join(bin_dir, "npx"), 0o755)
        self.env = {**os.environ, "NPX_LOG": self.log, "PATH": bin_dir + os.pathsep + os.environ["PATH"]}

    def report(self, directory: str = "reports", name: str = NAME, text: str = "# 見出し\n\n本文\n") -> str:
        path = os.path.join(self.root, directory, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def run_script(self, *args: str, **kwargs) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", SCRIPT, *args], env=kwargs.pop("env", self.env),
                              capture_output=True, text=True, **kwargs)

    def call(self) -> dict:
        with open(self.log, encoding="utf-8") as f:
            return json.load(f)

    def assert_rejected(self, *args: str) -> None:
        result = self.run_script(*args)
        self.assertEqual(result.returncode, 2, result)
        self.assertIn("error:", result.stderr)
        self.assertFalse(os.path.exists(self.log), "変換ツールが呼ばれた")

    def test_converts_a_report(self) -> None:
        for directory in ("reports", "空白 と日本語（1）", "-dash"):
            with self.subTest(directory):
                path = self.report(directory)
                result = self.run_script(path)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(path[:-3] + ".pdf", result.stdout)
                with open(path[:-3] + ".pdf", encoding="utf-8") as f:
                    self.assertEqual(f.read(), "%PDF-")
                call = self.call()
                self.assertEqual(call["argv"][0], "md-to-pdf")
                self.assertEqual(call["content"], "# 見出し\n\n本文\n")

    def test_tool_gets_a_temporary_copy_and_fixed_options(self) -> None:
        path = self.report()
        result = self.run_script(path, input="標準入力の内容", cwd=os.path.dirname(path))
        self.assertEqual(result.returncode, 0, result.stderr)
        call = self.call()
        work, name = os.path.split(call["argv"][1])
        self.assertEqual(name, NAME)
        self.assertNotEqual(os.path.realpath(work), os.path.dirname(path))
        self.assertFalse(os.path.exists(work), "一時フォルダが残っている")
        self.assertEqual(call["argv"][2:], ["--basedir", work, "--marked-options", '{"sanitize":true}'])
        self.assertEqual(call["stdin"], "")
        self.assertEqual(call["cwd"], "/")

    def test_replaces_an_existing_pdf_without_touching_its_other_links(self) -> None:
        path = self.report()
        other = self.report(name="other.txt", text="元の内容")
        os.link(other, path[:-3] + ".pdf")
        self.assertEqual(self.run_script(path).returncode, 0)
        with open(other, encoding="utf-8") as f:
            self.assertEqual(f.read(), "元の内容")

    def test_rejects_anything_but_one_argument(self) -> None:
        path = self.report()
        for args in ([], [path, "--version"], ["--version", path], [path, path], [path, ""]):
            with self.subTest(args):
                self.assert_rejected(*args)

    def test_rejects_option_like_and_relative_paths(self) -> None:
        path = self.report()
        for arg in ("", "--version", "--", "-h", f"--x={path}", NAME, f"./{NAME}", f"-/{NAME}", f"~/{NAME}"):
            with self.subTest(arg):
                self.assert_rejected(arg)

    def test_rejects_other_file_names(self) -> None:
        for name in ("evil.md", "--version.md", "zenn-ai-digest-2026122.md", "zenn-ai-digest-202612255.md",
                     "zenn-ai-digest-20261225.js", "zenn-ai-digest-20261225.md.js", "x-" + NAME,
                     "zenn-ai-digest-２０２６１２２５.md"):
            with self.subTest(name):
                self.assert_rejected(self.report(name=name))

    def test_rejects_symlinks(self) -> None:
        path = self.report()
        os.symlink(os.path.dirname(path), os.path.join(self.root, "linked-dir"))
        os.mkdir(os.path.join(self.root, "links"))
        link = os.path.join(self.root, "links", NAME)
        os.symlink(path, link)
        self.assert_rejected(link)
        self.assert_rejected(os.path.join(self.root, "linked-dir", NAME))

    def test_rejects_directory_as_output(self) -> None:
        path = self.report()
        os.mkdir(path[:-3] + ".pdf")
        self.assert_rejected(path)

    def test_rejects_symlinked_output(self) -> None:
        path = self.report()
        target = self.report(name="other.txt", text="元の内容")
        os.symlink(target, path[:-3] + ".pdf")
        self.assert_rejected(path)
        with open(target, encoding="utf-8") as f:
            self.assertEqual(f.read(), "元の内容")

    def test_rejects_non_canonical_paths(self) -> None:
        path = self.report()
        directory = os.path.dirname(path)
        for arg in (f"{directory}/../reports/{NAME}", f"{directory}/./{NAME}", f"{directory}//{NAME}"):
            with self.subTest(arg):
                self.assert_rejected(arg)

    def test_rejects_newlines_quotes_and_shell_characters(self) -> None:
        for char in ("\n", "\r", "\t", "\x1b", "'", '"', "`", "$", "\\"):
            with self.subTest(repr(char)):
                self.assert_rejected(self.report(f"a{char}b"))
        path = self.report()
        for arg in (path + "\n", path + "\n--version", "\n" + path, f'"{path}"'):
            with self.subTest(repr(arg)):
                self.assert_rejected(arg)

    def test_rejects_missing_file_and_directory(self) -> None:
        self.assert_rejected(os.path.join(self.root, NAME))
        self.assert_rejected(os.path.join(self.root, "none", NAME))
        os.makedirs(os.path.join(self.root, "dir", NAME))
        self.assert_rejected(os.path.join(self.root, "dir", NAME))

    def test_rejects_reports_that_do_not_start_with_a_heading(self) -> None:
        for text in ("---\ntitle: x\n---\n# 見出し\n", "\ufeff---\ntitle: x\n---\n", "\n# 見出し\n", "", "本文\n"):
            with self.subTest(text):
                self.assert_rejected(self.report(text=text))

    def test_fails_when_no_pdf_is_made(self) -> None:
        result = self.run_script(self.report(), env={**self.env, "NPX_NO_PDF": "1"})
        self.assertNotEqual(result.returncode, 0)

    @unittest.skipUnless(os.environ.get("ZENN_PDF_E2E"), "ZENN_PDF_E2E=1 のときだけ本物で変換する")
    def test_real_conversion(self) -> None:
        text = "# 見出し\n\n本文 `<b>`\n\n<script>document.body.replaceChildren()</script>\n\n末尾\n"
        path = self.report("空白 と日本語", text=text)
        result = self.run_script(path, env=dict(os.environ))
        self.assertEqual(result.returncode, 0, result.stderr)
        with open(path[:-3] + ".pdf", "rb") as f:
            self.assertEqual(f.read(5), b"%PDF-")
        if shutil.which("pdftotext"):
            out = subprocess.run(["pdftotext", path[:-3] + ".pdf", "-"], capture_output=True, text=True).stdout
            for part in ("見出し", "<b>", "<script>", "末尾"):  # HTML は動かず、文字として出る
                self.assertIn(part, out)


if __name__ == "__main__":
    unittest.main()

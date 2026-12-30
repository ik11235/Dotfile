#!/usr/bin/env python3
"""PreToolUse(Bash): メインの working tree でのブランチ切り替えを止める。

ブランチ作業は git worktree で行う方針のため、git switch / git checkout <branch>
（-b・-B・--detach を含む）がメインの working tree に向いていたら exit 2 で拒否する。
git checkout -- <file> や git checkout <ref> -- <file> のファイル復元は通す。
RTK フックが書き換えた後の `rtk git ...` や、`rtk bypass git ...`・`command git ...`・
`env git ...` も判定する。
"""
import json
import os
import re
import shlex
import subprocess
import sys


def git(cwd, *args):
    r = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True)
    return r.returncode, r.stdout.strip()


def is_main_tree(cwd):
    rc, git_dir = git(cwd, "rev-parse", "--absolute-git-dir")
    if rc != 0:
        return False
    rc, common = git(cwd, "rev-parse", "--git-common-dir")
    if rc != 0:
        return False
    common = os.path.realpath(os.path.join(cwd, common))
    return os.path.realpath(git_dir) == common


def is_commitish(cwd, arg):
    return git(cwd, "rev-parse", "--verify", "--quiet", arg + "^{commit}")[0] == 0


HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?^\s*\2\s*$", re.S | re.M)
OPERATORS = {"&&", "||", ";", "|", "&", "(", ")", ";;", "|&"}


def segments(command):
    """ヒアドキュメント本文を除き、引用符を保ったまま演算子・改行で区切る。"""
    command = HEREDOC.sub("", command)
    lex = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    try:
        tokens = list(lex)
    except ValueError:
        yield command.split()
        return
    seg = []
    for tok in tokens:
        if tok in OPERATORS:
            yield seg
            seg = []
        else:
            seg.append(tok)
    yield seg


def find_violation(command, cwd):
    for words in segments(command):
        # 先頭の環境変数代入・command・env・rtk（proxy / bypass つきも）を、重なっていても外す
        while words:
            if words[0] in ("command", "env") or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
                words = words[1:]
            elif words[0] == "rtk":
                words = words[2:] if words[1:2] in (["proxy"], ["bypass"]) else words[1:]
            else:
                break
        if not words or os.path.basename(words[0]) != "git":
            continue
        dir_ = cwd
        i = 1
        while i < len(words) and words[i].startswith("-"):
            if words[i] == "-C" and i + 1 < len(words):
                dir_ = os.path.join(dir_, os.path.expanduser(words[i + 1]))
                i += 2
            elif words[i] == "-c" and i + 1 < len(words):
                i += 2
            else:
                i += 1
        if i >= len(words):
            continue
        sub, args = words[i], words[i + 1 :]
        if sub == "switch":
            if "-h" in args or "--help" in args:
                continue
        elif sub == "checkout":
            if "--" in args:
                continue
            opts = {"-b", "-B", "--detach", "--orphan"}
            positional = [a for a in args if not a.startswith("-")]
            if not (opts & set(args)) and not (positional and is_commitish(dir_, positional[0])):
                continue
        else:
            continue
        if is_main_tree(dir_):
            return " ".join(words)
    return None


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    command = (data.get("tool_input") or {}).get("command") or ""
    cwd = data.get("cwd") or os.getcwd()
    hit = find_violation(command, cwd)
    if hit:
        print(
            f"メインの working tree でのブランチ切り替えは禁止: `{hit}`。"
            "git worktree add で別ディレクトリを作って作業すること",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

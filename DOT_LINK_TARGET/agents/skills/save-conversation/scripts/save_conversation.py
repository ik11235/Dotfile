#!/usr/bin/env python3
"""save_conversation.py — Claude Code / Codex / Antigravity 会話ログ保存の機械処理を一括実行する。

やること:
  1. セッション UUID の特定（Claude Code / Codex / Antigravity）
  2. ${dest}/${YYYY-MM-DD}/${uuid}/ の作成（日付は保存日。既存のセッションディレクトリがあればそれを再利用）
  3. 生ログ jsonl のハードリンク作成（atomic rename による stale link は inode 比較で検出して貼り直す）。
     大きすぎて GitHub に push できない jsonl は、ハードリンクの代わりに .jsonl.gz を書く
  4. jsonl から user/assistant のテキストを機械抽出し、frontmatter + Summary + Conversation Log の
     要約 MD を組み立てて書き出す

モデル側はタイトルと Summary 本文（--summary-file）だけ用意すればよい。

保存先の決め方:
  Claude Code の既定保存先は環境変数 CLAUDE_SAVE_CONV_VAULT_DIR が指す vault 保存先
  （未設定ならエラー終了）。"vault"（typo の "valut" も可）を明示しても同じ。
  Codex の既定保存先は CODEX_SAVE_CONV_VAULT_DIR。未設定なら Claude 用保存先
  （末尾が claude_code）の兄弟ディレクトリ codex を使う。導出できなければエラー終了。
  Antigravity の既定保存先は ANTIGRAVITY_SAVE_CONV_VAULT_DIR。未設定なら Claude 用保存先
  （末尾が claude_code）の兄弟ディレクトリ antigravity を使う。導出できなければエラー終了。
  --dest に "pwd" を渡すと ${cwd} を保存先ルートにする（旧デフォルト挙動）。
  どの保存先でも ${root}/${YYYY-MM-DD}/${uuid}/ の形で日付フォルダを挟む。同じセッションを
  別の日に保存し直したときは、既存の ${root}/*/${uuid}/（旧形式の ${root}/${uuid}/ も含む）を
  再利用し、日付フォルダが分裂しないようにする。
  生ログ jsonl の探索元は常に実際のセッション cwd（--cwd / --project-dir）から導出する
  ため、別ディレクトリで起動したセッションを vault に集約しても正しくハードリンクされる。

usage:
  save_conversation.py --title "会話のタイトル" --summary-file /tmp/summary.md
  save_conversation.py --title "..." --summary-file ... --dest pwd
  save_conversation.py --title "..." --summary-file ... --dest /path/to/save
  save_conversation.py --source codex --title "..." --summary-file ...
  save_conversation.py --source antigravity --title "..." --summary-file ...
  save_conversation.py --title "..." --summary-file ... --session <uuid> --cwd <dir> --project-dir <dir>
"""
import argparse
import datetime
import glob
import gzip
import json
import os
import re
import shutil
import sys
import zlib

UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)

# vault 保存先を指定する環境変数名。
# このスクリプトには埋め込まない。
# シェル設定 （zshrc 等）で定義する。
VAULT_DIR_ENV = "CLAUDE_SAVE_CONV_VAULT_DIR"
# Claude 以外の実行元ごとの (環境変数名, claude_code 兄弟ディレクトリ名, 表示ラベル)
SOURCE_VAULT_FALLBACK = {
    "codex": ("CODEX_SAVE_CONV_VAULT_DIR", "codex", "Codex"),
    "antigravity": ("ANTIGRAVITY_SAVE_CONV_VAULT_DIR", "antigravity", "Antigravity"),
}
AGY_DEFAULT_APP_DATA_DIR = os.path.join(os.path.expanduser("~"), ".gemini", "antigravity-cli")
# vault 保存を要求するキーワード（typo 許容）
VAULT_KEYWORDS = {"vault", "valut"}
# cwd 保存（旧デフォルト挙動）を要求するキーワード
PWD_KEYWORDS = {"pwd"}
DATE_DIR_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# GitHub は 100MB を超えるファイルの push を拒否する。
GITHUB_FILE_LIMIT = 100 * 1000 * 1000
# ハードリンクは保存後もセッションの続きで伸びるので、上限より手前で gzip に切り替える。
MAX_LINKED_JSONL = 90 * 1000 * 1000
CODEX_SESSION_RE = re.compile(r"rollout-.*-([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.jsonl$")


def resolve_dest(dest: str | None, cwd: str, source: str = "claude") -> str:
    """保存先ルートを解決する。

    - None / "vault" / "valut": source 別の環境変数。Codex / Antigravity は Claude 用保存先の
      末尾が claude_code なら兄弟ディレクトリ（codex / antigravity）をフォールバックに使う。未解決ならエラー終了。
    - "pwd"（大小無視）: cwd 直下に保存（旧デフォルト挙動）。
    - それ以外: PATH とみなしてそのパスを保存先にする（従来の PATH 指定挙動を保持）。
    """
    keyword = dest.strip().lower() if dest is not None else None
    if keyword in PWD_KEYWORDS:
        return cwd
    if keyword is None or keyword in VAULT_KEYWORDS:
        if source in SOURCE_VAULT_FALLBACK:
            env_name, sibling_name, label = SOURCE_VAULT_FALLBACK[source]
            source_dir = os.environ.get(env_name)
            if source_dir:
                return os.path.abspath(os.path.expanduser(source_dir))
            claude_dir = os.environ.get(VAULT_DIR_ENV)
            if claude_dir:
                claude_dir = os.path.abspath(os.path.expanduser(claude_dir))
                if os.path.basename(claude_dir) == "claude_code":
                    return os.path.join(os.path.dirname(claude_dir), sibling_name)
            sys.exit(
                f"error: {label} の vault 保存先が未定義です。環境変数 "
                f"{env_name} に保存先を設定してください"
                "（cwd に保存したい場合は --dest pwd）"
            )
        vault_dir = os.environ.get(VAULT_DIR_ENV)
        if not vault_dir:
            sys.exit(
                f"error: vault 保存先が未定義です。環境変数 {VAULT_DIR_ENV} に "
                "vault の保存先パスを設定してください（cwd に保存したい場合は --dest pwd）"
            )
        return os.path.abspath(os.path.expanduser(vault_dir))
    return os.path.abspath(os.path.expanduser(dest))


def resolve_session_dir(dest_root: str, session: str, today: str) -> str:
    """セッションの保存ディレクトリを決める。

    既存ディレクトリ（日付フォルダ配下、または日付フォルダ導入前の直下）があればそれを返す。
    再保存のたびに日付フォルダが増えると、同じ会話が複数箇所に散って探しにくくなるため。
    """
    legacy = os.path.join(dest_root, session)
    if os.path.isdir(legacy):
        return legacy
    existing = sorted(
        d for d in glob.glob(os.path.join(dest_root, "*", session))
        if os.path.isdir(d) and DATE_DIR_RE.match(os.path.basename(os.path.dirname(d)))
    )
    if existing:
        return existing[0]
    return os.path.join(dest_root, today, session)


def encode_cwd(cwd: str) -> str:
    """既存コマンドの sed 's/[\\/\\._]/-/g' と同じ変換。"""
    return re.sub(r"[/._]", "-", cwd)


def sanitize_title(title: str) -> str:
    """ファイルシステム安全なタイトルに整形（最大50文字）。"""
    title = re.sub(r'[\\/:*?"<>|]', " ", title)
    title = re.sub(r"\s+", " ", title).strip()
    return title[:50].strip()


def find_session(project_dir: str, session: str | None, env_session: str | None) -> str:
    if session:  # --session 明示指定は厳密に従う
        return session
    # 環境変数のセッションは project_dir に実在する場合のみ採用
    # （--cwd/--project-dir を別環境に向けたときに誤爆しないため）
    if env_session and glob.glob(os.path.join(project_dir, f"*{env_session}*.jsonl")):
        return env_session
    candidates = []
    for p in glob.glob(os.path.join(project_dir, "*.jsonl")):
        stem = os.path.splitext(os.path.basename(p))[0]
        if UUID_RE.match(stem):
            candidates.append(p)
    if not candidates:
        sys.exit(f"error: no session jsonl found in {project_dir}")
    latest = max(candidates, key=os.path.getmtime)
    return os.path.splitext(os.path.basename(latest))[0]


def locate_claude_project_dir(cwd: str, env_session: str | None) -> str:
    """Claude Code のセッション jsonl があるプロジェクトディレクトリを返す。

    通常は cwd をエンコードした ~/.claude/projects/<encoded-cwd>。ただしセッション中に
    cwd が移動していると（例: 保存先ディレクトリへ cd した後）そこには jsonl が無いので、
    環境変数のセッション ID で ~/.claude/projects/*/ を横断して実在する場所を探す。
    """
    projects_root = os.path.join(os.path.expanduser("~"), ".claude", "projects")
    derived = os.path.join(projects_root, encode_cwd(cwd))
    if env_session:
        if os.path.exists(os.path.join(derived, f"{env_session}.jsonl")):
            return derived
        hits = glob.glob(os.path.join(projects_root, "*", f"{env_session}.jsonl"))
        if hits:
            return os.path.dirname(max(hits, key=os.path.getmtime))
    return derived


def prefix_length(saved: str, src: str) -> int | None:
    """saved（.gz は展開後）の中身が src の先頭と一致すれば、その長さを返す。一致しない・読めないなら None。

    生ログは追記されていくので、一致すれば saved は src の古い時点の写しで、消しても何も失わない。
    """
    length = 0
    opener = gzip.open if saved.endswith(".gz") else open
    try:
        with opener(saved, "rb") as old, open(src, "rb") as new:
            while chunk := old.read(1 << 20):
                if new.read(len(chunk)) != chunk:
                    return None
                length += len(chunk)
    except (OSError, EOFError, zlib.error):
        return None
    return length


def write_gzip(src: str, gz: str, keep_old_as: str | None = None) -> None:
    """src を gz に圧縮する。展開して照合できてから置くので、失敗しても既存のファイルは変わらない。

    keep_old_as を渡すと、既にある gz は上書きせず、その名前に変えて残す。
    """
    tmp = f"{gz}.tmp.gz"  # 強制終了で残っても次の保存で上書きされるよう、固定名にする
    size = os.path.getsize(src)
    try:
        with open(src, "rb") as fin, gzip.open(tmp, "wb") as fout:
            shutil.copyfileobj(fin, fout, 1 << 20)
        written = prefix_length(tmp, src)
        if written is None or written < size:
            sys.exit(f"error: {src} の圧縮結果が元のログと一致しません（保存先の既存ファイルは変更していません）")
        shutil.copymode(src, tmp)
        if keep_old_as:
            os.rename(gz, keep_old_as)
        os.replace(tmp, gz)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def aside_name(dst: str) -> str:
    """保存先にしか無い内容を残すときのファイル名（拡張子なし）を返す。"""
    return f"{dst.removesuffix('.jsonl')}.old-{datetime.datetime.now():%Y%m%d%H%M%S%f}"


def keep_if_differs(dst: str, src: str) -> list[str]:
    """保存先の jsonl が src の先頭と一致しなければ、.old-<時刻>.jsonl.gz に写しを残す。dst は消さない。"""
    if os.path.samefile(src, dst) or prefix_length(dst, src) is not None:
        return []
    aside = f"{aside_name(dst)}.jsonl.gz"
    write_gzip(dst, aside)
    return [f"{aside} (kept: differs from the current log)"]


def relink(src: str, dst: str) -> None:
    """dst を src へのハードリンクに置き換える。リンクに失敗しても dst は変わらない。"""
    tmp = f"{dst}.tmp"
    if os.path.lexists(tmp):  # 前回の強制終了で残ったもの
        os.remove(tmp)
    os.link(src, tmp)
    os.replace(tmp, dst)


def gzip_log(src: str, dest_dir: str) -> list[str]:
    """大きすぎる jsonl を .jsonl.gz で保存し、保存先に残っている同名の jsonl を片付ける。

    保存先にしか無い内容（ソースの先頭と一致しない旧ログ）は消さず、.old-<時刻>*.jsonl.gz に残す。
    """
    dst = os.path.join(dest_dir, os.path.basename(src))
    gz = dst + ".gz"
    entries = []

    saved = prefix_length(gz, src) if os.path.exists(gz) else None
    if saved is not None and saved == os.path.getsize(src):
        entries.append(f"{gz} (up to date)")
    else:
        old_gz = f"{aside_name(dst)}-gz.jsonl.gz" if os.path.exists(gz) and saved is None else None
        write_gzip(src, gz, keep_old_as=old_gz)
        if old_gz:
            entries.append(f"{old_gz} (kept: differs from the current log)")
        entries.append(f"{gz} (gzipped: too large for GitHub)")

    if os.path.exists(dst):
        entries.extend(keep_if_differs(dst, src))
        os.remove(dst)
    return entries


def oversized_files(dest_dir: str) -> list[str]:
    """GitHub が push を拒否する大きさのファイルを返す。"""
    paths = (os.path.join(dest_dir, name) for name in sorted(os.listdir(dest_dir)))
    return [p for p in paths if os.path.isfile(p) and os.path.getsize(p) > GITHUB_FILE_LIMIT]


def gzip_snapshots(entries: list[str]) -> list[str]:
    """保存結果の各行（「パス (状態)」）から、今回 gzip で保存したログのパスを返す。"""
    results = (entry.rsplit(" (", 1) for entry in entries)
    return [path for path, state in results if path.endswith(".jsonl.gz") and not state.startswith("kept:")]


def hard_link_sources(sources: list[str], dest_dir: str) -> list[str]:
    """セッションの jsonl をハードリンク。inode 不一致（stale link）は貼り直す。大きすぎるものは gzip で保存する。"""
    linked = []
    for src in sources:
        if os.path.getsize(src) > MAX_LINKED_JSONL:
            linked.extend(gzip_log(src, dest_dir))
            continue
        dst = os.path.join(dest_dir, os.path.basename(src))
        if os.path.exists(dst):
            if os.stat(src).st_ino == os.stat(dst).st_ino:
                linked.append(f"{dst} (up to date)")
                continue
            # atomic rename でソース inode が置き換わった stale link → 貼り直し
            linked.extend(keep_if_differs(dst, src))
            relink(src, dst)
            linked.append(f"{dst} (relinked: stale inode)")
        else:
            os.link(src, dst)
            linked.append(f"{dst} (linked)")
    return linked


def hard_link_logs(project_dir: str, session: str, dest_dir: str) -> list[str]:
    sources = sorted(glob.glob(os.path.join(project_dir, f"*{session}*.jsonl")))
    if not sources:
        sys.exit(f"error: no jsonl matching session {session} in {project_dir}")
    return hard_link_sources(sources, dest_dir)


def find_codex_session(codex_dir: str, session: str | None, env_session: str | None) -> tuple[str, str]:
    """Codex rollout jsonl を特定し、(thread ID, jsonl path) を返す。"""
    sessions_dir = os.path.join(codex_dir, "sessions")
    if not os.path.isdir(sessions_dir):
        sys.exit(f"error: Codex sessions directory not found: {sessions_dir}")

    wanted = session or env_session
    pattern = f"**/*{wanted}*.jsonl" if wanted else "**/rollout-*.jsonl"
    candidates = glob.glob(os.path.join(sessions_dir, pattern), recursive=True)
    if not candidates:
        label = wanted or "latest"
        sys.exit(f"error: no Codex rollout jsonl found for {label} in {sessions_dir}")

    source = max(candidates, key=os.path.getmtime)
    match = CODEX_SESSION_RE.search(os.path.basename(source))
    if not match:
        sys.exit(f"error: could not parse Codex thread ID from {source}")
    return match.group(1), source


def _pick_antigravity_transcript(logs_dir: str) -> str | None:
    """Antigravity の logs ディレクトリから完全版（無ければ compact 版）transcript を返す。"""
    for filename in ("transcript_full.jsonl", "transcript.jsonl"):
        candidate = os.path.join(logs_dir, filename)
        if os.path.isfile(candidate):
            return candidate
    return None


def find_antigravity_session(
    antigravity_dir: str, session: str | None, env_session: str | None
) -> tuple[str, str]:
    """Antigravity の transcript jsonl を特定し、(conversation ID, jsonl path) を返す。"""
    brain_dir = os.path.join(antigravity_dir, "brain")
    if not os.path.isdir(brain_dir):
        sys.exit(f"error: Antigravity brain directory not found: {brain_dir}")

    wanted = session or env_session
    if wanted:
        if os.path.basename(wanted) != wanted or wanted in (".", ".."):
            sys.exit(f"error: invalid Antigravity session ID: {wanted}")
        logs_dir = os.path.join(brain_dir, wanted, ".system_generated", "logs")
        found = _pick_antigravity_transcript(logs_dir)
        if not found:
            sys.exit(f"error: no Antigravity transcript jsonl found for {wanted} in {logs_dir}")
        return wanted, found

    candidates: list[tuple[str, str]] = []
    for entry in os.listdir(brain_dir):
        if not UUID_RE.match(entry):
            continue
        logs_dir = os.path.join(brain_dir, entry, ".system_generated", "logs")
        found = _pick_antigravity_transcript(logs_dir)
        if found:
            candidates.append((entry, found))
    if not candidates:
        sys.exit(f"error: no Antigravity transcript jsonl found in {brain_dir}")
    return max(candidates, key=lambda item: os.path.getmtime(item[1]))


# --- 会話テキスト抽出 -------------------------------------------------------

SYSTEM_REMINDER_RE = re.compile(r"<system-reminder>.*?</system-reminder>", re.DOTALL)
COMMAND_NAME_RE = re.compile(r"<command-name>(.*?)</command-name>", re.DOTALL)
COMMAND_ARGS_RE = re.compile(r"<command-args>(.*?)</command-args>", re.DOTALL)
COMMAND_MSG_RE = re.compile(r"<command-message>.*?</command-message>", re.DOTALL)
LOCAL_STDOUT_RE = re.compile(r"<local-command-stdout>.*?</local-command-stdout>", re.DOTALL)


def clean_text(text: str) -> str:
    """ハーネス由来のメタタグを除去し、コマンド呼び出しは1行に正規化する。"""
    cmd = COMMAND_NAME_RE.search(text)
    if cmd:
        args = COMMAND_ARGS_RE.search(text)
        args_s = args.group(1).strip() if args else ""
        return f"{cmd.group(1).strip()} {args_s}".strip()
    text = SYSTEM_REMINDER_RE.sub("", text)
    text = COMMAND_MSG_RE.sub("", text)
    text = LOCAL_STDOUT_RE.sub("", text)
    return text.strip()


def content_to_text(content) -> str:
    """message.content（str または block 配列）からテキストのみ取り出す。

    tool_use / tool_result / thinking ブロックは要約 MD には載せない
    （生ログ jsonl が完全な形で残るため）。
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
        return "\n".join(parts)
    return ""


def extract_messages(jsonl_path: str) -> list[tuple[str, str]]:
    msgs: list[tuple[str, str]] = []
    seen: set[str] = set()
    with open(jsonl_path, encoding="utf-8") as f:
        for line in f:
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if obj.get("type") not in ("user", "assistant"):
                continue
            if obj.get("isSidechain"):
                continue
            uid = obj.get("uuid")
            if uid:
                if uid in seen:
                    continue
                seen.add(uid)
            message = obj.get("message") or {}
            text = clean_text(content_to_text(message.get("content")))
            if not text:
                continue
            role = "User" if message.get("role") == "user" else "Assistant"
            # 同一 role の連続 assistant メッセージ（ツール実行を挟んだ続き）は結合する
            if msgs and msgs[-1][0] == role == "Assistant":
                msgs[-1] = (role, msgs[-1][1] + "\n\n" + text)
            else:
                msgs.append((role, text))
    return msgs


def extract_codex_messages(jsonl_path: str) -> list[tuple[str, str]]:
    """Codex rollout jsonl から利用者とエージェントの表示メッセージだけを抽出する。"""
    msgs: list[tuple[str, str]] = []
    with open(jsonl_path, encoding="utf-8") as f:
        for line in f:
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if obj.get("type") != "response_item":
                continue
            payload = obj.get("payload") or {}
            if payload.get("type") != "message":
                continue
            role = payload.get("role")
            if role not in ("user", "assistant"):
                continue
            parts = []
            for block in payload.get("content") or []:
                if block.get("type") in ("input_text", "output_text", "text"):
                    parts.append(block.get("text", ""))
            text = "\n".join(parts).strip()
            # Codex が最初に注入するプロジェクト指示・環境情報は会話本文に含めない。
            if not text or text.startswith(("# AGENTS.md instructions for ", "<environment_context>")):
                continue
            label = "User" if role == "user" else "Assistant"
            if msgs and msgs[-1][0] == label == "Assistant":
                msgs[-1] = (label, msgs[-1][1] + "\n\n" + text)
            else:
                msgs.append((label, text))
    return msgs


AGY_USER_REQUEST_RE = re.compile(
    r"<USER_REQUEST>\r?\n?(.*?)\r?\n?</USER_REQUEST>"
    r"(?=\s*(?:<(?:ADDITIONAL_METADATA|USER_SETTINGS_CHANGE|SYSTEM_MESSAGE)>|$))",
    re.DOTALL,
)
AGY_METADATA_RE = re.compile(
    r"<(?:ADDITIONAL_METADATA|USER_SETTINGS_CHANGE|SYSTEM_MESSAGE)>.*?"
    r"</(?:ADDITIONAL_METADATA|USER_SETTINGS_CHANGE|SYSTEM_MESSAGE)>",
    re.DOTALL,
)


def clean_antigravity_user_text(content: str) -> str:
    """Antigravity の USER_INPUT から <USER_REQUEST> 本文だけを取り出す。"""
    match = AGY_USER_REQUEST_RE.search(content)
    if match:
        return match.group(1).strip()
    return AGY_METADATA_RE.sub("", content).strip()


def extract_antigravity_messages(jsonl_path: str) -> list[tuple[str, str]]:
    """Antigravity transcript jsonl から利用者とエージェントの表示メッセージだけを抽出する。"""
    msgs: list[tuple[str, str]] = []
    with open(jsonl_path, encoding="utf-8") as f:
        for line in f:
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            step_type = obj.get("type")
            source = obj.get("source")
            content = obj.get("content")
            if not isinstance(content, str):
                continue
            if step_type == "USER_INPUT":
                if source == "SYSTEM":
                    continue
                text = clean_antigravity_user_text(content)
                if not text:
                    continue
                msgs.append(("User", text))
            elif step_type == "PLANNER_RESPONSE":
                text = content.strip()
                if not text:
                    continue
                if msgs and msgs[-1][0] == "Assistant":
                    msgs[-1] = ("Assistant", msgs[-1][1] + "\n\n" + text)
                else:
                    msgs.append(("Assistant", text))
    return msgs


def build_markdown(session: str, title: str, summary: str, msgs: list[tuple[str, str]],
                   resume_command: str, today: str) -> str:
    lines = [
        "---",
        f"session_uuid: {session}",
        f"session resume command : `{resume_command}`",
        f"date: {today}",
        "---",
        "",
        f"# {title}",
        "",
        "## Summary",
        "",
        summary.strip(),
        "",
        "## Conversation Log",
        "",
    ]
    for role, text in msgs:
        lines.append(f"### {role}")
        lines.append(text)
        lines.append("")
    return "\n".join(lines)


def write_markdown(path: str, text: str) -> None:
    """MD を一時ファイルに書いてから置き換える。途中で失敗しても、前回保存した MD は変わらない。

    UTF-8 にできない文字（対になっていないサロゲート）は ? にする。元の内容は jsonl に残っている。
    """
    path = os.path.realpath(path)  # シンボリックリンクなら、リンクは残して実体を書き換える
    tmp = f"{path}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8", errors="replace") as f:
            if os.path.exists(path):
                shutil.copymode(path, tmp)
            f.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--title", required=True, help="会話タイトル（ファイル名に使用）")
    ap.add_argument("--summary-file", required=True, help="Summary 本文を書いたファイル")
    ap.add_argument("--session", default=None)
    ap.add_argument("--source", choices=("auto", "claude", "codex", "antigravity"), default="auto",
                    help="会話ログの形式。Codex からは codex、Antigravity からは antigravity を明示する")
    ap.add_argument("--cwd", default=os.getcwd(),
                    help="セッションの実 cwd（生ログ jsonl の探索元の導出に使う）")
    ap.add_argument("--dest", default=None,
                    help='保存先ルート。省略時と "vault"/"valut" は Obsidian Vault 配下、'
                         '"pwd" は --cwd 直下、それ以外は PATH とみなす')
    ap.add_argument("--project-dir", default=None,
                    help="セッション jsonl のあるディレクトリ（デフォルト: ~/.claude/projects/<encoded-cwd>）")
    ap.add_argument("--codex-dir", default=os.path.join(os.path.expanduser("~"), ".codex"),
                    help="Codex の状態ディレクトリ（デフォルト: ~/.codex）")
    ap.add_argument(
        "--antigravity-dir",
        default=os.environ.get("ANTIGRAVITY_APP_DATA_DIR") or AGY_DEFAULT_APP_DATA_DIR,
        help="Antigravity のアプリデータディレクトリ（デフォルト: $ANTIGRAVITY_APP_DATA_DIR または ~/.gemini/antigravity-cli）",
    )
    args = ap.parse_args()

    cwd = os.path.abspath(args.cwd)
    # 生ログ jsonl の探索元は常に実 cwd から導出する（保存先 --dest とは独立）
    claude_env_session = os.environ.get("CLAUDE_CODE_SESSION_ID") or None
    codex_env_session = os.environ.get("CODEX_THREAD_ID") or None
    agy_env_session = os.environ.get("ANTIGRAVITY_CONVERSATION_ID") or None
    source = args.source
    if source == "auto":
        # セッション ID の環境変数が最も確かな手がかり。cwd 由来の推測はどれも無いときだけ使う
        # （cwd が移動していると project dir が見つからず Codex と誤判定していたため）。
        if claude_env_session:
            source = "claude"
        elif codex_env_session:
            source = "codex"
        elif agy_env_session or os.environ.get("ANTIGRAVITY_AGENT"):
            source = "antigravity"
        else:
            claude_project_dir = args.project_dir or locate_claude_project_dir(cwd, None)
            source = "claude" if os.path.isdir(claude_project_dir) else "codex"
    dest_root = resolve_dest(args.dest, cwd, source)
    today = datetime.date.today().isoformat()

    with open(args.summary_file, encoding="utf-8") as f:
        summary = f.read()

    title = sanitize_title(args.title)
    if not title:
        sys.exit("error: title is empty after sanitization")

    if source == "codex":
        session, main_jsonl = find_codex_session(
            os.path.abspath(os.path.expanduser(args.codex_dir)), args.session,
            codex_env_session,
        )
        dest_dir = resolve_session_dir(dest_root, session, today)
        os.makedirs(dest_dir, exist_ok=True)
        linked = hard_link_sources([main_jsonl], dest_dir)
        msgs = extract_codex_messages(main_jsonl)
        resume_command = f"codex resume {session}"
    elif source == "antigravity":
        session, main_jsonl = find_antigravity_session(
            os.path.abspath(os.path.expanduser(args.antigravity_dir)), args.session,
            agy_env_session,
        )
        dest_dir = resolve_session_dir(dest_root, session, today)
        os.makedirs(dest_dir, exist_ok=True)
        linked = hard_link_sources([main_jsonl], dest_dir)
        msgs = extract_antigravity_messages(main_jsonl)
        resume_command = f"agy --resume {session}"
    else:
        project_dir = args.project_dir or locate_claude_project_dir(cwd, claude_env_session)
        if not os.path.isdir(project_dir):
            sys.exit(f"error: project dir not found: {project_dir}")
        session = find_session(project_dir, args.session, claude_env_session)
        dest_dir = resolve_session_dir(dest_root, session, today)
        os.makedirs(dest_dir, exist_ok=True)
        linked = hard_link_logs(project_dir, session, dest_dir)
        main_jsonl = os.path.join(dest_dir, f"{session}.jsonl")
        if not os.path.exists(main_jsonl):
            main_jsonl = os.path.join(project_dir, f"{session}.jsonl")
        msgs = extract_messages(main_jsonl)
        resume_command = f"claude --resume {session}"

    md_path = os.path.join(dest_dir, f"{title}.md")
    write_markdown(md_path, build_markdown(session, title, summary, msgs, resume_command, today))

    print(f"session: {session}")
    for entry in linked:
        print(f"jsonl:   {entry}")
    print(f"summary: {md_path}  ({len(msgs)} messages)")
    print(f"rename:  /rename {title}")
    for path in gzip_snapshots(linked):
        print(f"note:    {path} は今の時点の写しです。このあとの会話は入らないので、続けたらもう一度保存してください")
    for path in oversized_files(dest_dir):
        print(f"warning: {path} は 100MB を超えているため、GitHub に push できません")


if __name__ == "__main__":
    main()

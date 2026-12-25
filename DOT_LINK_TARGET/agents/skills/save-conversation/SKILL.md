---
name: save-conversation
description: Save Claude Code, Codex, or Antigravity conversation logs with summary and hard links to raw session logs. Use when the user invokes /save-conversation or asks to save, archive, or persist the current conversation/session log (「会話を保存」「ログを保存」「このセッションを記録して」など). Hard-links the raw jsonl and generates a summary markdown — do not hand-write the conversation log.
allowed-tools:
  - "Bash(python3 ~/.claude/skills/save-conversation/scripts/save_conversation.py*)"
  - "Bash(python3 ~/.agents/skills/save-conversation/scripts/save_conversation.py*)"
  - "Bash(date *)"
  - "Bash(mkdir *)"
  - "Bash(ln *)"
  # /tmp 全体ではなく Summary の一時ファイルだけ。`//` は絶対パス、/tmp の実体 /private/tmp も並べる。allow の Write(path) は評価されないので Edit で書く
  - "Read(//tmp/save-conv-summary-*)"
  - "Read(//private/tmp/save-conv-summary-*)"
  - "Edit(//tmp/save-conv-summary-*)"
  - "Edit(//private/tmp/save-conv-summary-*)"
---

# Save Conversation

現在の Claude Code、Codex、または Antigravity 会話を保存する。機械的な処理（セッション特定・ハードリンク・会話ログ抽出・MD組み立て）はすべて同梱スクリプトが行う。**あなたが書くのはタイトルと Summary だけ**。会話ログ全文を自分で再生成しないこと — 生ログ jsonl を完全な形でハードリンク保全する。

## 保存先の決定（引数の解釈）

`/save-conversation` に渡された引数で保存先が決まる。Step 2 のスクリプト呼び出しにそのまま反映する。

| 引数 | 保存先 | スクリプト引数 |
| --- | --- | --- |
| なし | 実行元ごとの vault 保存先（下記参照。解決できなければエラー終了） | `--dest` 不要 |
| `vault`（typo の `valut` も可） | 引数なしと同じ（vault 保存の明示指定） | `--dest vault` |
| `pwd` | `${cwd}` 配下 | `--dest pwd` |
| 上記以外の文字列 | その文字列を PATH とみなして保存 | `--dest "<引数>"` |

`vault` の実パスはスクリプトには埋め込まず、実行元ごとに解決する。

- Claude Code: `CLAUDE_SAVE_CONV_VAULT_DIR` を使う。
- Codex: `CODEX_SAVE_CONV_VAULT_DIR` を優先する。未設定の場合は `CLAUDE_SAVE_CONV_VAULT_DIR` の末尾が `claude_code` なら、同階層の `codex` を使う（例: `AI-Chat/claude_code` → `AI-Chat/codex`）。導出できなければ設定を求めてエラー終了する。
- Antigravity: `ANTIGRAVITY_SAVE_CONV_VAULT_DIR` を優先する。未設定の場合は `CLAUDE_SAVE_CONV_VAULT_DIR` の末尾が `claude_code` なら、同階層の `antigravity` を使う（例: `AI-Chat/claude_code` → `AI-Chat/antigravity`）。導出できなければ設定を求めてエラー終了する。
- 明示した PATH と `pwd` は実行元にかかわらずその指定を優先する。

環境変数は zshrc 等のシェル設定で定義する。キーワード解決はスクリプト側で行うので、引数の値をそのまま `--dest` に渡せばよい。生ログ jsonl の探索元は保存先と独立して常に実 cwd から導出されるため、別ディレクトリで起動したセッションを vault に集約しても正しくハードリンクされる。

どの保存先でも、実際のディレクトリは `<保存先>/YYYY-MM-DD/<session_uuid>/` になる（日付は保存した日）。後から日付で探せるようにするため。同じセッションを別の日に保存し直した場合は、既存の `<保存先>/*/<session_uuid>/`（日付フォルダ導入前の `<保存先>/<session_uuid>/` も含む）をスクリプトが見つけて再利用する。日付フォルダは分裂しない。

## Step 1: タイトルを決め、Summary を書く

1. この会話の短く説明的なタイトルを決める（会話で使われた言語、最大50文字。`/ \ : * ? " < > |` は使わない — スクリプト側でも除去されるが、最初から安全な形にする）。
2. Summary の一時ファイルのパスを Bash で決める。毎回違う名前にするのは、並行セッションで内容が混線するのを防ぐため。

   ```bash
   date "+/tmp/save-conv-summary-%s-$RANDOM.md"
   ```

3. 出力されたパス（例: `/tmp/save-conv-summary-1791878865-17941.md`）に、Write ツールで Summary 本文だけを書く。Write ツールは環境変数を展開しないので、`$...` を含むパスは渡さない。
   内容は会話全体の要点 — 議論したトピック、下した決定、実行したアクション — を簡潔に。会話の逐語再現は不要（スクリプトが jsonl から抽出する）。

## Step 2: スクリプトを実行する

`--summary-file` には、Step 1 で出力されたパスをそのまま書く。Claude Code では次のように実行する。

```bash
python3 ~/.claude/skills/save-conversation/scripts/save_conversation.py \
  --title "<タイトル>" \
  --summary-file "<Step 1 のパス>"
  # 保存先を指定する場合は上記に --dest を足す（上表参照）:
  #   cwd 保存:  --dest pwd
  #   PATH 指定: --dest "/path/to/save"
```

Codex では `--source codex` を指定する。Codex のセッション ID が環境変数で取得できない場合、スクリプトは `~/.codex/sessions/` 内で最終更新時刻が最も新しい rollout を保存する。別セッションを指定するには `--session <thread-id>` を加える。

```bash
python3 ~/.claude/skills/save-conversation/scripts/save_conversation.py \
  --source codex \
  --title "<タイトル>" \
  --summary-file "<Step 1 のパス>"
```

Antigravity では `--source antigravity` を指定する（`$ANTIGRAVITY_CONVERSATION_ID` または `$ANTIGRAVITY_AGENT` が立っていれば `--source` 省略でも自動判定される）。生ログは `${ANTIGRAVITY_APP_DATA_DIR:-~/.gemini/antigravity-cli}/brain/<conversation-id>/.system_generated/logs/transcript_full.jsonl`（無ければ `transcript.jsonl`）の1本をハードリンクする。別セッションを指定するには `--session <conversation-id>` を加える。

```bash
python3 ~/.agents/skills/save-conversation/scripts/save_conversation.py \
  --source antigravity \
  --title "<タイトル>" \
  --summary-file "<Step 1 のパス>"
```

Antigravity の terminal sandbox でスクリプト本体・生ログ・vault 保存先へのアクセスが `Operation not permitted` になった場合は、`BypassSandbox: true` で再実行する。

スクリプトが自動で行うこと:

- セッション特定: Claude Code は `$CLAUDE_CODE_SESSION_ID` → `~/.claude/projects/`、Codex は `$CODEX_THREAD_ID` → `~/.codex/sessions/` の最新 rollout、Antigravity は `$ANTIGRAVITY_CONVERSATION_ID` → `${ANTIGRAVITY_APP_DATA_DIR:-~/.gemini/antigravity-cli}/brain/` の最新 `transcript_full.jsonl`
- 保存先 `${dest}/YYYY-MM-DD/${session_uuid}/`（`--dest` 省略時は vault 保存先。既存セッションディレクトリがあれば再利用）の作成と jsonl のハードリンク。既存リンクは inode を比較し、atomic rename（tmpfile → rename）でソースが置き換わった stale link は貼り直す。保存先にしか無い内容（元ログの先頭と一致しない jsonl）は消さず、`*.old-<時刻>*.jsonl.gz` に残す
- 90MB を超える jsonl は、ハードリンクの代わりに `<session_uuid>.jsonl.gz` で保存する（GitHub が 100MB 超のファイルの push を拒否するため）。gzip 版は保存した時点の写しなので、会話を続けたら再保存する（スクリプトも `note:` の行で知らせる）
- jsonl から user/assistant のテキストを抽出（tool call・thinking・system-reminder は除外）し、frontmatter + Summary + Conversation Log の MD を同ディレクトリの `<タイトル>.md` に書き出す（resume コマンドは Claude Code が `claude --resume <id>`、Codex が `codex resume <id>`、Antigravity が `agy --resume <id>`）

オプション（通常は不要）: `--session <uuid>` `--cwd <dir>` `--project-dir <dir>` `--codex-dir <dir>` `--antigravity-dir <dir>`

## Step 3: 結果を報告する

スクリプトの出力（保存先パス・メッセージ数）をユーザーに伝える。`note:` や `warning:` の行があれば、それも伝える。`/rename` はビルトインコマンドでツールから呼べないため、ユーザーが実行できる形で提示する:

```
セッション名を変更するには以下を実行してください:
/rename <タイトル>
```

## トラブルシューティング

- `error: project dir not found` — cwd が想定と違う。`--cwd` でセッション開始時のディレクトリを明示する（`$CLAUDE_CODE_SESSION_ID` があれば、セッション中に cd していてもスクリプトが `~/.claude/projects/*/` から jsonl を探すので通常は不要）
- Codex の保存対象が違う — `--session <thread-id>` で `~/.codex/session_index.jsonl` にある thread ID を指定する
- Antigravity の保存対象が違う — `--session <conversation-id>` で `${ANTIGRAVITY_APP_DATA_DIR:-~/.gemini/antigravity-cli}/brain/` 配下の UUID を指定する
- push が 100MB の上限で拒否された — 大きい jsonl が未 push のコミットに入っている。ユーザーに確認してから、大きい jsonl が最初に入ったコミットの1つ前まで `git reset --soft` で戻す。`/save-conversation` で保存し直すと gzip 版に置き換わるので、`git add -A <セッションのディレクトリ>` で古い jsonl の削除もステージしてからコミットし直す（`.jsonl.gz` だけを add すると、ステージに残った jsonl がまた入る）
- スクリプトが失敗した場合のみ、手動の手順（mkdir → ln → MD 手書き）にフォールバックしてよい。その際も会話ログは要点のみに留め、全文再生成はしない

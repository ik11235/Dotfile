---
name: commit-draft
description: 未コミットのdiffを分析し、Claude Code、Codex、または Antigravity で実行できる git commit（＋push）スクリプトを生成する
user-invocable: true
model: sonnet
disable-model-invocation: true
allowed-tools:
  # `git -C * …` は -c を挟んだ任意コマンドまで通すため使わない。-C なしでもサブディレクトリからリポジトリ全体を見られる
  - "Bash(git status *)"
  - "Bash(git diff *)"
  - "Bash(git log *)"
  - "Bash(git rev-parse *)"
  - "Bash(git remote)"
  - "Bash(ls *)"
  - "Bash(head *)"
  - "Bash(grep *)"
  - "Bash(jq *)"
  - "Bash(date *)"
  # RTK フックが git status/diff/log・grep・ls・jq を `rtk …` に書き換えてから許可ルールと照合するため、書き換え後の形も並べる
  # head はパイプの後ろでしか使わない（書き換えられない）ので rtk read は足さない
  - "Bash(rtk git status *)"
  - "Bash(rtk git diff *)"
  - "Bash(rtk git log *)"
  - "Bash(rtk grep *)"
  - "Bash(rtk ls *)"
  - "Bash(rtk jq *)"
  # `/` 始まりはプロジェクトルート相対になるため `//` で絶対パスにし、/tmp の実体 /private/tmp も並べる。allow の Write(path) は評価されないので Edit で書く
  - "Read(//tmp/commit-draft-*)"
  - "Read(//private/tmp/commit-draft-*)"
  - "Edit(//tmp/commit-draft-*)"
  - "Edit(//private/tmp/commit-draft-*)"
  - "Read(**/lefthook.yml)"
  - "Read(**/.husky/*)"
---

# commit-draft — diffからコミットコマンドを生成

未コミットの変更を分析し、Claude Code、Codex、または Antigravity で確認・実行できるコミットスクリプトを出力する。

## 手順

### 1. 状態とスタイルの取得（1回のBashにまとめる）

**差分の中身（フルdiff）はこの段階ではまだ読まない。** まず `--stat`（ファイル一覧＋増減行数）までを1回のBashコマンドでまとめて取得する。これがトークン節約と高速化の要 — 往復が減り、巨大ファイルの中身をコンテキストに流し込まずに済む。`cd` は使わない（Bashツールの不要な権限プロンプトを避けるため）。

```bash
ROOT=$(git rev-parse --show-toplevel) && \
git status --porcelain=v1 --branch && \
git diff --stat && \
git diff --cached --stat && \
git log --oneline -5 && \
date "+DRAFT_ID=%s-$RANDOM" && \
ls "$ROOT"/lefthook.yml "$ROOT"/.husky/prepare-commit-msg 2>/dev/null
```

- `ROOT` の値（リポジトリルートの絶対パス）は、**出力するシェルスクリプトにも絶対パスとしてハードコードする**（後述）。スクリプト内では `git rev-parse` を実行時に呼ばない
- `git status` に `-uall` フラグは使わない
- `git status` は `--porcelain` で取る。通常形式はパスがカレントディレクトリ相対になり、`cd "$ROOT"` するスクリプトの `git add` に流用すると壊れる。porcelain・`diff --stat` のパスはルート相対
- `DRAFT_ID`（unixtime＋乱数）は出力スクリプトのファイル名に使う（後述）。`ls` は対象が無いと非0で終わるため、`date` はその前に置く
- 末尾の `ls` で `prepare-commit-msg` hookの有無だけを安く確認する。ヒットした場合のみ、必要に応じて該当ファイルをReadして内容（プレフィックス自動付与の有無）を確かめる。存在しなければそれ以上読まない
- Antigravity で terminal sandbox によりグローバル git 設定の読み込みが拒否された場合は、`BypassSandbox: true` で同じコマンドを再実行する

### 2. 差分内容の取得（必要なものだけ）

`--stat` の結果を見て、**コミットメッセージ作成に内容の理解が必要なファイルだけ**フル差分を取る。全ファイルのフル差分を無条件に取得しない。

**内容を読まずstatだけで判断するもの（フルdiffをスキップ）:**
- `*.jsonl` などの会話ログ・生成記録、`*.lock` 等のロックファイル、ビルド生成物、`node_modules`、巨大バイナリ
- `--stat` で数百行を超える大規模差分のファイル

これらはファイル名と増減行数から目的が自明（例: 「会話ログ追加」「依存更新」）なため、中身を読む価値がない。

**内容を読むもの:** 上記以外の、ソース・ドキュメント・設定の実質的な変更。

フル差分は除外pathspecで取得し、保険でバイト上限を付ける（除外パターンはリポジトリの生成物に応じて調整する）:

```bash
git diff --cached -- ':/' ':(exclude)*.jsonl' ':(exclude)*.lock' | head -c 20000
git diff           -- ':/' ':(exclude)*.jsonl' ':(exclude)*.lock' | head -c 20000
```

`head -c` で頭打ちになった（出力が途中で切れた）場合は、残りはstatベースで判断し、メッセージは要約レベルに留める。差分が全てスキップ対象（例: jsonlのみのコミット）なら、フルdiffコマンド自体を省略してstatだけでメッセージを決める。

#### 秘密情報の軽量チェック

コミット対象に秘密情報が混ざっていないかを安くスキャンする。このskillはたいていステージ前に動くので、`--cached` だけを見ると空振りし、「ヒットなし」に見えてしまう。`HEAD` との差分と、`git diff` に出ない新規ファイル（`git status` の `??`。ルートの絶対パスを付けて渡す）の両方を見る:

```bash
git diff HEAD -- ':/' ':(top,exclude)*.jsonl' ':(top,exclude)*.lock' | grep -inE 'api[_-]?key|secret|password|passwd|token|BEGIN [A-Z ]*PRIVATE KEY' | head -20
grep -rinE --exclude='*.jsonl' --exclude='*.lock' 'api[_-]?key|secret|password|passwd|token|BEGIN [A-Z ]*PRIVATE KEY' <新規ファイル...> | head -20
```

コミット対象が `*.jsonl`・`*.lock` だけなら省略してよい。その場合は、スキャンしていないことを出力に一言書く。

ヒットがあれば commit-draft の出力時にユーザーへ警告する（後述）。ヒットが多数・判断に迷う・コード変更を含む重要コミットの場合に**限って**、`commit-reviewer` サブエージェントを起動して第三者レビューを依頼する。日常的なノート・ログ更新では起動しない（毎回サブエージェントを焚くとトークンと時間の無駄になるため）。

### 3. 変更の分析

差分（必要な範囲）の内容から以下を判断する:

- 変更の目的（バグ修正、機能追加、リファクタ、設定変更など）
- 論理的なコミット単位への分割が必要か
- コミットメッセージの行数（後述の判断基準を参照）
- **エージェント（Claude / Antigravity 等）が変更に関与したか**（後述のCo-Authored-By判定を参照）

#### コミットメッセージの行数判断

1行目（要約行）は常に必要。本文（3行目以降）を付けるかどうかは変更の性質で判断する。

**1行で十分なケース:**
- 変更の意図が要約行だけで伝わる（リネーム、typo修正、依存更新、単純な追加・削除など）
- 例: `未使用のisTargetJobUrl関数を削除`

**複数行にすべきケース:**
- 「なぜ」この変更をしたかが要約行だけでは伝わらない
- 複数ファイルにまたがる変更で、変更箇所の関係性を説明したい
- 既存の動作を変えるため、変更前後の違いを示したい
- 代替案があった中で特定のアプローチを選んだ理由がある

迷ったら1行でよい。ただし、「要約行を読んだレビュアーが『なぜ？』と思うかどうか」を基準にする。

### Co-Authored-By の判定

このセッション内でエージェント（Claude / Antigravity 等）が変更に関与した場合、コミットメッセージの末尾に `Co-Authored-By` トレーラーを追加する。

**関与ありと判断するケース:**
- エージェントがコード変更を提案し、ユーザーがそれを採用した
- エージェントがEdit/Writeツールで直接ファイルを編集した
- エージェントが生成したコードをユーザーが貼り付けて適用した
- エージェントとユーザーの共同作業で変更が生まれた

**関与なしと判断するケース:**
- ユーザーが自分で書いた変更に対し、コミットコマンドの生成のみを依頼された
- エージェントはコードレビューやアドバイスのみで、変更内容自体はユーザーが独自に作成した
- このセッション内でエージェントがEdit/Writeツールを使った形跡がなく、ユーザーからも「エージェントが書いた」という明示がない場合

デフォルトはCo-Authored-By **なし**。確実にエージェントが変更に関与したと判断できる場合のみ付ける。「このセッションで自分がコードを書いた/編集した記憶があるか？」を基準にする。コミットコマンドの生成だけを頼まれた場合は関与なし。

**フォーマット:**

トレーラーはコミットメッセージ本文の最後に空行を挟んで配置する。

Claude Code:
```
Co-Authored-By: <モデル名> <noreply@anthropic.com>
```

Antigravity:
```
Co-Authored-By: <モデル名> <noreply@google.com>
```

**`<モデル名>` の決め方:**

- **Claude Code**: このskillは `model: sonnet` で動くため、システムプロンプトに書かれた自分のモデル名は変更を書いたモデルではない。セッションの生ログから「skill起動（`<command-message>` で始まるターン）を除いた、commit-draft 起動前の最後の応答のモデル」を取得して使う:

```bash
jq -rs '(map(.type=="user" and ((.message.content|tostring)|startswith("<command-message>commit-draft<")))|rindex(true)) as $i
| (if $i then .[:$i] else . end)
| reduce .[] as $e ({skill:false, model:null};
    if $e.type=="user" and ($e.message.content|type)=="string" then
      ($e.message.content) as $c
      | if ($c|startswith("<command-message>")) then .skill=true
        elif ($c|test("^<(local-command|command-name|system-reminder)")) then .
        else .skill=false end
    elif $e.type=="assistant" and (.skill|not) and ($e.message.model//"<synthetic>")!="<synthetic>" then .model=$e.message.model
    else . end)
| .model // "none"' ~/.claude/projects/*/"$CLAUDE_CODE_SESSION_ID".jsonl
```

  - 出力はモデルID。表示名に変換して使う（例: `claude-opus-5-5` → `Claude Opus 5.5`、`claude-sonnet-5` → `Claude Sonnet 5`、`claude-haiku-4-5-20251001` → `Claude Haiku 4.5`）
  - save-conversation など他の `model:` 指定skillのターンも除外されるため、直前にそれらを実行していても正しく取れる
  - `none` やエラー（Codex 実行時・ログが見つからない等）のときだけ、システムプロンプト記載の自分のモデル名で代替する

- **Antigravity**: frontmatter の `model:` は無視されセッションのアクティブモデルでそのまま動くため、通常は現在のセッションのモデル表示名（例: `Gemini 4 Neon`）を使う。途中でモデルを切り替えていて生ログから直前の応答モデルを確認したい場合は、以下で取得できる:

```bash
jq -rs '(map(.type=="USER_INPUT" and ((.content|tostring)|test("<USER_REQUEST>\\s*/commit-draft\\b")))|rindex(true)) as $i
| (if $i then .[:$i] else . end)
| map(select(.type=="PLANNER_RESPONSE" and (.model//"")!=""))
| last.model // "none"' "${ANTIGRAVITY_APP_DATA_DIR:-$HOME/.gemini/antigravity-cli}/brain/$ANTIGRAVITY_CONVERSATION_ID/.system_generated/logs/transcript.jsonl"
```

  - モデルIDをそのまま書かず、人間が読める表示名に整形する（末尾の effort サフィックス `-high` 等は除く。例: `gemini-4-neon-high` → `Gemini 4 Neon`）

### 4. コミット単位の決定

#### 1コミットにまとめる場合
- 変更が単一の目的に収まる場合

#### 複数コミットに分割する場合
- 異なる目的の変更が混在している場合
- 分割する場合は実行順序を明示する

### 5. 出力

#### 出力方式

Claude Code の `!` プレフィックスは内部で `(eval)` を使うため、heredoc や複数行の入力は動作しない。また、長い1行コマンドを直接表示すると、ターミナル幅で折り返し＋インデントが入りコピペが壊れる。

この問題を回避するため、**コマンドをシェルスクリプトに書き出し、短い実行コマンドを提示する**方式を取る。

**手順:**

1. Writeツールで `/tmp/commit-draft-<DRAFT_ID>.sh` に書き出す（`<DRAFT_ID>` は手順1の出力値。例: `/tmp/commit-draft-1791878865-17941.sh`）
   - 固定名にしないのは、複数セッションで並列に commit-draft を実行すると同じファイルを上書きし合い、別リポジトリ向けのスクリプトを実行してしまう事故を防ぐため。unixtime だけだと同一秒の並列実行で衝突するので乱数を併用する
   - 新規ファイルなので事前のReadは不要
2. スクリプトの中身をコードブロックでユーザーに表示する（何が実行されるか確認できるようにするため）
3. 実行環境に応じた短いコマンドを提示する:

Claude Code / Antigravity:
```
! bash /tmp/commit-draft-<DRAFT_ID>.sh
```

Codex:
```bash
bash /tmp/commit-draft-<DRAFT_ID>.sh
```

`<DRAFT_ID>` は実際の値に置き換えて提示する（プレースホルダのまま出さない）。

#### スクリプトの書き方

- **先頭で必ずgitリポジトリのルートに `cd` する** — 手順1で取得した絶対パスをハードコードする（`git rev-parse` を実行時に呼ばない）。スクリプトがどのディレクトリから実行されても、常に正しいリポジトリで動作するようにするため
- **`git add .` や `git add -A` は使わない** — 必ずファイル名を個別指定する
- **`set -e` を付ける** — エラー時に即停止するため

**1行メッセージの例:**
```bash
#!/bin/bash
set -e
cd "/absolute/path/to/repo-root"
git add file1 file2
git commit -m "要約行"
```

**複数行メッセージの例（heredoc）:**
```bash
#!/bin/bash
set -e
cd "/absolute/path/to/repo-root"
git add file1 file2
git commit -F - <<'EOF'
要約行

本文: なぜこの変更をしたか、補足事項など
EOF
```

**Co-Authored-By付きの例（Claude Code。Antigravity では `<noreply@google.com>`）:**
```bash
#!/bin/bash
set -e
cd "/absolute/path/to/repo-root"
git add file1 file2
git commit -F - <<'EOF'
要約行

Co-Authored-By: <モデル名> <noreply@anthropic.com>
EOF
```

**複数行 + Co-Authored-By付きの例（Claude Code。Antigravity では `<noreply@google.com>`）:**
```bash
#!/bin/bash
set -e
cd "/absolute/path/to/repo-root"
git add file1 file2
git commit -F - <<'EOF'
要約行

本文: なぜこの変更をしたか、補足事項など

Co-Authored-By: <モデル名> <noreply@anthropic.com>
EOF
```

シェルスクリプト内ではheredoc（`<<'EOF'`）が使えるため、`git commit -F -` でstdinからメッセージを読み取る形式にする。`-m` 連結より見やすく、改行や空行の制御も自然にできる。1行メッセージの場合のみ `-m` を使う。

#### push の同梱

コミット後の `!git push` 手打ちを不要にするため、**リモート（origin）が存在するリポジトリでは、スクリプト末尾に push を既定で含める**。

- 現在ブランチに upstream が未設定なら `git push -u origin <branch>`、設定済みなら `git push`
- 複数コミットに分割する場合は**最後のスクリプトにのみ** push を付ける（途中で失敗したら push されないように）
- 含めないケース: ユーザーが push 不要と明示した場合／リモートが無い場合／detached HEAD
- 手順1のコマンドに `git remote` を足すと1往復で判定できる。upstream の有無は `git status --porcelain=v1 --branch` の先頭行（`## branch...origin/branch` なら設定済み）で分かる
- スクリプト表示時に「push まで実行します」と一言添える

#### prepare-commit-msg hookへの対応

`lefthook.yml` や `.husky/prepare-commit-msg` 等の設定を確認し、`prepare-commit-msg` hookがコミットメッセージにプレフィックス（例: `feat(TICKET-123): `）を自動付与するか調べる。自動付与される場合、スクリプト内のコミットメッセージにはプレフィックスを含めず、本文のみを記述する。

例えば、ブランチ名 `feat/TICKET-456_add_feature` から hookが `feat(TICKET-456): ` を自動付与する場合:
- **正しい**: `git commit -m "ユーザー一覧にフィルタ機能を追加"`
- **誤り**: `git commit -m "fix(TICKET-456): ユーザー一覧にフィルタ機能を追加"` → `feat(TICKET-456): fix(TICKET-456): ...` と重複する

#### その他のルール

- **コミットメッセージは直近のコミットのスタイルに合わせる**（日本語/英語、prefixの有無など）
- **複数コミットの場合は番号付きで順序を明示する**
- **コマンド以外の説明は最小限にする** — 何をコミットするかの1行説明のみ
- **.env、credentials等の機密ファイルが含まれている場合は警告する**

#### 複数コミットの場合

複数コミットに分割する場合は、各コミットを別々の子スクリプトとして書き出す（`/tmp/commit-draft-<DRAFT_ID>-1.sh`, `/tmp/commit-draft-<DRAFT_ID>-2.sh`, ...。同じ `DRAFT_ID` を共有し、末尾の連番で順序を示す）。

さらに、子スクリプトを順に連続実行する**親スクリプト** `/tmp/commit-draft-<DRAFT_ID>.sh` を書き出す。`!` コマンドを何度も打たずに1回で全コミット（＋最後の push）まで済ませるため。親のファイル名は1コミット時と同じ形にしておくと、提示する実行コマンドが常に1本で済む。

```bash
#!/bin/bash
set -e
bash /tmp/commit-draft-<DRAFT_ID>-1.sh
bash /tmp/commit-draft-<DRAFT_ID>-2.sh
```

- `set -e` により途中のコミットが失敗したら後続（と最後の push）は実行されない。失敗したら原因を直し、残りの子スクリプトを個別に実行すればよい
- 子スクリプトのパスは絶対パスで書く（実行時のカレントディレクトリに依存させない）
- 表示は「親スクリプト → 各子スクリプト」の順に中身を見せ、実行コマンドは親の1本（`! bash /tmp/commit-draft-<DRAFT_ID>.sh`）を提示する。子を個別実行するコマンドは、失敗時のやり直し用として補足に留める

### 6. 変更がない場合

`git status` でコミット対象がなければ「未コミットの変更はありません」とだけ伝える。

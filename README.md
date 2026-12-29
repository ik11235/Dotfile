dotfile
==================================

[![shellscript-syntax-check](https://github.com/ik11235/Dotfile/workflows/shellscript-syntax-check/badge.svg)](https://github.com/ik11235/Dotfile/actions?query=workflow%3Ashellscript-syntax-check)
[![actionlint](https://github.com/ik11235/Dotfile/workflows/actionlint/badge.svg)](https://github.com/ik11235/Dotfile/actions?query=workflow%3Aactionlint)
[![yamllint](https://github.com/ik11235/Dotfile/workflows/yamllint/badge.svg)](https://github.com/ik11235/Dotfile/actions?query=workflow%3Ayamllint)

個人用 dotfile リポジトリ。macOS をメインターゲットとし、Linux は一部サブセットのみ対応。

# 対応 OS

- **macOS**: 全スクリプト (`.link_dir_and_file.sh` / `.copy_template.sh` / `.software-install.sh` / `.default-shell-change.sh` / `.mac-init.sh` / `.powerline-fonts-install.sh`) が動作する
- **Linux**: `.mac-init.sh` / `.powerline-fonts-install.sh` は macOS 専用のため実行時に警告表示でスキップ、`.software-install.sh` の Linux 分岐は未実装。シェル / エディタ等の設定ファイル本体 (zsh, fish, mise, direnv, Emacs, Git 等) は利用可能

# 管理対象

- シェル: zsh / fish (起動は zsh、対話 TTY では `exec fish` する。IDE 統合ターミナル等は zsh のまま)
- バージョンマネージャ: mise (旧 asdf / `tool-versions` は撤去済み、mise の global config は `DOT_LINK_TARGET/config/mise/config.toml`)
- エディタ: Emacs (パッケージ一覧は `DOT_LINK_TARGET/emacs.d/init.el` の `installing-package-list` を参照)、Zed (`~/.config/zed/settings.json`、アプリは Brewfile の cask `zed`)
- ターミナル: Rex (`~/.config/rex/init.lua`。アプリは Brewfile の cask `rex-app`、`brew upgrade` 時に `rex-server` 停止で巻き込まれるため `pin: true` とし更新は Rex 内蔵の Sparkle に任せる)。SSH 先のセッション保持は zmx（mise で導入。無いホストは tmux にフォールバック）。接続先で `zshrc_{mac,linux}_private` から `remote_session_auto_attach` を呼ぶと、SSH ログイン時に自動アタッチする
- Git / GitHub CLI: `~/.config/git/config`, `~/.config/gh/config.yml`
- AI エージェント共通の指示: `~/.agents/AGENTS.md`。Claude Code の `~/.claude/CLAUDE.md`、Codex の `~/.codex/AGENTS.md`、Antigravity の `~/.gemini/AGENTS.md` はすべてこのファイルへのリンク。ツール固有の記述はここに書かず、Claude Code なら `~/.claude/rules/` に置く（例: RTK の説明 `rules/rtk.md`。user-level rule として全プロジェクトで読み込まれる）
- Claude Code: `~/.claude/` 以下 (`CLAUDE.md` / `rules` / `settings.json` / `agents` / `skills` / `statusline-command.sh`)
- Codex: `~/.codex/` 以下。共有設定は `config.template.toml`、実際の `config.toml` と実行時状態はマシンごとに管理する。`config.toml` は、なければ `init.sh` がテンプレートから作る（[テンプレートのコピー](#テンプレートのコピー)）
- Antigravity CLI (`agy`): `~/.gemini/` 以下。Gemini CLI・Antigravity の認証や履歴と同居するため、`.gitignore` で管理対象（`AGENTS.md` / `config/skills` / `config/hooks.json` / `config/agents/*.md` / `config/rules/rtk.md` / `antigravity-cli/statusline-command.sh` / `antigravity-cli/settings.template.json`）だけを列挙し、それ以外の実行時状態はマシンごとに管理する
  - 共有設定（タイトル表示の `title` とステータスラインの `statusLine`）は `antigravity-cli/settings.template.json`。agy が読むのは同じディレクトリの `settings.json` で、なければ `init.sh` がテンプレートから作る。すでにあるマシンでは、この2つのキーを手で反映する。`settings.json` は信頼したフォルダの絶対パスや許可ルールを含むため、マシンごとに管理する
  - カスタム subagents は Claude Code（`~/.claude/agents/*.md`）を正本とし、`~/.bin/agent-config-sync sync` で Antigravity 形式（`~/.gemini/config/agents/*.md`）を生成する。`SessionStart` フック（`check-agent-config-sync.sh`）で双方の差分を自動検知する
- 共通 AI フック: `~/.agents/hooks/`。Claude Code（`~/.claude/settings.json`）と Antigravity（`~/.gemini/config/hooks.json`）の両方から呼び出し、stdin の JSON 形式（`hookEventName` の有無）で出力を切り替える
- 共通 AI スキル: `~/.agents/skills/`。Claude Code の `~/.claude/skills` と Antigravity の `~/.gemini/config/skills` はこのディレクトリへのリンクで、Codex と同じスキル実体を参照する
  - 外部スキルは `npx skills add <repo> -g -s <name> -a claude-code -a codex -y` で追加し、スキル本体と `~/.agents/.skill-lock.json` をコミットする（ロックに載っているものが `skills` CLI 管理の外部スキル）
  - 更新は `npx skills update -g` → `git diff` で中身（特に `scripts/`）を確認してからコミットする
  - 毎週月曜に GitHub Actions（`.github/workflows/skills-update.yml`）が同じ更新を実行し、差分があれば PR を作る。手動実行は `gh workflow run skills-update.yml`
  - 上流のスキルディレクトリに LICENSE が含まれない外部スキル（`grilling` / `grill-me`）は、ルートの `THIRD_PARTY_LICENSES.md` に出典と著作権表示・許諾文を記載する（スキルディレクトリ内は更新で上書きされるため）
  - 外部スキルを追加したら、ルートの `.gitattributes` に `DOT_LINK_TARGET/agents/skills/<name>/** linguist-vendored` を追記し、GitHub の言語統計から除外する。外部の elisp などほかの取り込み物も同様に扱う
  - `rex` スキルと `~/.claude/settings.json` の SessionStart フック（`rex __internal session-start …`）は `rex skill setup` が生成したもの。`skills` CLI の管理外（ロックに載らず週次更新の対象外）で、削除は `rex skill remove`。スキル本体は Rex CLI のガイドを呼ぶだけの stub なので Rex の更新に追従不要。Rex が無い環境ではフックは何もせず終わる。別マシンで `rex skill setup` を再実行したらフックが重複していないか diff を確認する
- その他: `.editorconfig`, direnv, Brewfile (macOS)

# mise による dotfile 管理（移行中）

`mise.toml`（リポジトリ直下）が、何をどこへ、どの方式で置くかの一覧（mise 2026.12.21 以上）。`~/.agents` はディレクトリごとリンクし、ほかのディレクトリ（`~/.claude` や `~/.config` など）は実ディレクトリにして git 管理のファイルだけをリンクするため、実行時データがリポジトリに入らない。`init.sh` は次の段階まで従来のリンクスクリプトを使う。

```shell
cd ~/ghq/github.com/ik11235/Dotfile
mise trust      # checkout ごとに1回だけ必要
mise dot status # 差分の確認
mise dot apply  # 反映
```

## マシンごとのファイル

次のファイルは git 管理の対象外。

- `mise.local.toml` / `mise.<env>.local.toml` — そのマシンだけの mise の指定
- `.miserc.local.toml` — そのマシンで使う mise の environment の指定
- `Brewfile.local` — そのマシンだけの Homebrew パッケージ（`brew bundle --file=Brewfile.local` で入れる）

## ディレクトリリンクからの移行

従来の方式で `~/.<name>` がリポジトリへのディレクトリリンクになっているマシンでは、`mise dot apply` はエラーで止まる。該当するツール（Claude Code / Codex / agy）を終了し、通常のターミナルから1ディレクトリずつ移行する。

```shell
/bin/bash .migrate-to-mise.sh codex
```

リンクを外して中身を `~/.<name>` へ移し、git 管理のファイルをリポジトリに戻して、ファイル単位のリンクを張る。途中で止まった場合は同じコマンドを再実行する。対象のディレクトリに未コミットの変更があると実行しない。置き換えられたファイルは mise が `~/.local/state/mise/dotfiles-backups/` に残す。

# インストール

推奨: `ghq` 経由で `~/ghq/github.com/ik11235/Dotfile` に配置する。

```shell
ghq get https://github.com/ik11235/Dotfile.git
~/ghq/github.com/ik11235/Dotfile/init.sh
```

`ghq` を使わない場合でも、相対パスの混乱を避けるため `~/ghq/github.com/ik11235/Dotfile` に clone することを推奨する。

```shell
git clone https://github.com/ik11235/Dotfile.git ~/ghq/github.com/ik11235/Dotfile
~/ghq/github.com/ik11235/Dotfile/init.sh
```

# ディレクトリ構成

- `DOT_LINK_TARGET/**` — 先頭 `.` 付きで `$HOME` 直下にシンボリックリンクを張る対象 (例: `DOT_LINK_TARGET/zshrc` → `~/.zshrc`)
- `LINK_TARGET/**` — そのままの名前で `$HOME` 直下にシンボリックリンクを張る対象 (例: `LINK_TARGET/foo` → `~/foo`。現在は `.gitkeep` のみで空。Brewfile は `DOT_LINK_TARGET/Brewfile` → `~/.Brewfile` で `brew bundle --global` が読む)
- `init.sh` — 上記のリンクを張り、テンプレートから設定ファイルを作り、必要に応じてソフトウェアをインストールするエントリポイント

## リンクの仕様

`DOT_LINK_TARGET` / `LINK_TARGET` の **トップレベル** のファイル・ディレクトリのみをリンク対象とする。サブディレクトリはリンクせず、既に同名のファイル・ディレクトリ・リンクが `$HOME` に存在する場合は `<path>: already exists, skip.` と表示してスキップする。

## テンプレートのコピー

`DOT_LINK_TARGET` / `LINK_TARGET` の中で Git 管理しているテンプレートを、ファイル名から `.template` を除いた名前で同じディレクトリにコピーする (例: `config.template.toml` → `config.toml`、`local.template` → `local`)。コピー先の権限は 600 にする。

コピー先に同名のファイル・ディレクトリ・リンクがあれば上書きせず、`<path>: already exists, skip.` と表示してスキップする。そのため、設定ファイルがすでにあるマシンでは、テンプレートの変更を手で反映する。

テンプレートを追加するときは、コピー先を `.gitignore` の対象にする。

## init.sh が呼ぶサブスクリプト

各サブスクリプトは実行開始時に `[*] running <name>` をログ出力する。

| スクリプト | 内容 | OS |
| --- | --- | --- |
| `.link_dir_and_file.sh` | `DOT_LINK_TARGET` / `LINK_TARGET` のシンボリックリンク作成 | 共通 |
| `.copy_template.sh` | Git 管理しているテンプレートから設定ファイルを作成 (既存のファイルは上書きしない) | 共通 |
| `.software-install.sh` | Brewfile からの一括インストール (macOS のみ) | 共通呼び出し、処理は macOS のみ |
| `.default-shell-change.sh` | zsh をログインシェルに設定 | 共通 |
| `.mac-init.sh` | macOS 固有の `defaults write` 等 | macOS のみ (`init.sh` 側で uname 判定) |
| `.powerline-fonts-install.sh` | Powerline fonts のインストール (UDEV Gothic は Brewfile の cask `font-udev-gothic-nf` で導入) | macOS のみ (スクリプト冒頭で uname 判定) |

# CI

- `shellscript-syntax-check` — `bash -n` / `zsh -n` / `fish -n` / `shellcheck` で dotfile 内のシェルを検証
- `actionlint` — GitHub Actions workflow 自体を lint
- `mise-dotfiles` — `.github/scripts/test-mise-dotfiles.sh` を Linux と macOS で実行し、`mise.toml` と移行スクリプトの振る舞いを検証する（手元でも同じスクリプトを実行できる）
- `yamllint` — workflow、`dependabot.yml`、`DOT_LINK_TARGET/config/gh/config.yml`、`DOT_LINK_TARGET/config/gh-dash/config.yml` を lint (`.yamllint.yml` でルール設定)

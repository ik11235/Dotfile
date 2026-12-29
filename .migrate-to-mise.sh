#!/bin/bash
set -euo pipefail

repo=$(cd "$(dirname "$0")" && pwd -P)

die() {
  echo "[!] $*" >&2
  exit 1
}

mise_without_guard() {
  MISE_NO_HOOKS=1 mise -C "$repo" "$@"
}

mount_point() {
  df -P "$1" | awk 'NR == 2 { print $NF }'
}

check_not_running() {
  local process=$1 status=0
  # macOS の pgrep は -a がないと祖先プロセス（このスクリプトを起動した codex など）を除外する
  pgrep -a -x "$process" >/dev/null || status=$?
  case "$status" in
    0) die "${process} が実行中です。終了してから実行してください" ;;
    1) ;;
    *) die "pgrep に失敗したため ${process} の実行状況を確認できません" ;;
  esac
}

needs_move() {
  local src=$1 link=$2
  # リンクがないのは、前回の実行が rm と mv の間で中断した状態
  [ -d "$src" ] && { [ -L "$link" ] || [ ! -e "$link" ]; }
}

preflight() {
  local name=$1 src link tracked changes
  case "$name" in
    "" | .* | */*) die "不正な名前です: '${name}'" ;;
    agents) die "agents はディレクトリごとのリンクのまま使うため、移行しません" ;;
  esac
  src="$repo/DOT_LINK_TARGET/$name"
  link="$HOME/.$name"

  tracked=$(git -C "$repo" ls-files -- "DOT_LINK_TARGET/$name/")
  [ -n "$tracked" ] || die "DOT_LINK_TARGET/${name} は git 管理のディレクトリではありません"

  if [ -L "$link" ]; then
    [ "$link" -ef "$src" ] || die "${link} は ${src} 以外を指すリンクです"
  elif [ -e "$link" ] && [ ! -d "$link" ]; then
    die "${link} はディレクトリではありません"
  fi

  if needs_move "$src" "$link"; then
    changes=$(git -C "$repo" status --porcelain --untracked-files=normal -- "DOT_LINK_TARGET/$name")
    [ -z "$changes" ] || die "DOT_LINK_TARGET/${name} に未コミットの変更があります:
${changes}"
    # ファイルシステムをまたぐ mv はコピーになり、中断すると実行時データが両側に分かれる
    [ "$(mount_point "$src")" = "$(mount_point "$HOME")" ] \
      || die "${src} と ${HOME} が別のファイルシステムにあるため移行できません"
  fi

  case "$name" in
    claude)
      [ -z "${CLAUDECODE:-}" ] || die "Claude Code の中からは claude を移行できません。通常のターミナルで実行してください"
      check_not_running claude
      ;;
    codex) check_not_running codex ;;
    gemini) check_not_running agy ;;
  esac

  mise_without_guard dot status "$link" >/dev/null \
    || die "mise が ${repo}/mise.toml を扱えません。未 trust なら 'mise trust ${repo}/mise.toml' を実行してください"
}

migrate() {
  local name=$1 src link leftovers
  src="$repo/DOT_LINK_TARGET/$name"
  link="$HOME/.$name"
  echo "[*] ${link} を移行します"

  if needs_move "$src" "$link"; then
    if [ -L "$link" ]; then
      rm "$link"
    fi
    mv "$src" "$link"
  fi

  if [ -n "$(git -C "$repo" ls-files --deleted -- "DOT_LINK_TARGET/$name")" ]; then
    git -C "$repo" ls-files -z --deleted -- "DOT_LINK_TARGET/$name" \
      | git -C "$repo" --literal-pathspecs restore --pathspec-from-file=- --pathspec-file-nul
  fi

  # 移動した追跡ファイルの実体をリンクに置き換える（置き換え前の実体は mise がバックアップする）
  mise_without_guard dot apply --force --yes "$link"
  mise_without_guard dot status --missing "$link" || die "${link} に未適用の項目が残っています"

  leftovers=$(git -C "$repo" status --porcelain --ignored -- "DOT_LINK_TARGET/$name")
  if [ -n "$leftovers" ]; then
    echo "[!] リポジトリ側に追跡外のファイルが残っています。実行時データなら ${link} へ移してください:" >&2
    echo "$leftovers" >&2
  fi
}

[ "$#" -gt 0 ] || die "使い方: $0 <name>..."
command -v mise >/dev/null || die "mise が見つかりません"

for name in "$@"; do
  preflight "$name"
done
for name in "$@"; do
  migrate "$name"
done

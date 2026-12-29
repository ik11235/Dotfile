#!/bin/bash
# shellcheck disable=SC2012
set -euo pipefail

src=$(cd "$(dirname "$0")/../.." && pwd -P)
command -v mise >/dev/null || { echo "mise が見つかりません" >&2; exit 1; }

tmp=$(mktemp -d "${TMPDIR:-/tmp}/mise-dotfiles-test.XXXXXX")
tmp=$(cd "$tmp" && pwd -P)
mkdir "$tmp/tmp" "$tmp/template" "$tmp/elsewhere"

fail() {
  echo "NG: $*" >&2
  if [ -f "$tmp/out" ]; then
    echo "--- 直前のコマンドの出力" >&2
    cat "$tmp/out" >&2
  fi
  echo "tmp: $tmp" >&2
  exit 1
}

ok() {
  echo "ok: $*"
}

copy_working_tree() {
  cd "$src"
  git ls-files -z --cached --others --exclude-standard | while IFS= read -r -d '' f; do
    if [ -e "$f" ] || [ -L "$f" ]; then
      printf '%s\0' "$f"
    fi
  done | tar --null -T - -cf -
}

copy_working_tree | tar -xf - -C "$tmp/template"
(
  export HOME="$tmp/elsewhere" XDG_CONFIG_HOME="$tmp/elsewhere" GIT_CONFIG_NOSYSTEM=1
  unset GIT_CONFIG_GLOBAL
  git -C "$tmp/template" init -q
  git -C "$tmp/template" add -A -f
  git -C "$tmp/template" -c user.name=test -c user.email=test@example.com commit -qm test
)

in_env() {
  env -i HOME="$H" XDG_CONFIG_HOME="$H/.config" PATH="$PATH" TMPDIR="$tmp/tmp" \
    MISE_DATA_DIR="$E/mise-data" MISE_STATE_DIR="$E/mise-state" MISE_CACHE_DIR="$E/mise-cache" \
    MISE_OFFLINE=1 "$@"
}

new_env() {
  E="$tmp/$1"
  H="$E/home"
  R="$E/repo"
  mkdir -p "$H"
  cp -Rp "$tmp/template" "$R"
}

trust() {
  run_ok mise trust "$R/mise.toml"
}

run_ok() {
  in_env "$@" >"$tmp/out" 2>&1 || fail "失敗しました: $*"
}

run_ng() {
  if in_env "$@" >"$tmp/out" 2>&1; then
    fail "成功してはいけません: $*"
  fi
}

apply() {
  run_ok mise -C "$R" dot apply --yes
}

snapshot() {
  {
    find "$H" "$R/DOT_LINK_TARGET" -type d
    find "$H" "$R/DOT_LINK_TARGET" -type f -exec cksum {} +
    # shellcheck disable=SC2016
    find "$H" "$R/DOT_LINK_TARGET" -type l -exec bash -c 'for f; do echo "$f -> $(readlink "$f")"; done' _ {} +
  } | sort
}

assert_unchanged() {
  [ "$(snapshot)" = "$1" ] || fail "$2: 状態が変わりました"
}

repo_changes() {
  git -C "$R" status --porcelain
}

same_unresolvable_link() {
  [ -L "$2" ] && [ ! -e "$2" ] && [ "$(readlink "$1")" = "$(readlink "$2")" ]
}

assert_deployed() {
  local f target count=0
  while IFS= read -r -d '' f; do
    case "$f" in
      DOT_LINK_TARGET/gnupg/.gitignore) continue ;;
    esac
    target="$H/.${f#DOT_LINK_TARGET/}"
    [ "$target" -ef "$R/$f" ] || same_unresolvable_link "$target" "$R/$f" \
      || fail "$target がリポジトリの $f ではありません"
    count=$((count + 1))
  done < <(git -C "$R" ls-files -z -- DOT_LINK_TARGET)
  [ "$count" -gt 0 ] || fail "確認対象がありません"
}

assert_mode() {
  [ "$(ls -ld "$2" | cut -c1-10)" = "$1" ] || fail "$2 の権限が $1 ではありません"
}

link_like_init_sh() {
  local entry
  for entry in "$R"/DOT_LINK_TARGET/*; do
    ln -s "$entry" "$H/.$(basename "$entry")"
  done
}

new_env empty
trust
apply
assert_deployed
run_ok mise -C "$R" dot status --missing
before=$(snapshot)
apply
assert_unchanged "$before" "2回目の apply"
[ -z "$(repo_changes)" ] || fail "apply でリポジトリに差分ができました"
ok "空の HOME に apply でき、2回目は何も変えない"

assert_mode drwx------ "$H/.gnupg"
echo key > "$H/.gnupg/secret"
[ ! -e "$R/DOT_LINK_TARGET/gnupg/secret" ] || fail ".gnupg の鍵がリポジトリ側に書かれました"
ok ".gnupg は 700 の実ディレクトリで、鍵はリポジトリに入らない"

for file in "$H/.codex/config.toml" "$H/.gemini/antigravity-cli/settings.json"; do
  assert_mode -rw------- "$file"
  echo "# user edit" >> "$file"
  apply
  grep -q '^# user edit$' "$file" || fail "$file の手元の変更が失われました"
done
ok "テンプレート由来の設定は 600 で、手元の変更は再 apply で残る"

new_env linked
trust
link_like_init_sh
rm "$H/.gnupg"
mkdir "$H/.gnupg"
echo auth > "$H/.codex/auth.json"
echo mine > "$H/.codex/config.toml"
mkdir -p "$H/.claude/projects"
echo log > "$H/.claude/projects/session"
apply
assert_deployed
[ "$(cat "$H/.codex/auth.json" "$H/.codex/config.toml" "$H/.claude/projects/session")" = "auth
mine
log" ] || fail "実行時データか手元の設定が変わりました"
ok "init.sh でリンク済みの HOME では、実行時データと手元の設定を変えない"

cp "$H/.claude/settings.json" "$tmp/new-settings"
echo >> "$tmp/new-settings"
mv "$tmp/new-settings" "$H/.claude/settings.json"
[ "$(repo_changes)" = " M DOT_LINK_TARGET/claude/settings.json" ] \
  || fail "作り直して保存した設定が git diff に出ません: $(repo_changes)"
git -C "$R" restore .
ok "アプリがファイルを作り直して保存しても git diff に出る"

mkdir -p "$H/.config/newapp" "$H/.claude/new-state"
echo token > "$H/.config/newapp/token"
echo token > "$H/.claude/new-state/token"
echo token > "$H/.claude/new-token.json"
[ -z "$(repo_changes)" ] || fail "許可していないファイルが commit 対象になります: $(repo_changes)"
echo new > "$H/.config/fish/conf.d/new.fish"
echo new > "$H/.claude/agents/new.md"
[ "$(repo_changes | wc -l | tr -d ' ')" = 2 ] || fail "管理対象に足したファイルが見えません: $(repo_changes)"
ok "未知のアプリのファイルは無視し、管理対象に足したファイルは git status に出る"

new_env conflict
trust
mkdir "$H/.gnupg"
echo mine > "$H/.gnupg/gpg-agent.conf"
run_ng mise -C "$R" dot apply --yes
[ "$(cat "$H/.gnupg/gpg-agent.conf")" = mine ] || fail "既存の実ファイルが上書きされました"
ok "リンク先に別の実ファイルがあれば、apply は上書きせずに失敗する"

new_env gnupg-linked
trust
link_like_init_sh
before=$(snapshot)
run_ng mise -C "$R" dot apply --yes --force
grep -q 'gnupg がリンクになっています' "$tmp/out" || fail "想定と違う理由で失敗しました"
assert_unchanged "$before" ".gnupg がリンクのときの apply"
ok ".gnupg がリンクのままなら、apply は何も変えずに失敗する"

echo "すべて成功しました。tmp: $tmp"

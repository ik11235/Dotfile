#!/bin/bash
# shellcheck disable=SC2012
set -euo pipefail

src=$(cd "$(dirname "$0")/../.." && pwd -P)
command -v mise >/dev/null || { echo "mise が見つかりません" >&2; exit 1; }

tmp=$(mktemp -d "${TMPDIR:-/tmp}/mise-dotfiles-test.XXXXXX")
tmp=$(cd "$tmp" && pwd -P)
mkdir "$tmp/stub" "$tmp/tmp" "$tmp/template" "$tmp/elsewhere"

cat > "$tmp/stub/pgrep" <<'STUB'
#!/bin/bash
for last; do :; done
[ "$last" = "${STUB_RUNNING:-}" ]
STUB
chmod +x "$tmp/stub/pgrep"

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

names=""
for d in "$tmp/template"/DOT_LINK_TARGET/*/; do
  name=$(basename "$d")
  [ "$name" = agents ] || names="$names $name"
done

in_env() {
  env -i HOME="$H" XDG_CONFIG_HOME="$H/.config" PATH="$tmp/stub:$PATH" TMPDIR="$tmp/tmp" \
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
  run_ok mise -C "$R" dot apply --yes "$@"
}

migrate() {
  run_ok /bin/bash "$R/.migrate-to-mise.sh" "$@"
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

assert_repo_clean() {
  local changes
  changes=$(git -C "$R" status --porcelain --ignored -- "$@")
  [ -z "$changes" ] || fail "リポジトリに変更や追跡外のファイルがあります:
$changes"
}

links_to_unresolvable_link() {
  [ -L "$2" ] && [ ! -e "$2" ] && [ "$(readlink "$1")" = "$2" ]
}

assert_deployed() {
  local f target count=0
  while IFS= read -r -d '' f; do
    case "${f##*/}" in
      .gitignore | *.template.*) continue ;;
    esac
    target="$H/.${f#DOT_LINK_TARGET/}"
    [ "$target" -ef "$R/$f" ] || links_to_unresolvable_link "$target" "$R/$f" \
      || fail "$target がリポジトリの $f を指していません"
    count=$((count + 1))
  done < <(git -C "$R" ls-files -z -- "DOT_LINK_TARGET/${1:-}")
  [ "$count" -gt 0 ] || fail "確認対象がありません: ${1:-全体}"
}

assert_regular_600() {
  [ -f "$1" ] && [ ! -L "$1" ] || fail "$1 は通常のファイルではありません"
  [ "$(ls -ld "$1" | cut -c1-10)" = "-rw-------" ] || fail "$1 の権限が 600 ではありません"
}

link_like_init_sh() {
  local entry
  for entry in "$R"/DOT_LINK_TARGET/*; do
    ln -s "$entry" "$H/.$(basename "$entry")"
  done
}

runtime_file() {
  case "$1" in
    bin) echo hub ;;
    claude) echo history.jsonl ;;
    codex) echo auth.json ;;
    config) echo gcloud/token ;;
    emacs.d) echo recentf ;;
    gemini) echo oauth_creds.json ;;
    gnupg) echo trustdb.gpg ;;
    zsh.d) echo zshrc_mac_private ;;
    *) fail "runtime_file に $1 の実行時データの例を追加してください" ;;
  esac
}

local_files() {
  runtime_file "$1"
  case "$1" in
    codex) echo config.toml ;;
    gemini) echo antigravity-cli/settings.json ;;
  esac
}

write_local_files() {
  local name=$1 file
  for file in $(local_files "$name"); do
    mkdir -p "$(dirname "$R/DOT_LINK_TARGET/$name/$file")"
    echo "local $name $file" > "$R/DOT_LINK_TARGET/$name/$file"
    git -C "$R" check-ignore -q "DOT_LINK_TARGET/$name/$file" || fail "$name/$file が ignore されていません"
  done
}

assert_migrated() {
  local name=$1 file
  [ -d "$H/.$name" ] && [ ! -L "$H/.$name" ] || fail "$H/.$name が実ディレクトリではありません"
  for file in $(local_files "$name"); do
    [ "$(cat "$H/.$name/$file")" = "local $name $file" ] || fail "$H/.$name/$file の内容が失われました"
    [ ! -L "$H/.$name/$file" ] || fail "$H/.$name/$file がリンクになりました"
    [ ! -e "$R/DOT_LINK_TARGET/$name/$file" ] || fail "$name/$file がリポジトリに残っています"
  done
  assert_repo_clean "DOT_LINK_TARGET/$name"
  assert_deployed "$name/"
}

new_env empty
trust
apply
assert_deployed
for name in $names; do
  [ -d "$H/.$name" ] && [ ! -L "$H/.$name" ] || fail "$H/.$name が実ディレクトリではありません"
done
run_ok mise -C "$R" dot status --missing
before=$(snapshot)
apply
assert_unchanged "$before" "2回目の apply"
ok "空の HOME に apply でき、2回目は何も変えない"

mkdir -p "$H/.config/gcloud" "$H/.config/newapp"
echo secret > "$H/.codex/auth.json"
echo secret > "$H/.config/gcloud/token"
echo state > "$H/.config/newapp/state"
assert_repo_clean
ok ".codex と .config の実行時ファイルはリポジトリに現れない"

[ "$(ls -ld "$H/.gnupg" | cut -c1-10)" = "drwx------" ] || fail "$H/.gnupg の権限が 700 ではありません"
ok ".gnupg は 700"

for file in "$H/.codex/config.toml" "$H/.gemini/antigravity-cli/settings.json"; do
  assert_regular_600 "$file"
  echo "# user edit" >> "$file"
  apply
  apply --force
  assert_regular_600 "$file"
  grep -q '^# user edit$' "$file" || fail "$file の手元の変更が失われました"
done
ok "テンプレート由来の設定は 600 の通常ファイルで、手元の変更は再 apply で残る"

new_env guard
trust
ln -s "$R/DOT_LINK_TARGET/codex" "$H/.codex"
write_local_files codex
before=$(snapshot)
run_ng mise -C "$R" dot apply --yes
grep -q '\.migrate-to-mise\.sh codex' "$tmp/out" || fail "移行スクリプトの案内がありません"
run_ng mise -C "$R" dot apply --yes --force
run_ng mise -C "$R" dot apply --yes "$H/.zshrc"
assert_unchanged "$before" "ガードで止まった apply"
ok "ディレクトリリンクが残っていると apply は何も変えずに失敗する"

new_env migrate
trust
link_like_init_sh
for name in $names; do
  write_local_files "$name"
done
for name in $names; do
  migrate "$name"
  assert_migrated "$name"
  before=$(snapshot)
  migrate "$name"
  assert_unchanged "$before" "$name の2回目の移行"
  ok "$name を移行でき、再実行は何も変えない"
done
apply
run_ok mise -C "$R" dot status --missing
assert_deployed
assert_repo_clean
ok "全ディレクトリの移行後に apply 全体が通る"

for name in codex config; do
  for stage in rm mv restore; do
    new_env "resume-$name-$stage"
    trust
    link_like_init_sh
    write_local_files "$name"
    rm "$H/.$name"
    if [ "$stage" != rm ]; then
      mv "$R/DOT_LINK_TARGET/$name" "$H/.$name"
    fi
    if [ "$stage" = restore ]; then
      git -C "$R" restore -- "DOT_LINK_TARGET/$name"
    fi
    migrate "$name"
    assert_migrated "$name"
    ok "$name: $stage の直後で中断しても再実行で収束する"
  done
done

refuses() {
  local message=$1 before
  shift
  before=$(snapshot)
  run_ng "$@"
  grep -q -- "$message" "$tmp/out" || fail "想定と違う理由で失敗しました（期待: $message）: $*"
  assert_unchanged "$before" "拒否: $*"
  ok "拒否する: $message ($*)"
}

new_env refuse
link_like_init_sh
for name in $names; do
  write_local_files "$name"
done
script="$R/.migrate-to-mise.sh"

refuses "trust" /bin/bash "$script" bin
trust

refuses "agents" /bin/bash "$script" agents
refuses "git 管理のディレクトリではありません" /bin/bash "$script" nosuch
refuses "git 管理のディレクトリではありません" /bin/bash "$script" zshrc
refuses "不正な名前" /bin/bash "$script" .
refuses "git 管理のディレクトリではありません" /bin/bash "$script" bin nosuch

echo "# dirty" >> "$R/DOT_LINK_TARGET/codex/config.template.toml"
refuses "未コミットの変更" /bin/bash "$script" codex
git -C "$R" restore -- DOT_LINK_TARGET/codex/config.template.toml

refuses "codex が実行中" env STUB_RUNNING=codex /bin/bash "$script" codex
refuses "claude が実行中" env STUB_RUNNING=claude /bin/bash "$script" claude
refuses "agy が実行中" env STUB_RUNNING=agy /bin/bash "$script" gemini
refuses "Claude Code の中" env CLAUDECODE=1 /bin/bash "$script" claude

rm "$H/.bin"
ln -s "$tmp/elsewhere" "$H/.bin"
refuses "以外を指すリンク" /bin/bash "$script" bin

echo "すべて成功しました。tmp: $tmp"

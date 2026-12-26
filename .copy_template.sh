#!/bin/bash
set -euo pipefail

echo "[*] running .copy_template.sh"

cd "$(dirname "$0")"

# Git 管理しているテンプレートを、ファイル名から .template を除いた名前で同じディレクトリにコピーする。
#   config.template.toml -> config.toml
#   local.template       -> local
# Git 管理外の skill などに含まれるファイルを拾わないよう、find ではなく git ls-files で探す
git ls-files -z -- DOT_LINK_TARGET LINK_TARGET | while IFS= read -r -d '' template; do
  name=${template##*/}
  case "$name" in
    ?*.template) dest_name=${name%.template} ;;
    ?*.template.*) dest_name=${name/.template./.} ;;
    *) continue ;;
  esac
  dest="${template%/*}/${dest_name}"

  # 手元の設定を上書きしない。-e だけだと壊れたシンボリックリンクを見落とすため -L も見る
  if [ -L "$dest" ] || [ -e "$dest" ]; then
    echo "${dest}: already exists, skip."
    continue
  fi
  # 認証情報や手元のパスが書き込まれうるため、所有者だけが読み書きできるようにする
  install -m 600 "$template" "$dest"
  echo "${dest}: created from ${name}"
done

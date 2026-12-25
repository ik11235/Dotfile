#!/usr/bin/env bash
# zenn-ai-digest のレポート（Markdown）を、同じディレクトリの PDF に変換する。
#
# usage: bash report_to_pdf.sh <レポートの絶対パス>
#
# 確認なしの実行を許可するのはこのスクリプトだけにする。変換ツールは引数・本文の先頭・標準入力・
# カレントディレクトリからも設定を読むため、レポート1件を既定の設定で変換する以外の使い方を、ここで断る。
set -euo pipefail
export LC_ALL=C

die() {
  echo "error: $1" >&2
  exit 2
}

[ "$#" -eq 1 ] || die "引数はレポートの絶対パス1つだけにしてください"
report=$1

case $report in
  *[[:cntrl:]]* | *[\'\"\`\\\$]*) die "パスに改行などの制御文字・引用符・バックスラッシュ・\$ は使えません" ;;
  /*) ;;
  *) die "絶対パスを渡してください" ;;
esac

dir=${report%/*}
name=${report##*/}
[[ $name =~ ^zenn-ai-digest-[0-9]{8}\.md$ ]] || die "ファイル名は zenn-ai-digest-YYYYMMDD.md にしてください"
[ -d "$dir" ] || die "ディレクトリがありません: $dir"
real_dir=$(cd -P -- "$dir" && pwd -P)
[ "$dir" = "$real_dir" ] || die "シンボリックリンクや .. を含まないパスを渡してください: $real_dir/$name"

pdf=${report%.md}.pdf
[ ! -L "$report" ] || die "シンボリックリンクは変換できません: $report"
[ ! -L "$pdf" ] && [ ! -d "$pdf" ] || die "出力先がシンボリックリンクかディレクトリです: $pdf"
[ -f "$report" ] || die "ファイルがありません: $report"

# 検査のあとで中身が変わらないよう、写しを検査して変換する。
# レポートのある場所の設定ファイルや node_modules も、これで読まれない
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cp -- "$report" "$work/$name"

# 先頭が見出しなら、本文の前に設定（front matter）は無い
[ "$(head -c 2 -- "$work/$name")" = "# " ] || die "レポートは「# 」の見出しで始めてください: $report"

# sanitize: 要約元の記事から写った HTML タグを、変換用のブラウザで動かさず、文字として出す。
# Markdown の画像（![](URL)）は取得される
cd /
npx md-to-pdf "$work/$name" --basedir "$work" --marked-options '{"sanitize":true}' </dev/null
[ -s "$work/${name%.md}.pdf" ] || die "PDF ができていません: $pdf"
mv -f -- "$work/${name%.md}.pdf" "$pdf"
echo "pdf: $pdf"

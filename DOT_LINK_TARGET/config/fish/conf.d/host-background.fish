# 別のマシンから操作しているときだけ端末の背景色をホストごとの色に変え、
# どのホストでコマンドを打っているか取り違えないようにする。手元のマシンでは既定色のまま。
#
# 「別のマシンから操作している」の判定 (プロンプトごと):
#   - ssh で入っている (SSH_CONNECTION がある)
#   - Rex のブロックで、このセッションを表示している Rex アプリが別マシンのもの
#     (アプリのクライアントラベル = 接続元のコンピュータ名 が、このマシンの名前と違う)
# 手元から ssh / mosh を起動したときも、接続先の色に先に変える (相手に dotfiles が無くても効く)。
# 背景色は OSC 11 で変え、OSC 111 で既定色に戻す。
status is-interactive; or return

# ホスト名ごとに色を固定したいときは "ホスト名=#RRGGBB" を足す。無いホストはホスト名から自動で選ぶ
set -q __host_bg_colors; or set -g __host_bg_colors
set -g __host_bg_palette '#3a0d0d' '#0d3a14' '#0d1a3a' '#2e0d3a' '#0d3333' '#3a2a0d' '#3a0d2a' '#2a330d'

# ホスト名 (ドメインは除く) から背景色を決める
function __host_bg_color -a host
    set host (string split -m1 . -- $host)[1]
    for pair in $__host_bg_colors
        set -l kv (string split -m1 = -- $pair)
        if test "$kv[1]" = "$host"
            echo $kv[2]
            return
        end
    end
    set -l sha (printf %s $host | shasum 2>/dev/null; or printf %s $host | sha1sum)
    set -l n (math 0x(string sub -l 8 -- $sha))
    echo $__host_bg_palette[(math "$n % "(count $__host_bg_palette)" + 1")]
end

set -g __host_bg_self_color (__host_bg_color (prompt_hostname))
if command -q scutil
    set -g __host_bg_machine_name (scutil --get ComputerName 2>/dev/null)
else
    set -g __host_bg_machine_name (hostname)
end
if set -q REX_BLOCK
    set -g __host_bg_rex_session (rex whoami --json 2>/dev/null | jq -r '.session_id // empty')
end

# このセッションを別マシンの Rex アプリが表示しているか
function __host_bg_viewed_from_elsewhere
    test -n "$__host_bg_rex_session"; or return 1
    rex client ls --json 2>/dev/null | jq -e --arg s $__host_bg_rex_session --arg me $__host_bg_machine_name '
        any(.clients[];
            .info.kind == "app" and .connection_state == "connected"
            and ((.session_ids // []) | index($s))
            and .info.label != null and .info.label != $me)' >/dev/null
end

function __host_bg_on_prompt --on-event fish_prompt
    if set -q SSH_CONNECTION; or __host_bg_viewed_from_elsewhere
        printf '\e]11;%s\a' $__host_bg_self_color
    else
        printf '\e]111\a'
    end
end

function __host_bg_on_preexec --on-event fish_preexec
    set -l words (string split -n ' ' -- $argv[1])
    contains -- "$words[1]" ssh mosh; or return
    # ssh_config の HostName を引いて、接続先のプロンプトが出す色と揃える (IP なら指定した名前を使う)
    set -l conf (ssh -G $words[2..] 2>/dev/null)
    set -l host (string replace -rf '^hostname ' '' -- $conf)
    if string match -qr '^[0-9.]+$|:' -- $host
        set host (string replace -rf '^host ' '' -- $conf)
    end
    test -n "$host"; or return
    printf '\e]11;%s\a' (__host_bg_color $host)
end

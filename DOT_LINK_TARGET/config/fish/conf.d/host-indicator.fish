# 別のマシンから操作しているときだけ、カーソルの色とプロンプト先頭のホスト名をホストごとの色で出す。
# どのホストでコマンドを打っているか取り違えないための目印。手元のマシンでは既定のまま。
#
# 「別のマシンから操作している」の判定 (プロンプトごと):
#   - ssh で入っている (SSH_CONNECTION がある)
#   - Rex のブロックで、このセッションを表示している Rex アプリが別マシンのもの
#     (アプリのクライアントラベル = 接続元のコンピュータ名 が、このマシンの名前と違う)
# 手元から ssh / mosh を起動したときも、接続先の色に先に変える (相手に dotfiles が無くても効く)。
# カーソル色は OSC 12 で変え、OSC 112 で既定色に戻す。
status is-interactive; or return

# ホスト名ごとに色を固定したいときは "ホスト名=#RRGGBB" を足す。無いホストはホスト名から自動で選ぶ
set -q __host_ind_colors; or set -g __host_ind_colors
set -g __host_ind_palette '#ff6b6b' '#69db7c' '#4dabf7' '#da77f2' '#3bc9db' '#ffa94d' '#f783ac' '#a9e34b'

# ホスト名 (ドメインは除く) から色を決める
function __host_ind_color -a host
    set host (string split -m1 . -- $host)[1]
    for pair in $__host_ind_colors
        set -l kv (string split -m1 = -- $pair)
        if test "$kv[1]" = "$host"
            echo $kv[2]
            return
        end
    end
    set -l sha (printf %s $host | shasum 2>/dev/null; or printf %s $host | sha1sum)
    set -l n (math 0x(string sub -l 8 -- $sha))
    echo $__host_ind_palette[(math "$n % "(count $__host_ind_palette)" + 1")]
end

set -g __host_ind_self (prompt_hostname)
set -g __host_ind_self_color (__host_ind_color $__host_ind_self)
if command -q scutil
    set -g __host_ind_machine_name (scutil --get ComputerName 2>/dev/null)
else
    set -g __host_ind_machine_name (hostname)
end
if set -q REX_BLOCK
    set -g __host_ind_rex_session (rex whoami --json 2>/dev/null | jq -r '.session_id // empty')
end

# このセッションを別マシンの Rex アプリが表示しているか
function __host_ind_viewed_from_elsewhere
    test -n "$__host_ind_rex_session"; or return 1
    rex client ls --json 2>/dev/null | jq -e --arg s $__host_ind_rex_session --arg me $__host_ind_machine_name '
        any(.clients[];
            .info.kind == "app" and .connection_state == "connected"
            and ((.session_ids // []) | index($s))
            and .info.label != null and .info.label != $me)' >/dev/null
end

function __host_ind_on_prompt --on-event fish_prompt
    if set -q SSH_CONNECTION; or __host_ind_viewed_from_elsewhere
        set -g __host_ind_label $__host_ind_self
        printf '\e]12;%s\a' $__host_ind_self_color
    else
        set -e __host_ind_label
        printf '\e]112\a'
    end
end

function __host_ind_on_preexec --on-event fish_preexec
    set -l words (string split -n ' ' -- $argv[1])
    contains -- "$words[1]" ssh mosh; or return
    # ssh_config の HostName を引いて、接続先のプロンプトが出す色と揃える (IP なら指定した名前を使う)
    set -l conf (ssh -G $words[2..] 2>/dev/null)
    set -l host (string replace -rf '^hostname ' '' -- $conf)
    if string match -qr '^[0-9.]+$|:' -- $host
        set host (string replace -rf '^host ' '' -- $conf)
    end
    test -n "$host"; or return
    printf '\e]12;%s\a' (__host_ind_color $host)
end

# プロンプトの先頭にホスト名をホストの色で出す。fish_prompt はプラグイン (bobthefish) 管理なので包む
if functions -q fish_prompt
    functions -c fish_prompt __host_ind_orig_fish_prompt
end
function fish_prompt
    if set -q __host_ind_label
        set_color -o $__host_ind_self_color
        echo -n "$__host_ind_label "
        set_color normal
    end
    functions -q __host_ind_orig_fish_prompt; and __host_ind_orig_fish_prompt $argv
end

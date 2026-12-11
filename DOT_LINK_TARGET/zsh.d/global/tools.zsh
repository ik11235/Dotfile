# 外部ツール連携（tmux、fuzzy finder等）

## SSH ログイン時にセッションへ自動アタッチする関数
### zshrc_*_private で呼び出すことを想定（mac では exec fish より前に呼ばれる）
### zmx があれば zmx、無ければ tmux を使う。引数はセッション名（既定: default）
### タブ・分割はローカルのターミナル（Rex 等）に任せ、リモートはセッション保持だけを担う
function remote_session_auto_attach () {
  # https://qiita.com/abcang/items/e427d9e4ff8d8e5f0c31
  if [[ -n "${REMOTEHOST}${SSH_CONNECTION}" && -z "$TMUX" && -z "$STY" && -z "$ZMX_SESSION" ]]; then
    local session="${1:-default}"
    # mac では mise activate より前に呼ばれるため、PATH に無ければ mise の install 先を引く
    local zmx_bin
    zmx_bin=$(command -v zmx || mise which zmx 2>/dev/null)

    function confirm {
      MSG=$1
        while :
        do
          echo -n "${MSG} [Y/n]: "
          read ans
          if [ -z "$ans" ]; then
            ans="y"
          fi
          case $ans in
            [yY]) return 0 ;;
            [nN]) return 1 ;;
          esac
        done
    }

    if [[ -n "$zmx_bin" ]]; then
      "$zmx_bin" list
      echo "zmx attach ${session}"
      "$zmx_bin" attach "$session"
    elif (( $+commands[tmux] )); then
      tmux new-session -A -s "$session"
    else
      return
    fi
    confirm "exit?" && exit
  fi
}

## 旧名。既存の zshrc_*_private からの呼び出し用
function tmux_auto_attach () {
  remote_session_auto_attach "$@"
}

# 有効なfuzzy finderを自動選択
## https://qiita.com/b4b4r07/items/9e1bbffb1be70b6ce033
AVAILABLE_FUZZY_FINDER_LIST="fzf:peco"
available-fuzzy-finder-find () {
    local x candidates
    candidates="$1:"
    while [ -n "$candidates" ]
    do
        x=${candidates%%:*}
        candidates=${candidates#*:}
        if type "$x" >/dev/null 2>&1; then
            echo "$x"
            return 0
        else
            continue
        fi
    done
    return 1
}

export AVAILABLE_FUZZY_FINDER=$(available-fuzzy-finder-find $AVAILABLE_FUZZY_FINDER_LIST)

# tmux使用時にホスト名から色指定
## https://memo.sugyan.com/entry/20120306/1331009647
if [ "$TMUX" != "" ]; then
    tmux set-option status-bg colour$(($(echo -n $(whoami)@$(hostname) | sum | cut -f1 -d' ') % 8 + 8)) | cat > /dev/null
fi

## https://x.com/suna_gaku/status/2035852481872429447
export CLAUDE_CODE_NEW_INIT=1

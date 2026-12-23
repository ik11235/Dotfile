function rex-done --description '直前のコマンドの成否を Rex に通知する（例: make build && make test; rex-done ビルド）'
    # Rex の Program Status Protocol (OSC 7501) を使う
    ## https://www.superlogical.com/rex/docs/build/program-status
    set -l code $status
    set -l state done
    # 制御文字が混ざると通知ごと破棄されるので空白に置き換える
    set -l msg (string join ' ' -- $argv | string replace -ra '[[:cntrl:]]+' ' ' | string sub -l 200)
    test -n "$msg"; or set msg (prompt_pwd)
    if test $code -ne 0
        set state error
        set msg "$msg (exit $code)"
    end

    # パイプやリダイレクトの中でも届くよう、標準出力ではなく端末へ直接書く
    printf '\e]7501;state=%s:app=rex-done:msg=%s\e\\' \
        $state (printf %s "$msg" | base64 | string join '') >/dev/tty
    return $code
end

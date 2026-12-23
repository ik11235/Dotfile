function osc-done --description '直前のコマンドの成否をターミナルに通知する（例: make build && make test; osc-done ビルド）'
    set -l code $status
    set -l state done
    set -l title 完了
    # 制御文字が混ざると通知ごと破棄されるので空白に置き換える
    set -l msg (string join ' ' -- $argv | string replace -ra '[[:cntrl:]]+' ' ' | string sub -l 200)
    test -n "$msg"; or set msg (prompt_pwd)
    if test $code -ne 0
        set state error
        set title 失敗
        set msg "$msg (exit $code)"
    end

    # 知らない OSC は無視されるので、対応状況を問い合わせずに送る
    # パイプやリダイレクトの中でも届くよう、標準出力ではなく端末へ直接書く
    begin
        # OSC 7501: 見ていないタブに成否の印を残す
        ## https://www.superlogical.com/rex/docs/build/program-status
        printf '\e]7501;state=%s:app=osc-done:msg=%s\e\\' \
            $state (printf %s "$msg" | base64 | string join '')

        # OSC 777: デスクトップ通知を出す。iTerm2 は非対応なので OSC 9 で代える
        if test "$TERM_PROGRAM" = iTerm.app
            printf '\e]9;%s: %s\e\\' $title "$msg"
        else
            printf '\e]777;notify;%s;%s\e\\' $title "$msg"
        end
    end >/dev/tty
    return $code
end

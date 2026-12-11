function __run_commandline_in_bash --description 'コマンドラインを bash -c で包んで実行する'
    # エージェントが出した POSIX 前提のコマンド（ヒアドキュメント、for/if 等）を貼ってそのまま実行するため。
    # 包んだ形でコマンドラインを置き換えてから実行するので、履歴には `bash -c '...'` が残り再実行できる
    set -l cmd (commandline | string collect)
    string length -q -- (string trim -- $cmd); or return
    commandline -r -- "bash -c "(string escape -- $cmd)
    commandline -f execute
end

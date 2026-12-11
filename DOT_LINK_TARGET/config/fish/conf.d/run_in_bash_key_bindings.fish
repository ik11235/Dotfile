# alt-x: 入力中のコマンドラインを bash で実行する（alt-s で sudo を付けるのと同じ要領）
bind alt-x __run_commandline_in_bash
if bind -M insert >/dev/null 2>/dev/null
    bind -M insert alt-x __run_commandline_in_bash
end

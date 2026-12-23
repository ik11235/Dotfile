-- Rex 設定
-- iTerm2 (Default / Powerlines プロファイル) の Keyboard Map から移行。
-- いずれも iTerm2 標準プリセット由来の「1 キー分のバイトを送る」割り当て。

-- ctrl+数字 で制御文字を送る (iTerm2 action 11)
rex.bind("ctrl+2", "pane.send_key", { key = "ctrl+space" })    -- 0x00
rex.bind("ctrl+3", "pane.send_key", { key = "esc" })           -- 0x1b
rex.bind("ctrl+4", "pane.send_key", { key = "ctrl+\\" })       -- 0x1c
rex.bind("ctrl+5", "pane.send_key", { key = "ctrl+]" })        -- 0x1d
rex.bind("ctrl+6", "pane.send_key", { key = "ctrl+shift+6" })  -- 0x1e
rex.bind("ctrl+7", "pane.send_key", { key = "ctrl+shift+-" })  -- 0x1f
rex.bind("ctrl+-", "pane.send_key", { key = "ctrl+shift+-" })  -- 0x1f
rex.bind("ctrl+8", "pane.send_key", { key = "backspace" })     -- 0x7f

-- alt+矢印 で ESC 付きの矢印を送る (iTerm2 action 11: 0x1b 0x1b 0x5b 0x41..0x44)
rex.bind("alt+up", "pane.send_key", { key = "alt+up" })
rex.bind("alt+down", "pane.send_key", { key = "alt+down" })
rex.bind("alt+right", "pane.send_key", { key = "alt+right" })
rex.bind("alt+left", "pane.send_key", { key = "alt+left" })

-- 公開しない設定は同じディレクトリの private.lua に置く。
-- 無い環境で require するとエラーで設定全体が無効になるため、あるときだけ読む
local private = io.open(package.path:match("^[^?]+") .. "private.lua")
if private then
  private:close()
  require("private")
end

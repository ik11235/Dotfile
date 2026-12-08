;;; early-init.el -*- lexical-binding: t -*-

;; Emacs.app 同梱の libgccjit は Darwin のカーネル番号から macOS の版を推定し、
;; Darwin 27 (macOS 27) で -mmacosx-version-min=18.0 を clang に渡して native-comp が失敗する。
;; 実際の macOS の版を明示して上書きする。
;; comp.el 読み込み前に setq しておく。非同期コンパイルのワーカーへは、
;; 変数が bound のときだけ値が渡されるため、with-eval-after-load では届かない。
;; "-Wl,-w" は comp.el の darwin での既定値。
(when (and (eq system-type 'darwin)
           (fboundp 'native-comp-available-p)
           (native-comp-available-p))
  (let ((version (string-trim (shell-command-to-string "sw_vers -productVersion"))))
    (when (string-match-p "\\`[0-9]+\\(\\.[0-9]+\\)*\\'" version)
      (defvar native-comp-driver-options)
      (setq native-comp-driver-options
            (list "-Wl,-w" (concat "-mmacosx-version-min=" version))))))

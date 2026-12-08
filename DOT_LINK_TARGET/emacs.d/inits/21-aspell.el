;;; -*- lexical-binding: t -*-
;日本語を含む文章に対するスペルチェック設定
(setq-default ispell-program-name "aspell")
(eval-after-load "ispell"
  '(add-to-list 'ispell-skip-region-alist '("[^\000-\377]+")))

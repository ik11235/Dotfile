---
name: zenn-ai-digest
description: Zennの生成AI関連の新着記事を収集・要約してMarkdown/PDFレポートを生成する。
when_to_use: |
  以下のいずれかに該当する場合に使用：
  - 「Zennの最新記事」「Zennダイジェスト」「Zennの記事まとめ」を求められた
  - 「今週のAI記事」「AI記事まとめ」「生成AIのトレンド」「AI関連ニュースのまとめ」を求められた
  - 直近N日間の生成AI/LLM/Claude/ChatGPT/Gemini関連の技術記事サーベイを求められた
user-invocable: true
argument-hint: "[対象日数 (省略時は7日間)]"
allowed-tools:
  # 変換ツール（npx md-to-pdf）は直接許可しない。引数と入力を検査するスクリプトだけを許可する
  - "Bash(bash ~/.claude/skills/zenn-ai-digest/scripts/report_to_pdf.sh *)"
---

# zenn-ai-digest — Zenn生成AI記事の収集・要約

Zennに投稿された生成AI関連の新着記事を収集し、一行要約リスト＋詳細要約＋総合分析レポートを生成してファイルに保存する。

## 手順

### 1. 期間の確認

指定があればその期間を使う。なければ直近7日間を対象にし、聞き返さずに進める。

### 2. 記事の収集

以下のトピックでZenn APIから最新記事を取得する。WebFetchツールを使い、**並列で**リクエストする。

**検索トピック一覧:**
- `ai`
- `chatgpt`
- `openai`
- `llm`
- `gpt`
- `claude`
- `gemini`
- `langchain`
- `rag`
- `生成ai`
- `stablediffusion`
- `copilot`

**APIエンドポイント:** トピックごとに次の2つを取り、結果を合わせる。
```
https://zenn.dev/api/articles?topicname={topic}&order=weekly
https://zenn.dev/api/articles?topicname={topic}&order=latest
```

1回の応答は48件までなので、`order=latest` だけでは投稿の多いトピックで期間のごく一部しか取れない（2026-12-22 の実測で、`ai` は約5時間分、`llm` は約9時間分、`claude` は約28時間分）。`order=weekly` は直近約1週間の人気記事を返すが、直近1日ほどの記事が入らないことがあるため、両方を使う。7日より長い期間を指定されたときは、この方法では網羅できないことをレポートに書く。

**レスポンス構造:**
```json
{
  "articles": [
    {
      "id": 12345,
      "title": "記事タイトル",
      "path": "/username/articles/slug",
      "published_at": "2026-03-15T10:00:00.000+09:00",
      "liked_count": 10,
      "article_type": "tech",
      "emoji": "🤖",
      "user": {
        "username": "username",
        "name": "表示名"
      }
    }
  ],
  "next_page": 2
}
```

**フィルタリング:**
- `published_at` を使って指定期間内の記事のみを抽出する
- 複数トピックで重複する記事は `id` で重複排除する
- `liked_count` の降順でソートして、注目度の高い記事を優先する

### 3. 記事の要約

収集した各記事について、WebFetchで記事本文を取得し要約する。

**記事URL:** `https://zenn.dev{path}`（pathはAPIレスポンスのpath フィールド）

WebFetchのpromptには以下を指定する:
```
この記事を以下の形式で要約してください:
- 一行要約（30文字以内）
- 詳細要約（3-5文のパラグラフ）
- 主要なキーワード・技術（カンマ区切り）
```

記事数が多い場合（15件超）は、`liked_count` 上位15件に絞って詳細要約を行い、残りは一行要約のみにする。

効率のため、WebFetchリクエストは可能な限り並列で実行する。

### 4. レポートの生成

以下の構成でMarkdownレポートを作成する:

```markdown
# Zenn 生成AI記事ダイジェスト

> 対象期間: YYYY/MM/DD 〜 YYYY/MM/DD
> 収集日: YYYY/MM/DD
> 対象記事数: N件（各トピックの週間人気と新着、それぞれ最大48件から抽出。全件ではない）

## サマリーリスト

| # | タイトル | 著者 | いいね | 一行要約 |
|---|---------|------|-------|---------|
| 1 | [タイトル](URL) | @username | 10 | 一行要約 |

## 詳細要約

### 1. 記事タイトル
- **URL:** https://zenn.dev/...
- **著者:** @username
- **公開日:** YYYY/MM/DD
- **いいね:** N
- **キーワード:** keyword1, keyword2

詳細要約テキスト（3-5文）

---

（各記事について繰り返し）

## 総合分析

### トレンド概要
この期間の生成AI記事全体から読み取れるトレンドや傾向を3-5文で分析する。

### 注目トピック
- **トピック1:** 説明
- **トピック2:** 説明

### 技術・ツール別の動向
記事で多く取り上げられている技術やツールの傾向をまとめる。
```

### 5. ファイルの保存

レポートを以下のパスに保存する:
```
{カレントディレクトリ}/zenn-ai-digest-YYYYMMDD.md
```

ファイル名の日付は収集日（実行日）を使う。ファイルは `# Zenn 生成AI記事ダイジェスト` の行から始め、その前に front matter や空行を置かない（PDF への変換で断られる）。

### 6. PDF版の生成

保存したMarkdownファイルをPDFに変換する。次のコマンドを、**このままの形で単独で**実行する（`~` は展開せずに書く）。

```bash
bash ~/.claude/skills/zenn-ai-digest/scripts/report_to_pdf.sh "{カレントディレクトリ}/zenn-ai-digest-YYYYMMDD.md"
```

- `&& ls ...` や `cd ... &&` をつなげたり、`~` を絶対パスに直したりしない。許可パターンに合わなくなり、自動実行では拒否されて失敗する
- 本文の HTML タグ（`<br>` など）は、文字のまま PDF に出る。レポートは Markdown の記法だけで書く
- スクリプトは、上の名前のレポート1件を既定の設定で変換する以外の使い方を断る。`error:` で断られたら、メッセージに従ってパスやファイルの先頭を直す。`npx md-to-pdf` を直接実行して避けない
- Bash のサンドボックスが有効な環境では、最初からサンドボックスの外で実行する。変換中のローカルポートの待ち受けと、npm のキャッシュへの書き込みが、サンドボックス内では拒否される

これにより同じディレクトリに `zenn-ai-digest-YYYYMMDD.pdf` が生成される。

変換に失敗した場合は、Markdownファイルは保存済みであることをユーザーに伝え、`npm install -g md-to-pdf` の実行を案内する。

### 7. 完了報告

保存後、以下をユーザーに報告する:
- Markdownファイルパス
- PDFファイルパス
- 収集した記事数

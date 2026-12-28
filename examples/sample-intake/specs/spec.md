<!-- TORA build -->

# 仕様目次

目的: 利用者が送信時に、送信した内容の長さを文字数で確認できるようにする。

対象範囲: 対象領域は文字数、有効パックは核です。

YAML正本から機械生成した仕様書です。確認と承認はこの生成物で行い、編集はYAML正本で行います。

![プロジェクト概要図](markdown/_project/assets/overview.svg)

## プロジェクト共通

| 分類 | ページ | 概要 |
|---|---|---|
| 概要 | [プロジェクト概要](markdown/_project/project.md) | 目的・対象範囲・要件・有効パックを集めたページ |
| 確認 | [確認ダイジェスト](markdown/_project/digest.md) | 承認待ち・未決事項・承認後に変わった項目・決まったこと・テスト到達を集めたページ |
| 変更 | [変更提案](markdown/_project/changes.md) | 変更提案1件の一覧と詳細 |
| 対応表 | [トレーサビリティ対応表](markdown/_project/matrix.md) | テスト到達と直接の参照を集めたページ |
| 図 | [繋がり図](markdown/_project/graph.md) | 項目と登録簿の繋がりと下流への経路を集めたページ |

## 要件　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [入力の長さを確認できる（REQ-COUNT-001）](markdown/items/REQ-COUNT-001.md) | 承認前 | 送信時に入力の文字数を表示する。 |

## 仕様　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [送信時の文字数（SPEC-COUNT-001）](markdown/items/SPEC-COUNT-001.md) | 承認前 | 入力の文字数をUnicodeコードポイントで数える。 |

## テスト　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [文字数表示の確認（TEST-COUNT-001）](markdown/items/TEST-COUNT-001.md) | 承認前 | 空文字と絵文字を含む入力で表示を確認する。 |

<details>
<summary>生成元の仕様リビジョン</summary>

d8084412f78b41edf43ff9be53b9bc6b491d2729fbf3ca3e04d58a1e1dc2395c

</details>

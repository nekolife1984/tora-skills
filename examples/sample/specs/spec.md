<!-- TORA build -->

# 仕様目次

目的: 利用者が入力した文章の長さを文字数で確認できるようにする。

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
| 登録簿 | [パラメータ](markdown/_project/registry-params.md) | パラメータの値と意味を集めたページ（1件） |
| 登録簿 | [用語集](markdown/_project/registry-glossary.md) | 用語の定義を集めたページ（1件） |

## 要件　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [文字数の表示（REQ-COUNT-001）](markdown/items/REQ-COUNT-001.md) | 承認前 | 入力の文字数を表示する。 |

## 仕様　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [文字数の計算（SPEC-COUNT-001）](markdown/items/SPEC-COUNT-001.md) | 承認前 | 送信時に入力の文字数を表示する。 |

## 決定記録　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [文字の数え方（DEC-COUNT-001）](markdown/items/DEC-COUNT-001.md) | 承認前 | 文字数の単位を決める。 |

## 方針　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [入力の扱い（POL-COUNT-001）](markdown/items/POL-COUNT-001.md) | 承認前 | 入力をそのまま数える。 |

## テスト　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [空文字と絵文字の確認（TEST-COUNT-001）](markdown/items/TEST-COUNT-001.md) | 承認前 | 文字数の表示を検証する。 |

<details>
<summary>生成元の仕様リビジョン</summary>

ff2cde7f8f85c82d152fc22f8000dcffba057ddb588a79d65b42dced7b568f5d

</details>

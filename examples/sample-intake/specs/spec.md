<!-- TORA build -->

# 仕様目次

目的: 利用者が送信時に、送信した内容の長さを文字数で確認できるようにする。

対象範囲: 対象領域は文字数、有効パックは核です。

> **次にすること**
>
> 変更「count」の承認依頼はまだ提示されていません。提示されたら[確認ダイジェスト](markdown/_project/digest.md)で差分と詳細を確認し、承認するか判断してください。

## この仕様書の規模

| 数えるもの | 件数 |
|---|---|
| 仕様項目（要件・仕様・画面・テストなど） | 3件 |
| 登録簿の登録件数（用語・設定値・通知などの一覧） | 0件 |
| 有効な機能パック（核） | 1件 |
| 変更のまとまり（承認・実装を進める単位） | 1件 |

## まず読むページ

- [確認ダイジェスト](markdown/_project/digest.md) — 承認待ちの変更、決まっていないこと、承認後に変わった項目、決まったこと、テストのつながり
- [プロジェクト概要](markdown/_project/project.md) — 目的・対象範囲・要件・有効な機能パック
- [変更提案](markdown/_project/changes.md) — 変更のまとまり1件の一覧と詳細

確認待ちの論点（0件・レビュー以前）　項目の確認待ち　レビュー以前0件・承認以降0件（登録数）

![プロジェクト概要図](markdown/_project/assets/overview.svg)

<details>
<summary>図と対応表（2件）</summary>

- [トレーサビリティ対応表](markdown/_project/matrix.md) — テストのつながりと直接の参照
- [繋がり図](markdown/_project/graph.md) — 項目と登録簿の繋がりと下流への経路

</details>

<details>
<summary>登録簿（登録件数の合計0件）</summary>

ありません。

</details>

## 仕様項目（3件）

全項目が「承認前」です。

<details>
<summary>要件（1件）</summary>

| 項目 | 概要 |
|---|---|
| [入力の長さを確認できる（REQ-COUNT-001）](markdown/items/REQ-COUNT-001.md) | 送信時に入力の文字数を表示する。 |

</details>

<details>
<summary>仕様（1件）</summary>

| 項目 | 概要 |
|---|---|
| [送信時の文字数（SPEC-COUNT-001）](markdown/items/SPEC-COUNT-001.md) | 入力の文字数をUnicodeコードポイントで数える。 |

</details>

<details>
<summary>テスト（1件）</summary>

| 項目 | 概要 |
|---|---|
| [文字数表示の確認（TEST-COUNT-001）](markdown/items/TEST-COUNT-001.md) | 空文字と絵文字を含む入力で表示を確認する。 |

</details>

---

YAML正本から機械生成した仕様書です。
確認と承認はこの生成物で行い、編集はYAML正本で行います。

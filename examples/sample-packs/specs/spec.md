<!-- TORA build -->

# 仕様目次

目的: 利用者が図書を予約し、来館前に受け取れるかどうかを確認できるようにする。

対象範囲: 対象領域は図書、有効パックは核、画面、データ、設計、運用です。

> **次にすること**
>
> 承認待ちの変更はありません。内容を確認する場合は、まず[確認ダイジェスト](markdown/_project/digest.md)を見てください。

## この仕様書の規模

| 数えるもの | 件数 |
|---|---|
| 仕様項目（要件・仕様・画面・テストなど） | 20件 |
| 登録簿の登録件数（用語・設定値・通知などの一覧） | 9件 |
| 有効な機能パック（核・画面・データ・設計・運用） | 5件 |
| 変更のまとまり（承認・実装を進める単位） | 0件 |

## まず読むページ

- [確認ダイジェスト](markdown/_project/digest.md) — 承認待ちの変更、決まっていないこと、承認後に変わった項目、決まったこと、テストのつながり
- [プロジェクト概要](markdown/_project/project.md) — 目的・対象範囲・要件・有効な機能パック
- [変更提案](markdown/_project/changes.md) — 変更のまとまり0件の一覧と詳細

確認待ちの論点（0件・レビュー以前）　項目の確認待ち　レビュー以前0件・承認以降0件（登録数）

![プロジェクト概要図](markdown/_project/assets/overview.svg)

<details>
<summary>図と対応表（5件）</summary>

- [トレーサビリティ対応表](markdown/_project/matrix.md) — テストのつながりと直接の参照
- [繋がり図](markdown/_project/graph.md) — 項目と登録簿の繋がりと下流への経路
- [画面遷移図](markdown/_project/screens.md) — 全画面の遷移
- [データ関係図](markdown/_project/data.md) — データ項目同士の関係
- [ジョブ依存図](markdown/_project/jobs.md) — ジョブ同士の依存

</details>

<details>
<summary>登録簿（登録件数の合計9件）</summary>

- [パラメータ](markdown/_project/registry-params.md)（1件） — パラメータの値と意味を集めたページ
- [エラー登録簿](markdown/_project/registry-errors.md)（1件） — エラーとメッセージ・重大度・対処を集めたページ
- [ログ登録簿](markdown/_project/registry-logs.md)（1件） — ログと重大度・契機・記録項目を集めたページ
- [外部システム登録簿](markdown/_project/registry-systems.md)（1件） — 外部システムと連携インターフェースを集めたページ
- [指標登録簿](markdown/_project/registry-metrics.md)（1件） — 指標の単位・集計方法・計測元を集めたページ
- [カレンダー登録簿](markdown/_project/registry-calendars.md)（1件） — カレンダーの営業日の規則と例外日を集めたページ
- [通知登録簿](markdown/_project/registry-notifications.md)（1件） — 通知と契機・通知手段・宛先・通知内容を集めたページ
- [デザイン登録簿](markdown/_project/registry-design.md)（1件） — デザイントークンの分類・値・使い方を集めたページ
- [用語集](markdown/_project/registry-glossary.md)（1件） — 用語の定義を集めたページ

</details>

## 仕様項目（20件）

全項目が「変更対象外」です。

変更対象外は、現在の変更提案で追加・更新・削除の対象になっていない項目です。

<details>
<summary>要件（1件）</summary>

| 項目 | 概要 |
|---|---|
| [図書の予約（REQ-BOOK-001）](markdown/items/REQ-BOOK-001.md) | 利用者が図書を予約し、受取可能になったら通知を受け取る。 |

</details>

<details>
<summary>フロー（1件）</summary>

| 項目 | 概要 |
|---|---|
| [予約手続き（FLOW-BOOK-001）](markdown/items/FLOW-BOOK-001.md) | 予約して受付番号を確認する。 |

</details>

<details>
<summary>仕様（1件）</summary>

| 項目 | 概要 |
|---|---|
| [予約受付（SPEC-BOOK-001）](markdown/items/SPEC-BOOK-001.md) | 蔵書番号を指定して予約を受け付ける。 |

</details>

<details>
<summary>画面（2件）</summary>

| 項目 | 概要 |
|---|---|
| [図書選択（SCR-BOOK-001）](markdown/items/SCR-BOOK-001.md) | 選んだ図書を予約する。 |
| [予約確認（SCR-BOOK-002）](markdown/items/SCR-BOOK-002.md) | 受付番号を表示する。 |

</details>

<details>
<summary>インターフェース（1件）</summary>

| 項目 | 概要 |
|---|---|
| [通知の送信（IF-BOOK-001）](markdown/items/IF-BOOK-001.md) | 配信サービスに受取通知を依頼する。 |

</details>

<details>
<summary>論理データ（2件）</summary>

| 項目 | 概要 |
|---|---|
| [予約（DATA-BOOK-001）](markdown/items/DATA-BOOK-001.md) | 図書の予約を表す。 |
| [蔵書（DATA-BOOK-002）](markdown/items/DATA-BOOK-002.md) | 貸し出す図書を表す。 |

</details>

<details>
<summary>物理データ（1件）</summary>

| 項目 | 概要 |
|---|---|
| [予約テーブル（PDATA-BOOK-001）](markdown/items/PDATA-BOOK-001.md) | 予約情報を保存する。 |

</details>

<details>
<summary>状態遷移（1件）</summary>

| 項目 | 概要 |
|---|---|
| [予約の状態（STATE-BOOK-001）](markdown/items/STATE-BOOK-001.md) | 予約の受付から受取までの状態を表す。 |

</details>

<details>
<summary>非機能要件（1件）</summary>

| 項目 | 概要 |
|---|---|
| [予約応答時間（NFR-BOOK-001）](markdown/items/NFR-BOOK-001.md) | 受付時の待ち時間を制限する。 |

</details>

<details>
<summary>権限（1件）</summary>

| 項目 | 概要 |
|---|---|
| [予約照会の権限（PERM-BOOK-001）](markdown/items/PERM-BOOK-001.md) | 利用者による予約照会を制御する。 |

</details>

<details>
<summary>設計（1件）</summary>

| 項目 | 概要 |
|---|---|
| [予約サービス（DES-BOOK-001）](markdown/items/DES-BOOK-001.md) | 予約の受付と保存を分ける。 |

</details>

<details>
<summary>詳細設計（1件）</summary>

| 項目 | 概要 |
|---|---|
| [予約登録処理（DDES-BOOK-001）](markdown/items/DDES-BOOK-001.md) | 予約を一件ずつ保存する。 |

</details>

<details>
<summary>ジョブ（1件）</summary>

| 項目 | 概要 |
|---|---|
| [受取通知（JOB-BOOK-001）](markdown/items/JOB-BOOK-001.md) | 受取可能な予約を通知する。 |

</details>

<details>
<summary>配備（1件）</summary>

| 項目 | 概要 |
|---|---|
| [予約サービスの配備（DEP-BOOK-001）](markdown/items/DEP-BOOK-001.md) | 通知ジョブを稼働させる。 |

</details>

<details>
<summary>運用（1件）</summary>

| 項目 | 概要 |
|---|---|
| [通知の復旧（OPS-BOOK-001）](markdown/items/OPS-BOOK-001.md) | 送信に失敗した予約を確認する。 |

</details>

<details>
<summary>決定記録（1件）</summary>

| 項目 | 概要 |
|---|---|
| [予約通知の送信時刻（DEC-BOOK-001）](markdown/items/DEC-BOOK-001.md) | 営業日に通知をまとめて送る。 |

</details>

<details>
<summary>方針（1件）</summary>

| 項目 | 概要 |
|---|---|
| [予約情報の保護（POL-BOOK-001）](markdown/items/POL-BOOK-001.md) | 予約情報を本人に限定して開示する。 |

</details>

<details>
<summary>テスト（1件）</summary>

| 項目 | 概要 |
|---|---|
| [予約の確認（TEST-BOOK-001）](markdown/items/TEST-BOOK-001.md) | 予約画面から受付番号を確認する。 |

</details>

---

YAML正本から機械生成した仕様書です。
確認と承認はこの生成物で行い、編集はYAML正本で行います。

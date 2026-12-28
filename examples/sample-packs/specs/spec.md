<!-- TORA build -->

# 仕様目次

目的: 利用者が図書を予約し、来館前に受け取れるかどうかを確認できるようにする。

対象範囲: 対象領域は図書、有効パックは核、画面、データ、設計、運用です。

YAML正本から機械生成した仕様書です。確認と承認はこの生成物で行い、編集はYAML正本で行います。

![プロジェクト概要図](markdown/_project/assets/overview.svg)

## プロジェクト共通

| 分類 | ページ | 概要 |
|---|---|---|
| 概要 | [プロジェクト概要](markdown/_project/project.md) | 目的・対象範囲・要件・有効パックを集めたページ |
| 確認 | [確認ダイジェスト](markdown/_project/digest.md) | 承認待ち・未決事項・承認後に変わった項目・決まったこと・テスト到達を集めたページ |
| 変更 | [変更提案](markdown/_project/changes.md) | 変更提案0件の一覧と詳細 |
| 対応表 | [トレーサビリティ対応表](markdown/_project/matrix.md) | テスト到達と直接の参照を集めたページ |
| 図 | [繋がり図](markdown/_project/graph.md) | 項目と登録簿の繋がりと下流への経路を集めたページ |
| 図 | [画面遷移図](markdown/_project/screens.md) | 全画面の遷移を集めたページ |
| 図 | [データ関係図](markdown/_project/data.md) | データ項目同士の関係を集めたページ |
| 図 | [ジョブ依存図](markdown/_project/jobs.md) | ジョブ同士の依存を集めたページ |
| 登録簿 | [パラメータ](markdown/_project/registry-params.md) | パラメータの値と意味を集めたページ（1件） |
| 登録簿 | [エラー登録簿](markdown/_project/registry-errors.md) | エラーとメッセージ・重大度・対処を集めたページ（1件） |
| 登録簿 | [ログ登録簿](markdown/_project/registry-logs.md) | ログと重大度・契機・記録項目を集めたページ（1件） |
| 登録簿 | [外部システム登録簿](markdown/_project/registry-systems.md) | 外部システムと連携インターフェースを集めたページ（1件） |
| 登録簿 | [指標登録簿](markdown/_project/registry-metrics.md) | 指標の単位・集計方法・計測元を集めたページ（1件） |
| 登録簿 | [カレンダー登録簿](markdown/_project/registry-calendars.md) | カレンダーの営業日の規則と例外日を集めたページ（1件） |
| 登録簿 | [通知登録簿](markdown/_project/registry-notifications.md) | 通知と契機・通知手段・宛先・通知内容を集めたページ（1件） |
| 登録簿 | [デザイン登録簿](markdown/_project/registry-design.md) | デザイントークンの分類・値・使い方を集めたページ（1件） |
| 登録簿 | [用語集](markdown/_project/registry-glossary.md) | 用語の定義を集めたページ（1件） |

変更対象外は、現在の変更提案で追加・更新・削除の対象になっていない項目です。

## 要件　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [図書の予約（REQ-BOOK-001）](markdown/items/REQ-BOOK-001.md) | 変更対象外 | 利用者が図書を予約し、受取可能になったら通知を受け取る。 |

## フロー　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [予約手続き（FLOW-BOOK-001）](markdown/items/FLOW-BOOK-001.md) | 変更対象外 | 予約して受付番号を確認する。 |

## 仕様　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [予約受付（SPEC-BOOK-001）](markdown/items/SPEC-BOOK-001.md) | 変更対象外 | 蔵書番号を指定して予約を受け付ける。 |

## 画面　2件

| 項目 | 状態 | 概要 |
|---|---|---|
| [図書選択（SCR-BOOK-001）](markdown/items/SCR-BOOK-001.md) | 変更対象外 | 選んだ図書を予約する。 |
| [予約確認（SCR-BOOK-002）](markdown/items/SCR-BOOK-002.md) | 変更対象外 | 受付番号を表示する。 |

## インターフェース　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [通知の送信（IF-BOOK-001）](markdown/items/IF-BOOK-001.md) | 変更対象外 | 配信サービスに受取通知を依頼する。 |

## 論理データ　2件

| 項目 | 状態 | 概要 |
|---|---|---|
| [予約（DATA-BOOK-001）](markdown/items/DATA-BOOK-001.md) | 変更対象外 | 図書の予約を表す。 |
| [蔵書（DATA-BOOK-002）](markdown/items/DATA-BOOK-002.md) | 変更対象外 | 貸し出す図書を表す。 |

## 物理データ　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [予約テーブル（PDATA-BOOK-001）](markdown/items/PDATA-BOOK-001.md) | 変更対象外 | 予約情報を保存する。 |

## 状態遷移　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [予約の状態（STATE-BOOK-001）](markdown/items/STATE-BOOK-001.md) | 変更対象外 | 予約の受付から受取までの状態を表す。 |

## 非機能要件　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [予約応答時間（NFR-BOOK-001）](markdown/items/NFR-BOOK-001.md) | 変更対象外 | 受付時の待ち時間を制限する。 |

## 権限　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [予約照会の権限（PERM-BOOK-001）](markdown/items/PERM-BOOK-001.md) | 変更対象外 | 利用者による予約照会を制御する。 |

## 設計　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [予約サービス（DES-BOOK-001）](markdown/items/DES-BOOK-001.md) | 変更対象外 | 予約の受付と保存を分ける。 |

## 詳細設計　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [予約登録処理（DDES-BOOK-001）](markdown/items/DDES-BOOK-001.md) | 変更対象外 | 予約を一件ずつ保存する。 |

## ジョブ　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [受取通知（JOB-BOOK-001）](markdown/items/JOB-BOOK-001.md) | 変更対象外 | 受取可能な予約を通知する。 |

## 配備　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [予約サービスの配備（DEP-BOOK-001）](markdown/items/DEP-BOOK-001.md) | 変更対象外 | 通知ジョブを稼働させる。 |

## 運用　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [通知の復旧（OPS-BOOK-001）](markdown/items/OPS-BOOK-001.md) | 変更対象外 | 送信に失敗した予約を確認する。 |

## 決定記録　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [予約通知の送信時刻（DEC-BOOK-001）](markdown/items/DEC-BOOK-001.md) | 変更対象外 | 営業日に通知をまとめて送る。 |

## 方針　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [予約情報の保護（POL-BOOK-001）](markdown/items/POL-BOOK-001.md) | 変更対象外 | 予約情報を本人に限定して開示する。 |

## テスト　1件

| 項目 | 状態 | 概要 |
|---|---|---|
| [予約の確認（TEST-BOOK-001）](markdown/items/TEST-BOOK-001.md) | 変更対象外 | 予約画面から受付番号を確認する。 |

<details>
<summary>生成元の仕様リビジョン</summary>

8e34fd59b96c9d31f5360fd947107bd84e760dd4473780c49d2d62d1d65d0bd2

</details>

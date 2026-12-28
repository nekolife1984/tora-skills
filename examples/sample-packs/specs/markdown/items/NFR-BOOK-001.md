---
generated: TORA build
id: NFR-BOOK-001
title: 予約応答時間
type: nonfunctional
domain: BOOK
status: 変更対象外
tags:
- tora/nonfunctional
upstream:
- REQ-BOOK-001
downstream:
- DES-BOOK-001
---

# 予約応答時間

> 識別: 図書予約｜ID: NFR-BOOK-001｜状態: 変更対象外
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../spec.md)

変更対象外は、現在の変更提案で追加・更新・削除の対象になっていない項目です。

← 前の仕様書（物理データ）: [予約テーブル（PDATA-BOOK-001）](PDATA-BOOK-001.md)　｜　→ 次の仕様書（権限）: [予約照会の権限（PERM-BOOK-001）](PERM-BOOK-001.md)

## 概要

受付時の待ち時間を制限する。

**理由**: 二重送信を防ぐ。

## 基本情報
| 項目 | 内容 |
|---|---|
| 種別 | 非機能要件 |
| ドメイン | 図書 |
| 状態 | 変更対象外 |
| 分類 | 性能 |
| 確認方法 | テスト |

## 測定
| 指標 | 目標値 | 測定方法 |
|---|---|---|
| 受付時間 | 95パーセンタイルが1秒以内 | 予約を100回送信する |

## 計測指標
| 名前 | 単位 | 集計方法 | 計測元 |
|---|---|---|---|
| [受付時間](../_project/registry-metrics.md#受付時間) | 秒 | 95パーセンタイル | 予約受付の開始と終了時刻 |

## 上流・下流

### 上流

- 要件: [図書の予約（REQ-BOOK-001）](REQ-BOOK-001.md)（満たす要件）

### 下流

- 設計: [予約サービス（DES-BOOK-001）](DES-BOOK-001.md)（根拠）

---

← 前の仕様書（物理データ）: [予約テーブル（PDATA-BOOK-001）](PDATA-BOOK-001.md)　｜　→ 次の仕様書（権限）: [予約照会の権限（PERM-BOOK-001）](PERM-BOOK-001.md)

<details>
<summary>生成元の仕様リビジョン</summary>

8e34fd59b96c9d31f5360fd947107bd84e760dd4473780c49d2d62d1d65d0bd2

</details>

---
generated: TORA build
id: PDATA-BOOK-001
title: 予約テーブル
type: physical-data
domain: BOOK
status: 変更対象外
tags:
- tora/physical-data
upstream:
- DATA-BOOK-001
downstream:
- DDES-BOOK-001
---

# 予約テーブル

> 識別: 図書予約｜ID: PDATA-BOOK-001｜状態: 変更対象外
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../spec.md)

変更対象外は、現在の変更提案で追加・更新・削除の対象になっていない項目です。

← 前の仕様書（論理データ）: [蔵書（DATA-BOOK-002）](DATA-BOOK-002.md)　｜　→ 次の仕様書（非機能要件）: [予約応答時間（NFR-BOOK-001）](NFR-BOOK-001.md)

## 概要

予約情報を保存する。

**理由**: 照会時に受付番号を使う。

## 基本情報
| 項目 | 内容 |
|---|---|
| 種別 | 物理データ |
| ドメイン | 図書 |
| 状態 | 変更対象外 |
| 表名 | reservations |

## 列
| 名前 | 型 | NULL可 | キー |
|---|---|---|---|
| receipt | text | いいえ | はい |
| book_id | text | いいえ | いいえ |

## 索引
| 名前 | 対象列 | 一意 |
|---|---|---|
| by_book | book_id | はい |

## 上流・下流

### 上流

- 論理データ: [予約（DATA-BOOK-001）](DATA-BOOK-001.md)（実現する論理データ）

### 下流

- 詳細設計: [予約登録処理（DDES-BOOK-001）](DDES-BOOK-001.md)（利用）

---

← 前の仕様書（論理データ）: [蔵書（DATA-BOOK-002）](DATA-BOOK-002.md)　｜　→ 次の仕様書（非機能要件）: [予約応答時間（NFR-BOOK-001）](NFR-BOOK-001.md)

<details>
<summary>生成元の仕様リビジョン</summary>

8e34fd59b96c9d31f5360fd947107bd84e760dd4473780c49d2d62d1d65d0bd2

</details>

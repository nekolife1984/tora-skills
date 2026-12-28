---
generated: TORA build
id: DATA-BOOK-002
title: 蔵書
type: data
domain: BOOK
status: 変更対象外
tags:
- tora/data
upstream:
- REQ-BOOK-001
downstream:
- DATA-BOOK-001
---

# 蔵書

> 識別: 図書予約｜ID: DATA-BOOK-002｜状態: 変更対象外
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../spec.md)

変更対象外は、現在の変更提案で追加・更新・削除の対象になっていない項目です。

← 前の仕様書（論理データ）: [予約（DATA-BOOK-001）](DATA-BOOK-001.md)　｜　→ 次の仕様書（物理データ）: [予約テーブル（PDATA-BOOK-001）](PDATA-BOOK-001.md)

## 概要

貸し出す図書を表す。

**理由**: 同じ書名の図書を区別する。

## 基本情報
| 項目 | 内容 |
|---|---|
| 種別 | 論理データ |
| ドメイン | 図書 |
| 状態 | 変更対象外 |

## データ関係図
```mermaid
flowchart TD
    n1["蔵書（DATA-BOOK-002）"]
    n2["予約（DATA-BOOK-001）"]
    n2 -->|対象（多対一）| n1
```

*読み方　矢印は参照する側から参照される側へ向かい、ラベルは参照している属性名を表す。*

## 属性
| 名前 | 型 | 必須 | キー | 概要 |
|---|---|---|---|---|
| 蔵書番号 | 文字列 | はい | はい | 図書ごとの番号 |

## 上流・下流

### 上流

- 要件: [図書の予約（REQ-BOOK-001）](REQ-BOOK-001.md)（満たす要件）

### 下流

- 論理データ: [予約（DATA-BOOK-001）](DATA-BOOK-001.md)（相手）

---

← 前の仕様書（論理データ）: [予約（DATA-BOOK-001）](DATA-BOOK-001.md)　｜　→ 次の仕様書（物理データ）: [予約テーブル（PDATA-BOOK-001）](PDATA-BOOK-001.md)

<details>
<summary>生成元の仕様リビジョン</summary>

58c8ba218973b6c544bc153625e2d3a98db84d3e193f93434f54c23df0daebbd

</details>

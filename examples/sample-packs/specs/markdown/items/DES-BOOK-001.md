---
generated: TORA build
id: DES-BOOK-001
title: 予約サービス
type: design
domain: BOOK
status: 変更対象外
tags:
- tora/design
upstream:
- DATA-BOOK-001
- NFR-BOOK-001
- SPEC-BOOK-001
downstream:
- DDES-BOOK-001
---

# 予約サービス

> 識別: 図書予約｜ID: DES-BOOK-001｜状態: 変更対象外
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../spec.md)

変更対象外は、現在の変更提案で追加・更新・削除の対象になっていない項目です。

← 前の仕様書（運用）: [通知の復旧（OPS-BOOK-001）](OPS-BOOK-001.md)　｜　→ 次の仕様書（詳細設計）: [予約登録処理（DDES-BOOK-001）](DDES-BOOK-001.md)

## 概要

予約の受付と保存を分ける。

**理由**: 予約規則の変更を保存処理から独立させる。

## 基本情報
| 項目 | 内容 |
|---|---|
| 種別 | 設計 |
| ドメイン | 図書 |
| 状態 | 変更対象外 |

## 構成図
```mermaid
flowchart TD
    n1["予約サービス"]
    n2["受付"]
    n3["保存"]
    n1 -->|"Python"| n2
    n1 -->|"SQLite"| n3
```

*読み方　矢印は依存の向き、または設計から構成要素への関係を表す。*

## 構成要素
| 名前 | 責務 | 技術 |
|---|---|---|
| 受付 | 予約の重複を検査する | Python |
| 保存 | 予約を保存する | SQLite |

## 上流・下流

### 上流

- 仕様: [予約受付（SPEC-BOOK-001）](SPEC-BOOK-001.md)（実現する仕様）
- 論理データ: [予約（DATA-BOOK-001）](DATA-BOOK-001.md)（利用）
- 非機能要件: [予約応答時間（NFR-BOOK-001）](NFR-BOOK-001.md)（根拠）

### 下流

- 詳細設計: [予約登録処理（DDES-BOOK-001）](DDES-BOOK-001.md)（詳細化する設計）

---

← 前の仕様書（運用）: [通知の復旧（OPS-BOOK-001）](OPS-BOOK-001.md)　｜　→ 次の仕様書（詳細設計）: [予約登録処理（DDES-BOOK-001）](DDES-BOOK-001.md)

<details>
<summary>生成元の仕様リビジョン</summary>

58c8ba218973b6c544bc153625e2d3a98db84d3e193f93434f54c23df0daebbd

</details>

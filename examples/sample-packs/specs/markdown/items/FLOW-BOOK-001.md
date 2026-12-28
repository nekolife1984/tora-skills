---
generated: TORA build
id: FLOW-BOOK-001
title: 予約手続き
type: flow
domain: BOOK
status: 変更対象外
tags:
- tora/flow
upstream:
- REQ-BOOK-001
- SCR-BOOK-001
- SCR-BOOK-002
- SPEC-BOOK-001
downstream:
- TEST-BOOK-001
---

# 予約手続き

> 識別: 図書予約｜ID: FLOW-BOOK-001｜状態: 変更対象外
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../spec.md)

変更対象外は、現在の変更提案で追加・更新・削除の対象になっていない項目です。

← 前の仕様書（仕様）: [予約受付（SPEC-BOOK-001）](SPEC-BOOK-001.md)　｜　→ 次の仕様書（画面）: [図書選択（SCR-BOOK-001）](SCR-BOOK-001.md)

## 概要

予約して受付番号を確認する。

**理由**: 利用者の操作順を確認する。

## ページ内目次

- [概要](#概要)
- [基本情報](#基本情報)
- [フロー図](#フロー図)
- [手順](#手順)
- [分岐](#分岐)
- [上流・下流](#上流下流)

## 基本情報
| 項目 | 内容 |
|---|---|
| 種別 | フロー |
| ドメイン | 図書 |
| 状態 | 変更対象外 |

## フロー図
```mermaid
flowchart TD
    n1["select 予約する"]
    n2["confirm 番号を確認する"]
    n3(["終了"])
    n1 -->|受付成功| n2
    n1 -->|受付失敗| n3
```

*読み方　手順の順序を表し、ラベルは手順間の条件と分岐の条件を表す。*

## 手順
| 手順 | 担当 | 概要 |
|---|---|---|
| select 予約する | 利用者 | 予約する（図書選択（[SCR-BOOK-001](SCR-BOOK-001.md)）、予約受付（[SPEC-BOOK-001](SPEC-BOOK-001.md)）） |
| confirm 番号を確認する | 利用者 | 番号を確認する（予約確認（[SCR-BOOK-002](SCR-BOOK-002.md)）） |

## 分岐
| 段階 | 条件 | 分岐先 |
|---|---|---|
| select 予約する | 受付成功 | confirm 番号を確認する |
| select 予約する | 受付失敗 | 終了 |

## 上流・下流

### 上流

- 要件: [図書の予約（REQ-BOOK-001）](REQ-BOOK-001.md)（満たす要件）
- 仕様: [予約受付（SPEC-BOOK-001）](SPEC-BOOK-001.md)（仕様）
- 画面: [図書選択（SCR-BOOK-001）](SCR-BOOK-001.md)（画面）
- 画面: [予約確認（SCR-BOOK-002）](SCR-BOOK-002.md)（画面）

### 下流

- テスト: [予約の確認（TEST-BOOK-001）](TEST-BOOK-001.md)（検証対象）

---

← 前の仕様書（仕様）: [予約受付（SPEC-BOOK-001）](SPEC-BOOK-001.md)　｜　→ 次の仕様書（画面）: [図書選択（SCR-BOOK-001）](SCR-BOOK-001.md)

<details>
<summary>生成元の仕様リビジョン</summary>

8e34fd59b96c9d31f5360fd947107bd84e760dd4473780c49d2d62d1d65d0bd2

</details>

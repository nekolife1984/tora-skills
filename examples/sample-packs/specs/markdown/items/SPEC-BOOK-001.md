---
generated: TORA build
id: SPEC-BOOK-001
title: 予約受付
type: specification
domain: BOOK
status: 変更対象外
tags:
- tora/specification
upstream:
- DATA-BOOK-001
- REQ-BOOK-001
downstream:
- DES-BOOK-001
- FLOW-BOOK-001
- SCR-BOOK-001
- TEST-BOOK-001
---

# 予約受付

> 識別: 図書予約｜ID: SPEC-BOOK-001｜状態: 変更対象外
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../spec.md)

変更対象外は、現在の変更提案で追加・更新・削除の対象になっていない項目です。

← 前の仕様書（要件）: [図書の予約（REQ-BOOK-001）](REQ-BOOK-001.md)　｜　→ 次の仕様書（フロー）: [予約手続き（FLOW-BOOK-001）](FLOW-BOOK-001.md)

## 概要

蔵書番号を指定して予約を受け付ける。

**理由**: [取り置き](../_project/registry-glossary.md#取り置き)対象を特定する。

## 基本情報
| 項目 | 内容 |
|---|---|
| 種別 | 仕様 |
| ドメイン | 図書 |
| 状態 | 変更対象外 |

## 振る舞い
### 契機
- **R1**: 予約を受け付けたら受付番号を表示する。

### 異常
- **R2**: 予約済みの図書は重複登録を拒否する。

## エラー
| コード | メッセージ | 重大度 | 対処 |
|---|---|---|---|
| [DUPLICATE](../_project/registry-errors.md#duplicate) | 予約済みです。 | 警告 | 予約一覧を確認する。 |

## 上流・下流

### 上流

- 要件: [図書の予約（REQ-BOOK-001）](REQ-BOOK-001.md)（満たす要件）
- 論理データ: [予約（DATA-BOOK-001）](DATA-BOOK-001.md)（根拠）

### 下流

- フロー: [予約手続き（FLOW-BOOK-001）](FLOW-BOOK-001.md)（仕様）
- 画面: [図書選択（SCR-BOOK-001）](SCR-BOOK-001.md)（呼び出し先・実現する仕様）
- 設計: [予約サービス（DES-BOOK-001）](DES-BOOK-001.md)（実現する仕様）
- テスト: [予約の確認（TEST-BOOK-001）](TEST-BOOK-001.md)（検証対象）

---

← 前の仕様書（要件）: [図書の予約（REQ-BOOK-001）](REQ-BOOK-001.md)　｜　→ 次の仕様書（フロー）: [予約手続き（FLOW-BOOK-001）](FLOW-BOOK-001.md)

<details>
<summary>生成元の仕様リビジョン</summary>

58c8ba218973b6c544bc153625e2d3a98db84d3e193f93434f54c23df0daebbd

</details>

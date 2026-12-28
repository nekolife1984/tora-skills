---
generated: TORA build
id: SPEC-COUNT-001
title: 文字数の計算
type: specification
domain: COUNT
status: 承認前
phase: レビュー
tags:
- tora/specification
upstream:
- REQ-COUNT-001
downstream:
- TEST-COUNT-001
---

# 文字数の計算

> 識別: 文字数表示｜ID: SPEC-COUNT-001｜状態: 承認前
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../spec.md)

← 前の仕様書（要件）: [文字数の表示（REQ-COUNT-001）](REQ-COUNT-001.md)　｜　→ 次の仕様書（決定記録）: [文字の数え方（DEC-COUNT-001）](DEC-COUNT-001.md)

## 概要

送信時に入力の[文字数](../_project/registry-glossary.md#文字数)を表示する。

**理由**: 送信した内容を確認できるようにする。

## 基本情報
| 項目 | 内容 |
|---|---|
| 種別 | 仕様 |
| ドメイン | 文字数 |
| 状態 | 承認前 |
| 工程 | レビュー |

## 振る舞い
### 契機
- **R1**: 送信された文字列のUnicodeコードポイント数を十進数で表示する。
- **R2**: 空文字の送信時は0を表示する。

## 変更単位
- count

## 上流・下流

### 上流

- 要件: [文字数の表示（REQ-COUNT-001）](REQ-COUNT-001.md)（満たす要件）

### 下流

- テスト: [空文字と絵文字の確認（TEST-COUNT-001）](TEST-COUNT-001.md)（検証対象）

---

← 前の仕様書（要件）: [文字数の表示（REQ-COUNT-001）](REQ-COUNT-001.md)　｜　→ 次の仕様書（決定記録）: [文字の数え方（DEC-COUNT-001）](DEC-COUNT-001.md)

<details>
<summary>生成元の仕様リビジョン</summary>

ff2cde7f8f85c82d152fc22f8000dcffba057ddb588a79d65b42dced7b568f5d

</details>

---
generated: TORA build
id: SPEC-COUNT-001
title: 送信時の文字数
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

# 送信時の文字数

> 識別: 送信文字数表示｜ID: SPEC-COUNT-001｜状態: 承認前
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../spec.md)

← 前の仕様書（要件）: [入力の長さを確認できる（REQ-COUNT-001）](REQ-COUNT-001.md)　｜　→ 次の仕様書（テスト）: [文字数表示の確認（TEST-COUNT-001）](TEST-COUNT-001.md)

## 概要

入力の文字数をUnicodeコードポイントで数える。

**理由**: 空文字を含む入力の長さを同じ単位で示すため。

## 基本情報
| 項目 | 内容 |
|---|---|
| 種別 | 仕様 |
| ドメイン | 文字数 |
| 状態 | 承認前 |
| 工程 | レビュー |

## 振る舞い
### 契機
- **R1**: 送信時に入力のUnicodeコードポイント数を表示する。
- **R2**: 空文字の送信時は0を表示する。

## 変更単位
- count

## 上流・下流

### 上流

- 要件: [入力の長さを確認できる（REQ-COUNT-001）](REQ-COUNT-001.md)（満たす要件）

### 下流

- テスト: [文字数表示の確認（TEST-COUNT-001）](TEST-COUNT-001.md)（検証対象）

---

← 前の仕様書（要件）: [入力の長さを確認できる（REQ-COUNT-001）](REQ-COUNT-001.md)　｜　→ 次の仕様書（テスト）: [文字数表示の確認（TEST-COUNT-001）](TEST-COUNT-001.md)

<details>
<summary>生成元の仕様リビジョン</summary>

d8084412f78b41edf43ff9be53b9bc6b491d2729fbf3ca3e04d58a1e1dc2395c

</details>

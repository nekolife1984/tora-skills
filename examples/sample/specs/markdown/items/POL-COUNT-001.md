---
generated: TORA build
id: POL-COUNT-001
title: 入力の扱い
type: policy
domain: COUNT
status: 承認前
phase: レビュー
tags:
- tora/policy
downstream:
- REQ-COUNT-001
---

# 入力の扱い

> 識別: 文字数表示｜ID: POL-COUNT-001｜状態: 承認前
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../spec.md)

← 前の仕様書（テスト）: [空文字と絵文字の確認（TEST-COUNT-001）](TEST-COUNT-001.md)

## 概要

入力をそのまま数える。

**理由**: 空白も入力の一部だから。

## 基本情報
| 項目 | 内容 |
|---|---|
| 種別 | 方針 |
| ドメイン | 文字数 |
| 状態 | 承認前 |
| 工程 | レビュー |
| 適用範囲 | 文字数の表示 |

## 方針の本文
入力の前後の空白を取り除かない。

## 変更単位
- count

## 上流・下流

### 下流

- 要件: [文字数の表示（REQ-COUNT-001）](REQ-COUNT-001.md)（適用方針）

---

← 前の仕様書（テスト）: [空文字と絵文字の確認（TEST-COUNT-001）](TEST-COUNT-001.md)

<details>
<summary>生成元の仕様リビジョン</summary>

ff2cde7f8f85c82d152fc22f8000dcffba057ddb588a79d65b42dced7b568f5d

</details>

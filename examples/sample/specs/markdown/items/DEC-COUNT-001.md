---
generated: TORA build
id: DEC-COUNT-001
title: 文字の数え方
type: decision
domain: COUNT
status: 承認前
phase: レビュー
tags:
- tora/decision
downstream:
- REQ-COUNT-001
---

# 文字の数え方

> 識別: 文字数表示｜ID: DEC-COUNT-001｜状態: 承認前
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../spec.md)

← 前の仕様書（仕様）: [文字数の計算（SPEC-COUNT-001）](SPEC-COUNT-001.md)　｜　→ 次の仕様書（テスト）: [空文字と絵文字の確認（TEST-COUNT-001）](TEST-COUNT-001.md)

## 概要

[文字数](../_project/registry-glossary.md#文字数)の単位を決める。

**理由**: 表示環境による違いを避ける。

## ページ内目次

- [概要](#概要)
- [基本情報](#基本情報)
- [背景](#背景)
- [決定の区分](#決定の区分)
- [決定内容](#決定内容)
- [見送り案](#見送り案)
- [影響](#影響)
- [変更単位](#変更単位)
- [上流・下流](#上流下流)

## 基本情報
| 項目 | 内容 |
|---|---|
| 種別 | 決定記録 |
| ドメイン | 文字数 |
| 状態 | 承認前 |
| 工程 | レビュー |

## 背景
絵文字を含む入力を扱う。

## 決定の区分
決まったこと

## 決定内容
Unicodeコードポイントを数える。

## 見送り案
| 案 | 見送り理由 |
|---|---|
| UTF-8のバイト数 | 日本語の文字数と一致しないため。 |

## 影響
猫と絵文字を1つずつ入力すると2になる。

## 変更単位
- count

## 上流・下流

### 下流

- 要件: [文字数の表示（REQ-COUNT-001）](REQ-COUNT-001.md)（根拠）

---

← 前の仕様書（仕様）: [文字数の計算（SPEC-COUNT-001）](SPEC-COUNT-001.md)　｜　→ 次の仕様書（テスト）: [空文字と絵文字の確認（TEST-COUNT-001）](TEST-COUNT-001.md)

<details>
<summary>生成元の仕様リビジョン</summary>

ff2cde7f8f85c82d152fc22f8000dcffba057ddb588a79d65b42dced7b568f5d

</details>

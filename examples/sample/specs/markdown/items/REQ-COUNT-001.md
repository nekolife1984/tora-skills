---
generated: TORA build
id: REQ-COUNT-001
title: 文字数の表示
type: requirement
domain: COUNT
status: 承認前
phase: レビュー
tags:
- tora/requirement
upstream:
- DEC-COUNT-001
- POL-COUNT-001
downstream:
- SPEC-COUNT-001
---

# 文字数の表示

> 識別: 文字数表示｜ID: REQ-COUNT-001｜状態: 承認前
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../spec.md)

→ 次の仕様書（仕様）: [文字数の計算（SPEC-COUNT-001）](SPEC-COUNT-001.md)

## 概要

入力の[文字数](../_project/registry-glossary.md#文字数)を表示する。

**理由**: 入力の長さを確認するため。

## ページ内目次

- [概要](#概要)
- [基本情報](#基本情報)
- [用語](#用語)
- [パラメータ](#パラメータ)
- [変更単位](#変更単位)
- [上流・下流](#上流下流)

## 基本情報
| 項目 | 内容 |
|---|---|
| 種別 | 要件 |
| ドメイン | 文字数 |
| 状態 | 承認前 |
| 工程 | レビュー |
| 優先度 | 必須 |

## 用語
| 用語 | 定義 |
|---|---|
| [文字数](../_project/registry-glossary.md#文字数) | 入力に含まれるUnicodeコードポイントの数。 |

## パラメータ
| 名前 | 値 | 単位 |
|---|---|---|
| [空文字の結果](../_project/registry-params.md#空文字の結果) | 0 | 文字 |

## 変更単位
- count

## 上流・下流

### 上流

- 決定記録: [文字の数え方（DEC-COUNT-001）](DEC-COUNT-001.md)（根拠）
- 方針: [入力の扱い（POL-COUNT-001）](POL-COUNT-001.md)（適用方針）

### 下流

- 仕様: [文字数の計算（SPEC-COUNT-001）](SPEC-COUNT-001.md)（満たす要件）

---

→ 次の仕様書（仕様）: [文字数の計算（SPEC-COUNT-001）](SPEC-COUNT-001.md)

<details>
<summary>生成元の仕様リビジョン</summary>

ff2cde7f8f85c82d152fc22f8000dcffba057ddb588a79d65b42dced7b568f5d

</details>

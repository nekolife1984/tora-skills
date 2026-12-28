---
generated: TORA build
id: TEST-COUNT-001
title: 文字数表示の確認
type: test
domain: COUNT
status: 承認前
phase: レビュー
tags:
- tora/test
upstream:
- SPEC-COUNT-001
---

# 文字数表示の確認

> 識別: 送信文字数表示｜ID: TEST-COUNT-001｜状態: 承認前
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../spec.md)

← 前の仕様書（仕様）: [送信時の文字数（SPEC-COUNT-001）](SPEC-COUNT-001.md)

## 概要

空文字と絵文字を含む入力で表示を確認する。

**理由**: 空文字の扱いと文字数の単位を確かめるため。

## 基本情報
| 項目 | 内容 |
|---|---|
| 種別 | テスト |
| ドメイン | 文字数 |
| 状態 | 承認前 |
| 工程 | レビュー |
| テストの種類 | 受入 |
| 自動化 | 未実施 |

## 手順
| 番号 | 操作 | 期待結果 |
|---|---|---|
| 1 | 空文字を送信する | 0が表示される |
| 2 | 猫🐈を送信する | 2が表示される |

## 変更単位
- count

## 上流・下流

### 上流

- 仕様: [送信時の文字数（SPEC-COUNT-001）](SPEC-COUNT-001.md)（検証対象）

---

← 前の仕様書（仕様）: [送信時の文字数（SPEC-COUNT-001）](SPEC-COUNT-001.md)

<details>
<summary>生成元の仕様リビジョン</summary>

d8084412f78b41edf43ff9be53b9bc6b491d2729fbf3ca3e04d58a1e1dc2395c

</details>

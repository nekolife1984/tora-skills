---
generated: TORA build
id: TEST-COUNT-001
title: 空文字と絵文字の確認
type: test
domain: COUNT
status: 承認前
phase: レビュー
tags:
- tora/test
upstream:
- SPEC-COUNT-001
---

# 空文字と絵文字の確認

> 識別: 文字数表示｜ID: TEST-COUNT-001｜状態: 承認前
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../spec.md)

← 前の仕様書（決定記録）: [文字の数え方（DEC-COUNT-001）](DEC-COUNT-001.md)　｜　→ 次の仕様書（方針）: [入力の扱い（POL-COUNT-001）](POL-COUNT-001.md)

## 概要

[文字数](../_project/registry-glossary.md#文字数)の表示を検証する。

**理由**: 境界値と文字の単位を確認するため。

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

- 仕様: [文字数の計算（SPEC-COUNT-001）](SPEC-COUNT-001.md)（検証対象）

---

← 前の仕様書（決定記録）: [文字の数え方（DEC-COUNT-001）](DEC-COUNT-001.md)　｜　→ 次の仕様書（方針）: [入力の扱い（POL-COUNT-001）](POL-COUNT-001.md)

<details>
<summary>生成元の仕様リビジョン</summary>

682d656dd1579403dbe910d78c1eae41af2a24ef860a76434d899983e3e376e7

</details>

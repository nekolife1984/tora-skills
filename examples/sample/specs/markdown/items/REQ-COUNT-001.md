<!-- TORA build -->

# 文字数の表示

[仕様目次](../../spec.md) ＞ 要件 ＞ 文字数の表示（REQ-COUNT-001）

→ 次の仕様書（仕様）: [文字数の計算（SPEC-COUNT-001）](SPEC-COUNT-001.md)

## 概要

入力の[文字数](../_project/registry-glossary.md#文字数)を表示する。

**理由**: 入力の長さを確認するため。

> **状態**: 承認前（変更提案の対象で、まだ承認されていない項目）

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

<details>
<summary>基本情報</summary>

| 項目 | 内容 |
|---|---|
| 種別 | 要件 |
| ドメイン | 文字数 |
| 状態 | 承認前 |
| 工程 | レビュー |
| 優先度 | 必須 |

</details>

## 上流・下流

### 上流

- 決定記録: [文字の数え方（DEC-COUNT-001）](DEC-COUNT-001.md)（根拠）
- 方針: [入力の扱い（POL-COUNT-001）](POL-COUNT-001.md)（適用方針）

### 下流

- 仕様: [文字数の計算（SPEC-COUNT-001）](SPEC-COUNT-001.md)（満たす要件）

---

→ 次の仕様書（仕様）: [文字数の計算（SPEC-COUNT-001）](SPEC-COUNT-001.md)

> 識別: 文字数表示｜ID: REQ-COUNT-001
>
> 生成物につき編集禁止。
> 正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

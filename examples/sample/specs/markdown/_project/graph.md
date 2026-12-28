<!-- TORA build -->

# 繋がり図

[← 仕様目次へ戻る](../../spec.md)

生成物につき編集禁止。項目と登録簿の繋がり全体と、上流から下流への経路を集めたページである。

## 繋がり図

```mermaid
flowchart TD
    n1["文字数の表示（REQ-COUNT-001）"]
    n2["文字の数え方（DEC-COUNT-001）"]
    n3["入力の扱い（POL-COUNT-001）"]
    n4["用語集：文字数"]
    n5["パラメータ：空文字の結果"]
    n6["文字数の計算（SPEC-COUNT-001）"]
    n7["空文字と絵文字の確認（TEST-COUNT-001）"]
    n1 -->|根拠| n2
    n1 -->|適用方針| n3
    n1 -->|用語| n4
    n1 -->|パラメータ| n5
    n6 -->|満たす要件| n1
    n7 -->|検証対象| n6
```

*読み方　矢印は参照する側から参照先へ向かい、ラベルは関係の種類を表す。登録簿の行もノードになる。*

## 下流への経路

| 距離 | 経路 |
|---|---|
| 直接 | [文字の数え方（DEC-COUNT-001）](../items/DEC-COUNT-001.md) → [文字数の表示（REQ-COUNT-001）](../items/REQ-COUNT-001.md) |
| 直接 | [入力の扱い（POL-COUNT-001）](../items/POL-COUNT-001.md) → [文字数の表示（REQ-COUNT-001）](../items/REQ-COUNT-001.md) |
| 直接 | [文字数の表示（REQ-COUNT-001）](../items/REQ-COUNT-001.md) → [文字数の計算（SPEC-COUNT-001）](../items/SPEC-COUNT-001.md) |
| 直接 | [文字数の計算（SPEC-COUNT-001）](../items/SPEC-COUNT-001.md) → [空文字と絵文字の確認（TEST-COUNT-001）](../items/TEST-COUNT-001.md) |
| 直接 | [用語集：文字数](registry-glossary.md#文字数) → [文字数の表示（REQ-COUNT-001）](../items/REQ-COUNT-001.md) |
| 直接 | [パラメータ：空文字の結果](registry-params.md#空文字の結果) → [文字数の表示（REQ-COUNT-001）](../items/REQ-COUNT-001.md) |
| 間接 | [文字の数え方（DEC-COUNT-001）](../items/DEC-COUNT-001.md) → [文字数の表示（REQ-COUNT-001）](../items/REQ-COUNT-001.md) → [文字数の計算（SPEC-COUNT-001）](../items/SPEC-COUNT-001.md) |
| 間接 | [文字の数え方（DEC-COUNT-001）](../items/DEC-COUNT-001.md) → [文字数の表示（REQ-COUNT-001）](../items/REQ-COUNT-001.md) → [文字数の計算（SPEC-COUNT-001）](../items/SPEC-COUNT-001.md) → [空文字と絵文字の確認（TEST-COUNT-001）](../items/TEST-COUNT-001.md) |
| 間接 | [入力の扱い（POL-COUNT-001）](../items/POL-COUNT-001.md) → [文字数の表示（REQ-COUNT-001）](../items/REQ-COUNT-001.md) → [文字数の計算（SPEC-COUNT-001）](../items/SPEC-COUNT-001.md) |
| 間接 | [入力の扱い（POL-COUNT-001）](../items/POL-COUNT-001.md) → [文字数の表示（REQ-COUNT-001）](../items/REQ-COUNT-001.md) → [文字数の計算（SPEC-COUNT-001）](../items/SPEC-COUNT-001.md) → [空文字と絵文字の確認（TEST-COUNT-001）](../items/TEST-COUNT-001.md) |
| 間接 | [文字数の表示（REQ-COUNT-001）](../items/REQ-COUNT-001.md) → [文字数の計算（SPEC-COUNT-001）](../items/SPEC-COUNT-001.md) → [空文字と絵文字の確認（TEST-COUNT-001）](../items/TEST-COUNT-001.md) |
| 間接 | [用語集：文字数](registry-glossary.md#文字数) → [文字数の表示（REQ-COUNT-001）](../items/REQ-COUNT-001.md) → [文字数の計算（SPEC-COUNT-001）](../items/SPEC-COUNT-001.md) |
| 間接 | [用語集：文字数](registry-glossary.md#文字数) → [文字数の表示（REQ-COUNT-001）](../items/REQ-COUNT-001.md) → [文字数の計算（SPEC-COUNT-001）](../items/SPEC-COUNT-001.md) → [空文字と絵文字の確認（TEST-COUNT-001）](../items/TEST-COUNT-001.md) |
| 間接 | [パラメータ：空文字の結果](registry-params.md#空文字の結果) → [文字数の表示（REQ-COUNT-001）](../items/REQ-COUNT-001.md) → [文字数の計算（SPEC-COUNT-001）](../items/SPEC-COUNT-001.md) |
| 間接 | [パラメータ：空文字の結果](registry-params.md#空文字の結果) → [文字数の表示（REQ-COUNT-001）](../items/REQ-COUNT-001.md) → [文字数の計算（SPEC-COUNT-001）](../items/SPEC-COUNT-001.md) → [空文字と絵文字の確認（TEST-COUNT-001）](../items/TEST-COUNT-001.md) |

<details>
<summary>生成元の仕様リビジョン</summary>

682d656dd1579403dbe910d78c1eae41af2a24ef860a76434d899983e3e376e7

</details>

<!-- TORA build -->

# 繋がり図

[← 仕様目次へ戻る](../../spec.md)

生成物につき編集禁止。項目と登録簿の繋がり全体と、上流から下流への経路を集めたページである。

## 繋がり図

```mermaid
flowchart TD
    n1["送信時の文字数（SPEC-COUNT-001）"]
    n2["入力の長さを確認できる（REQ-COUNT-001）"]
    n3["文字数表示の確認（TEST-COUNT-001）"]
    n1 -->|満たす要件| n2
    n3 -->|検証対象| n1
```

*読み方　矢印は参照する側から参照先へ向かい、ラベルは関係の種類を表す。登録簿の行もノードになる。*

## 下流への経路

| 距離 | 経路 |
|---|---|
| 直接 | [入力の長さを確認できる（REQ-COUNT-001）](../items/REQ-COUNT-001.md) → [送信時の文字数（SPEC-COUNT-001）](../items/SPEC-COUNT-001.md) |
| 直接 | [送信時の文字数（SPEC-COUNT-001）](../items/SPEC-COUNT-001.md) → [文字数表示の確認（TEST-COUNT-001）](../items/TEST-COUNT-001.md) |
| 間接 | [入力の長さを確認できる（REQ-COUNT-001）](../items/REQ-COUNT-001.md) → [送信時の文字数（SPEC-COUNT-001）](../items/SPEC-COUNT-001.md) → [文字数表示の確認（TEST-COUNT-001）](../items/TEST-COUNT-001.md) |

<details>
<summary>生成元の仕様リビジョン</summary>

d8084412f78b41edf43ff9be53b9bc6b491d2729fbf3ca3e04d58a1e1dc2395c

</details>

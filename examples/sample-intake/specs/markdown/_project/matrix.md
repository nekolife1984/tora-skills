<!-- TORA build -->

# トレーサビリティ対応表

[← 仕様目次へ戻る](../../spec.md)

生成物につき編集禁止。各項目へテストが到達しているかと、項目同士の直接の参照を集めたページである。

## テスト到達

| 項目 | 到達区分 | TEST | 削除されたTEST |
|---|---|---|---|
| [入力の長さを確認できる（REQ-COUNT-001）](../items/REQ-COUNT-001.md) | 未承認のみ | [文字数表示の確認（TEST-COUNT-001）](../items/TEST-COUNT-001.md) | なし |
| [送信時の文字数（SPEC-COUNT-001）](../items/SPEC-COUNT-001.md) | 未承認のみ | [文字数表示の確認（TEST-COUNT-001）](../items/TEST-COUNT-001.md) | なし |

- 未承認のみ　承認済みとして扱えるテストがありません。

## 直接の参照

| 項目 | 関係 | 参照先 |
|---|---|---|
| [送信時の文字数（SPEC-COUNT-001）](../items/SPEC-COUNT-001.md) | 満たす要件 | [入力の長さを確認できる（REQ-COUNT-001）](../items/REQ-COUNT-001.md) |
| [文字数表示の確認（TEST-COUNT-001）](../items/TEST-COUNT-001.md) | 検証対象 | [送信時の文字数（SPEC-COUNT-001）](../items/SPEC-COUNT-001.md) |

## 繋がり図

```mermaid
flowchart TD
    n1["送信時の文字数（SPEC-COUNT-001）"]
    n2["入力の長さを確認できる（REQ-COUNT-001）"]
    n3["文字数表示の確認（TEST-COUNT-001）"]
    n1 -->|満たす要件| n2
    n3 -->|検証対象| n1
```

*読み方　矢印は参照する側から参照先へ向かい、ラベルは関係の種類を表す。*

<details>
<summary>生成元の仕様リビジョン</summary>

d8084412f78b41edf43ff9be53b9bc6b491d2729fbf3ca3e04d58a1e1dc2395c

</details>

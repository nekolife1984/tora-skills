<!-- TORA build -->

# トレーサビリティ対応表

[← 仕様目次へ戻る](../../spec.md)

生成物につき編集禁止。各項目へテストが到達しているかと、項目同士の直接の参照を集めたページである。

## テスト到達

| 項目 | 到達区分 | TEST | 削除されたTEST |
|---|---|---|---|
| [文字の数え方（DEC-COUNT-001）](../items/DEC-COUNT-001.md) | 未承認のみ | [空文字と絵文字の確認（TEST-COUNT-001）](../items/TEST-COUNT-001.md) | なし |
| [入力の扱い（POL-COUNT-001）](../items/POL-COUNT-001.md) | 未承認のみ | [空文字と絵文字の確認（TEST-COUNT-001）](../items/TEST-COUNT-001.md) | なし |
| [文字数の表示（REQ-COUNT-001）](../items/REQ-COUNT-001.md) | 未承認のみ | [空文字と絵文字の確認（TEST-COUNT-001）](../items/TEST-COUNT-001.md) | なし |
| [文字数の計算（SPEC-COUNT-001）](../items/SPEC-COUNT-001.md) | 未承認のみ | [空文字と絵文字の確認（TEST-COUNT-001）](../items/TEST-COUNT-001.md) | なし |

- 未承認のみ　承認済みとして扱えるテストがありません。

## 直接の参照

| 項目 | 関係 | 参照先 |
|---|---|---|
| [文字数の表示（REQ-COUNT-001）](../items/REQ-COUNT-001.md) | 根拠 | [文字の数え方（DEC-COUNT-001）](../items/DEC-COUNT-001.md) |
| [文字数の表示（REQ-COUNT-001）](../items/REQ-COUNT-001.md) | 適用方針 | [入力の扱い（POL-COUNT-001）](../items/POL-COUNT-001.md) |
| [文字数の計算（SPEC-COUNT-001）](../items/SPEC-COUNT-001.md) | 満たす要件 | [文字数の表示（REQ-COUNT-001）](../items/REQ-COUNT-001.md) |
| [空文字と絵文字の確認（TEST-COUNT-001）](../items/TEST-COUNT-001.md) | 検証対象 | [文字数の計算（SPEC-COUNT-001）](../items/SPEC-COUNT-001.md) |

## 繋がり図

```mermaid
flowchart TD
    n1["文字数の表示（REQ-COUNT-001）"]
    n2["文字の数え方（DEC-COUNT-001）"]
    n3["入力の扱い（POL-COUNT-001）"]
    n4["文字数の計算（SPEC-COUNT-001）"]
    n5["空文字と絵文字の確認（TEST-COUNT-001）"]
    n1 -->|根拠| n2
    n1 -->|適用方針| n3
    n4 -->|満たす要件| n1
    n5 -->|検証対象| n4
```

*読み方　矢印は参照する側から参照先へ向かい、ラベルは関係の種類を表す。*

<details>
<summary>生成元の仕様リビジョン</summary>

ff2cde7f8f85c82d152fc22f8000dcffba057ddb588a79d65b42dced7b568f5d

</details>

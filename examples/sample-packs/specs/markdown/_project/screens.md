<!-- TORA build -->

# 画面遷移図

[← 仕様目次へ戻る](../../spec.md)

生成物につき編集禁止。全画面の遷移を集めたページである。

```mermaid
flowchart TD
    n1["図書選択（SCR-BOOK-001）"]
    n2["予約確認（SCR-BOOK-002）"]
    n1 -->|予約（受付成功）| n2
    n2 -->|戻る| n1
```

*読み方　矢印は遷移の向きを表し、ラベルは操作と条件を表す。*

<details>
<summary>生成元の仕様リビジョン</summary>

8e34fd59b96c9d31f5360fd947107bd84e760dd4473780c49d2d62d1d65d0bd2

</details>

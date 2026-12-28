<!-- TORA build -->

# データ関係図

[← 仕様目次へ戻る](../../spec.md)

生成物につき編集禁止。データ項目同士の関係を集めたページである。

```mermaid
flowchart TD
    n1["予約（DATA-BOOK-001）"]
    n2["蔵書（DATA-BOOK-002）"]
    n1 -->|対象（多対一）| n2
```

*読み方　矢印は参照する側から参照先へ向かい、ラベルは参照する項目名や関係の種類を表す。*

<details>
<summary>生成元の仕様リビジョン</summary>

8e34fd59b96c9d31f5360fd947107bd84e760dd4473780c49d2d62d1d65d0bd2

</details>

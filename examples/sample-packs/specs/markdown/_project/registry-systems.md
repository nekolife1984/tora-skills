<!-- TORA build -->

# 外部システム登録簿

[← 仕様目次へ戻る](../../spec.md)

生成物につき編集禁止。正本は specs/yaml/external_systems.yaml である。

## 連携構成図

```mermaid
flowchart TD
    n1["通知の送信（IF-BOOK-001）"]
    n2["配信サービス"]
    n1 -->|送信先| n2
```
*読み方　矢印はインターフェースから参加する外部システムへ向かい、ラベルは役割を表す。*

| 名前 | 用途 | 連絡先 | 状態 | 関係するインターフェース |
|---|---|---|---|---|
| <a id="配信サービス"></a>配信サービス | 受取通知の配信 | 配信窓口 | 変更対象外 | [通知の送信（IF-BOOK-001）](../items/IF-BOOK-001.md) |

<details>
<summary>生成元の仕様リビジョン</summary>

58c8ba218973b6c544bc153625e2d3a98db84d3e193f93434f54c23df0daebbd

</details>

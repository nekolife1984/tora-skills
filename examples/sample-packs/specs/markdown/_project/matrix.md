<!-- TORA build -->

# トレーサビリティ対応表

[← 仕様目次へ戻る](../../spec.md)

生成物につき編集禁止。各項目へテストが到達しているかと、項目同士の直接の参照を集めたページである。

## テスト到達

| 項目 | 到達区分 | TEST | 削除されたTEST |
|---|---|---|---|
| [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) | 接続あり・承認未確認 | [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) | なし |
| [蔵書（DATA-BOOK-002）](../items/DATA-BOOK-002.md) | 接続あり・承認未確認 | [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) | なし |
| [予約登録処理（DDES-BOOK-001）](../items/DDES-BOOK-001.md) | TEST未接続 | なし | なし |
| [予約通知の送信時刻（DEC-BOOK-001）](../items/DEC-BOOK-001.md) | TEST未接続 | なし | なし |
| [予約サービスの配備（DEP-BOOK-001）](../items/DEP-BOOK-001.md) | TEST未接続 | なし | なし |
| [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) | TEST未接続 | なし | なし |
| [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) | 接続あり・承認未確認 | [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) | なし |
| [通知の送信（IF-BOOK-001）](../items/IF-BOOK-001.md) | TEST未接続 | なし | なし |
| [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) | TEST未接続 | なし | なし |
| [予約応答時間（NFR-BOOK-001）](../items/NFR-BOOK-001.md) | TEST未接続 | なし | なし |
| [通知の復旧（OPS-BOOK-001）](../items/OPS-BOOK-001.md) | TEST未接続 | なし | なし |
| [予約テーブル（PDATA-BOOK-001）](../items/PDATA-BOOK-001.md) | TEST未接続 | なし | なし |
| [予約照会の権限（PERM-BOOK-001）](../items/PERM-BOOK-001.md) | TEST未接続 | なし | なし |
| [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) | 接続あり・承認未確認 | [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) | なし |
| [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) | 接続あり・承認未確認 | [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) | なし |
| [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) | 接続あり・承認未確認 | [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) | なし |
| [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) | 接続あり・承認未確認 | [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) | なし |
| [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) | 接続あり・承認未確認 | [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) | なし |
| [予約の状態（STATE-BOOK-001）](../items/STATE-BOOK-001.md) | TEST未接続 | なし | なし |

- 接続あり・承認未確認　変更対象外のテストがあり、承認は確認できていません。
- TEST未接続　この項目につながるテストがありません。

## 直接の参照

| 項目 | 関係 | 参照先 |
|---|---|---|
| [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) | 相手 | [蔵書（DATA-BOOK-002）](../items/DATA-BOOK-002.md) |
| [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) | 満たす要件 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) |
| [蔵書（DATA-BOOK-002）](../items/DATA-BOOK-002.md) | 満たす要件 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) |
| [予約登録処理（DDES-BOOK-001）](../items/DDES-BOOK-001.md) | 詳細化する設計 | [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) |
| [予約登録処理（DDES-BOOK-001）](../items/DDES-BOOK-001.md) | 利用 | [予約テーブル（PDATA-BOOK-001）](../items/PDATA-BOOK-001.md) |
| [予約サービスの配備（DEP-BOOK-001）](../items/DEP-BOOK-001.md) | 根拠 | [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) |
| [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) | 利用 | [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) |
| [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) | 根拠 | [予約応答時間（NFR-BOOK-001）](../items/NFR-BOOK-001.md) |
| [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) | 実現する仕様 | [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) |
| [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) | 満たす要件 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) |
| [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) | 画面 | [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) |
| [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) | 画面 | [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) |
| [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) | 仕様 | [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) |
| [通知の送信（IF-BOOK-001）](../items/IF-BOOK-001.md) | 満たす要件 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) |
| [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) | 根拠 | [予約通知の送信時刻（DEC-BOOK-001）](../items/DEC-BOOK-001.md) |
| [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) | 満たす要件 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) |
| [予約応答時間（NFR-BOOK-001）](../items/NFR-BOOK-001.md) | 満たす要件 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) |
| [通知の復旧（OPS-BOOK-001）](../items/OPS-BOOK-001.md) | 根拠 | [予約サービスの配備（DEP-BOOK-001）](../items/DEP-BOOK-001.md) |
| [通知の復旧（OPS-BOOK-001）](../items/OPS-BOOK-001.md) | 根拠 | [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) |
| [予約テーブル（PDATA-BOOK-001）](../items/PDATA-BOOK-001.md) | 実現する論理データ | [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) |
| [予約照会の権限（PERM-BOOK-001）](../items/PERM-BOOK-001.md) | 対象 | [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) |
| [予約照会の権限（PERM-BOOK-001）](../items/PERM-BOOK-001.md) | 適用方針 | [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) |
| [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) | 適用方針 | [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) |
| [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) | 遷移先 | [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) |
| [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) | 呼び出し先 | [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) |
| [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) | 実現する仕様 | [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) |
| [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) | 満たす要件 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) |
| [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) | 遷移先 | [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) |
| [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) | 根拠 | [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) |
| [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) | 満たす要件 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) |
| [予約の状態（STATE-BOOK-001）](../items/STATE-BOOK-001.md) | 対象エンティティ | [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) |
| [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) | 検証対象 | [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) |
| [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) | 検証対象 | [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) |

## 繋がり図

```mermaid
flowchart TD
    n1["予約（DATA-BOOK-001）"]
    n2["蔵書（DATA-BOOK-002）"]
    n3["図書の予約（REQ-BOOK-001）"]
    n4["予約登録処理（DDES-BOOK-001）"]
    n5["予約サービス（DES-BOOK-001）"]
    n6["予約テーブル（PDATA-BOOK-001）"]
    n7["予約サービスの配備（DEP-BOOK-001）"]
    n8["受取通知（JOB-BOOK-001）"]
    n9["予約応答時間（NFR-BOOK-001）"]
    n10["予約受付（SPEC-BOOK-001）"]
    n11["予約手続き（FLOW-BOOK-001）"]
    n12["図書選択（SCR-BOOK-001）"]
    n13["予約確認（SCR-BOOK-002）"]
    n14["通知の送信（IF-BOOK-001）"]
    n15["予約通知の送信時刻（DEC-BOOK-001）"]
    n16["通知の復旧（OPS-BOOK-001）"]
    n17["予約照会の権限（PERM-BOOK-001）"]
    n18["予約情報の保護（POL-BOOK-001）"]
    n19["予約の状態（STATE-BOOK-001）"]
    n20["予約の確認（TEST-BOOK-001）"]
    n1 -->|相手| n2
    n1 -->|満たす要件| n3
    n2 -->|満たす要件| n3
    n4 -->|詳細化する設計| n5
    n4 -->|利用| n6
    n7 -->|根拠| n8
    n5 -->|利用| n1
    n5 -->|根拠| n9
    n5 -->|実現する仕様| n10
    n11 -->|満たす要件| n3
    n11 -->|画面| n12
    n11 -->|画面| n13
    n11 -->|仕様| n10
    n14 -->|満たす要件| n3
    n8 -->|根拠| n15
    n8 -->|満たす要件| n3
    n9 -->|満たす要件| n3
    n16 -->|根拠| n7
    n16 -->|根拠| n8
    n6 -->|実現する論理データ| n1
    n17 -->|対象| n1
    n17 -->|適用方針| n18
    n3 -->|適用方針| n18
    n12 -->|遷移先| n13
    n12 -->|呼び出し先、実現する仕様| n10
    n13 -->|満たす要件| n3
    n13 -->|遷移先| n12
    n10 -->|根拠| n1
    n10 -->|満たす要件| n3
    n19 -->|対象エンティティ| n1
    n20 -->|検証対象| n11
    n20 -->|検証対象| n10
```

*読み方　矢印は参照する側から参照先へ向かい、ラベルは関係の種類を表す。*

<details>
<summary>生成元の仕様リビジョン</summary>

8e34fd59b96c9d31f5360fd947107bd84e760dd4473780c49d2d62d1d65d0bd2

</details>

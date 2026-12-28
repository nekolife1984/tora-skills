<!-- TORA build -->

# 繋がり図

[← 仕様目次へ戻る](../../spec.md)

生成物につき編集禁止。項目と登録簿の繋がり全体と、上流から下流への経路を集めたページである。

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
    n15["エラー登録簿：DUPLICATE"]
    n16["外部システム登録簿：配信サービス"]
    n17["予約通知の送信時刻（DEC-BOOK-001）"]
    n18["カレンダー登録簿：開館日"]
    n19["ログ登録簿：配信失敗"]
    n20["通知登録簿：受取案内"]
    n21["指標登録簿：受付時間"]
    n22["通知の復旧（OPS-BOOK-001）"]
    n23["予約照会の権限（PERM-BOOK-001）"]
    n24["予約情報の保護（POL-BOOK-001）"]
    n25["用語集：取り置き"]
    n26["パラメータ：保管日数"]
    n27["デザイン登録簿：操作色"]
    n28["予約の状態（STATE-BOOK-001）"]
    n29["予約の確認（TEST-BOOK-001）"]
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
    n14 -->|エラー| n15
    n14 -->|外部システム| n16
    n8 -->|根拠| n17
    n8 -->|満たす要件| n3
    n8 -->|カレンダー| n18
    n8 -->|ログ| n19
    n8 -->|通知| n20
    n9 -->|満たす要件| n3
    n9 -->|計測指標| n21
    n22 -->|根拠| n7
    n22 -->|根拠| n8
    n22 -->|ログ| n19
    n22 -->|通知| n20
    n6 -->|実現する論理データ| n1
    n23 -->|対象| n1
    n23 -->|適用方針| n24
    n3 -->|適用方針| n24
    n3 -->|用語| n25
    n3 -->|パラメータ| n26
    n12 -->|遷移先| n13
    n12 -->|呼び出し先、実現する仕様| n10
    n12 -->|デザイントークン| n27
    n13 -->|満たす要件| n3
    n13 -->|遷移先| n12
    n10 -->|根拠| n1
    n10 -->|満たす要件| n3
    n10 -->|エラー| n15
    n28 -->|対象エンティティ| n1
    n29 -->|検証対象| n11
    n29 -->|検証対象| n10
```

*読み方　矢印は参照する側から参照先へ向かい、ラベルは関係の種類を表す。登録簿の行もノードになる。*

## 下流への経路

| 距離 | 経路 |
|---|---|
| 直接 | [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) |
| 直接 | [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約テーブル（PDATA-BOOK-001）](../items/PDATA-BOOK-001.md) |
| 直接 | [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約照会の権限（PERM-BOOK-001）](../items/PERM-BOOK-001.md) |
| 直接 | [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) |
| 直接 | [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約の状態（STATE-BOOK-001）](../items/STATE-BOOK-001.md) |
| 直接 | [蔵書（DATA-BOOK-002）](../items/DATA-BOOK-002.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) |
| 直接 | [予約通知の送信時刻（DEC-BOOK-001）](../items/DEC-BOOK-001.md) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) |
| 直接 | [予約サービスの配備（DEP-BOOK-001）](../items/DEP-BOOK-001.md) → [通知の復旧（OPS-BOOK-001）](../items/OPS-BOOK-001.md) |
| 直接 | [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) → [予約登録処理（DDES-BOOK-001）](../items/DDES-BOOK-001.md) |
| 直接 | [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) → [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) |
| 直接 | [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) → [予約サービスの配備（DEP-BOOK-001）](../items/DEP-BOOK-001.md) |
| 直接 | [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) → [通知の復旧（OPS-BOOK-001）](../items/OPS-BOOK-001.md) |
| 直接 | [予約応答時間（NFR-BOOK-001）](../items/NFR-BOOK-001.md) → [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) |
| 直接 | [予約テーブル（PDATA-BOOK-001）](../items/PDATA-BOOK-001.md) → [予約登録処理（DDES-BOOK-001）](../items/DDES-BOOK-001.md) |
| 直接 | [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) → [予約照会の権限（PERM-BOOK-001）](../items/PERM-BOOK-001.md) |
| 直接 | [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) |
| 直接 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) |
| 直接 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [蔵書（DATA-BOOK-002）](../items/DATA-BOOK-002.md) |
| 直接 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) |
| 直接 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [通知の送信（IF-BOOK-001）](../items/IF-BOOK-001.md) |
| 直接 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) |
| 直接 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約応答時間（NFR-BOOK-001）](../items/NFR-BOOK-001.md) |
| 直接 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) |
| 直接 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) |
| 直接 | [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) → [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) |
| 直接 | [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) → [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) |
| 直接 | [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) → [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) |
| 直接 | [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) → [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) |
| 直接 | [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) → [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) |
| 直接 | [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) → [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) |
| 直接 | [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) → [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) |
| 直接 | [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) → [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) |
| 直接 | [カレンダー登録簿：開館日](registry-calendars.md#開館日) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) |
| 直接 | [デザイン登録簿：操作色](registry-design.md#操作色) → [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) |
| 直接 | [エラー登録簿：DUPLICATE](registry-errors.md#duplicate) → [通知の送信（IF-BOOK-001）](../items/IF-BOOK-001.md) |
| 直接 | [エラー登録簿：DUPLICATE](registry-errors.md#duplicate) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) |
| 直接 | [外部システム登録簿：配信サービス](registry-systems.md#配信サービス) → [通知の送信（IF-BOOK-001）](../items/IF-BOOK-001.md) |
| 直接 | [用語集：取り置き](registry-glossary.md#取り置き) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) |
| 直接 | [ログ登録簿：配信失敗](registry-logs.md#配信失敗) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) |
| 直接 | [ログ登録簿：配信失敗](registry-logs.md#配信失敗) → [通知の復旧（OPS-BOOK-001）](../items/OPS-BOOK-001.md) |
| 直接 | [指標登録簿：受付時間](registry-metrics.md#受付時間) → [予約応答時間（NFR-BOOK-001）](../items/NFR-BOOK-001.md) |
| 直接 | [通知登録簿：受取案内](registry-notifications.md#受取案内) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) |
| 直接 | [通知登録簿：受取案内](registry-notifications.md#受取案内) → [通知の復旧（OPS-BOOK-001）](../items/OPS-BOOK-001.md) |
| 直接 | [パラメータ：保管日数](registry-params.md#保管日数) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) |
| 間接 | [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) → [予約登録処理（DDES-BOOK-001）](../items/DDES-BOOK-001.md) |
| 間接 | [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) → [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) |
| 間接 | [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) → [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) |
| 間接 | [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) → [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) → [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) |
| 間接 | [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) → [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) |
| 間接 | [蔵書（DATA-BOOK-002）](../items/DATA-BOOK-002.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) |
| 間接 | [蔵書（DATA-BOOK-002）](../items/DATA-BOOK-002.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) → [予約登録処理（DDES-BOOK-001）](../items/DDES-BOOK-001.md) |
| 間接 | [蔵書（DATA-BOOK-002）](../items/DATA-BOOK-002.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約テーブル（PDATA-BOOK-001）](../items/PDATA-BOOK-001.md) |
| 間接 | [蔵書（DATA-BOOK-002）](../items/DATA-BOOK-002.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約照会の権限（PERM-BOOK-001）](../items/PERM-BOOK-001.md) |
| 間接 | [蔵書（DATA-BOOK-002）](../items/DATA-BOOK-002.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) |
| 間接 | [蔵書（DATA-BOOK-002）](../items/DATA-BOOK-002.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) → [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) |
| 間接 | [蔵書（DATA-BOOK-002）](../items/DATA-BOOK-002.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) → [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) |
| 間接 | [蔵書（DATA-BOOK-002）](../items/DATA-BOOK-002.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) → [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) → [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) |
| 間接 | [蔵書（DATA-BOOK-002）](../items/DATA-BOOK-002.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) → [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) |
| 間接 | [蔵書（DATA-BOOK-002）](../items/DATA-BOOK-002.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約の状態（STATE-BOOK-001）](../items/STATE-BOOK-001.md) |
| 間接 | [予約通知の送信時刻（DEC-BOOK-001）](../items/DEC-BOOK-001.md) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) → [予約サービスの配備（DEP-BOOK-001）](../items/DEP-BOOK-001.md) |
| 間接 | [予約通知の送信時刻（DEC-BOOK-001）](../items/DEC-BOOK-001.md) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) → [通知の復旧（OPS-BOOK-001）](../items/OPS-BOOK-001.md) |
| 間接 | [予約応答時間（NFR-BOOK-001）](../items/NFR-BOOK-001.md) → [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) → [予約登録処理（DDES-BOOK-001）](../items/DDES-BOOK-001.md) |
| 間接 | [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) |
| 間接 | [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) |
| 間接 | [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) → [予約登録処理（DDES-BOOK-001）](../items/DDES-BOOK-001.md) |
| 間接 | [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約テーブル（PDATA-BOOK-001）](../items/PDATA-BOOK-001.md) |
| 間接 | [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約の状態（STATE-BOOK-001）](../items/STATE-BOOK-001.md) |
| 間接 | [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [蔵書（DATA-BOOK-002）](../items/DATA-BOOK-002.md) |
| 間接 | [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) |
| 間接 | [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) → [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) |
| 間接 | [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [通知の送信（IF-BOOK-001）](../items/IF-BOOK-001.md) |
| 間接 | [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) |
| 間接 | [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) → [予約サービスの配備（DEP-BOOK-001）](../items/DEP-BOOK-001.md) |
| 間接 | [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) → [通知の復旧（OPS-BOOK-001）](../items/OPS-BOOK-001.md) |
| 間接 | [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約応答時間（NFR-BOOK-001）](../items/NFR-BOOK-001.md) |
| 間接 | [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) |
| 間接 | [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) → [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) |
| 間接 | [予約情報の保護（POL-BOOK-001）](../items/POL-BOOK-001.md) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) |
| 間接 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) |
| 間接 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) → [予約登録処理（DDES-BOOK-001）](../items/DDES-BOOK-001.md) |
| 間接 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約テーブル（PDATA-BOOK-001）](../items/PDATA-BOOK-001.md) |
| 間接 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約照会の権限（PERM-BOOK-001）](../items/PERM-BOOK-001.md) |
| 間接 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約の状態（STATE-BOOK-001）](../items/STATE-BOOK-001.md) |
| 間接 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) → [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) |
| 間接 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) → [予約サービスの配備（DEP-BOOK-001）](../items/DEP-BOOK-001.md) |
| 間接 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) → [通知の復旧（OPS-BOOK-001）](../items/OPS-BOOK-001.md) |
| 間接 | [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) → [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) |
| 間接 | [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) → [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) → [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) |
| 間接 | [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) → [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) → [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) |
| 間接 | [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) → [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) → [予約登録処理（DDES-BOOK-001）](../items/DDES-BOOK-001.md) |
| 間接 | [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) → [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) → [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) |
| 間接 | [カレンダー登録簿：開館日](registry-calendars.md#開館日) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) → [予約サービスの配備（DEP-BOOK-001）](../items/DEP-BOOK-001.md) |
| 間接 | [カレンダー登録簿：開館日](registry-calendars.md#開館日) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) → [通知の復旧（OPS-BOOK-001）](../items/OPS-BOOK-001.md) |
| 間接 | [デザイン登録簿：操作色](registry-design.md#操作色) → [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) → [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) |
| 間接 | [デザイン登録簿：操作色](registry-design.md#操作色) → [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) → [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) → [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) |
| 間接 | [デザイン登録簿：操作色](registry-design.md#操作色) → [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) → [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) |
| 間接 | [エラー登録簿：DUPLICATE](registry-errors.md#duplicate) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) → [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) |
| 間接 | [エラー登録簿：DUPLICATE](registry-errors.md#duplicate) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) → [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) → [予約登録処理（DDES-BOOK-001）](../items/DDES-BOOK-001.md) |
| 間接 | [エラー登録簿：DUPLICATE](registry-errors.md#duplicate) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) → [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) |
| 間接 | [エラー登録簿：DUPLICATE](registry-errors.md#duplicate) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) → [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) |
| 間接 | [エラー登録簿：DUPLICATE](registry-errors.md#duplicate) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) → [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) → [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) |
| 間接 | [エラー登録簿：DUPLICATE](registry-errors.md#duplicate) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) → [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) |
| 間接 | [用語集：取り置き](registry-glossary.md#取り置き) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) |
| 間接 | [用語集：取り置き](registry-glossary.md#取り置き) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) |
| 間接 | [用語集：取り置き](registry-glossary.md#取り置き) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) → [予約登録処理（DDES-BOOK-001）](../items/DDES-BOOK-001.md) |
| 間接 | [用語集：取り置き](registry-glossary.md#取り置き) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約テーブル（PDATA-BOOK-001）](../items/PDATA-BOOK-001.md) |
| 間接 | [用語集：取り置き](registry-glossary.md#取り置き) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約照会の権限（PERM-BOOK-001）](../items/PERM-BOOK-001.md) |
| 間接 | [用語集：取り置き](registry-glossary.md#取り置き) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約の状態（STATE-BOOK-001）](../items/STATE-BOOK-001.md) |
| 間接 | [用語集：取り置き](registry-glossary.md#取り置き) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [蔵書（DATA-BOOK-002）](../items/DATA-BOOK-002.md) |
| 間接 | [用語集：取り置き](registry-glossary.md#取り置き) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) |
| 間接 | [用語集：取り置き](registry-glossary.md#取り置き) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) → [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) |
| 間接 | [用語集：取り置き](registry-glossary.md#取り置き) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [通知の送信（IF-BOOK-001）](../items/IF-BOOK-001.md) |
| 間接 | [用語集：取り置き](registry-glossary.md#取り置き) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) |
| 間接 | [用語集：取り置き](registry-glossary.md#取り置き) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) → [予約サービスの配備（DEP-BOOK-001）](../items/DEP-BOOK-001.md) |
| 間接 | [用語集：取り置き](registry-glossary.md#取り置き) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) → [通知の復旧（OPS-BOOK-001）](../items/OPS-BOOK-001.md) |
| 間接 | [用語集：取り置き](registry-glossary.md#取り置き) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約応答時間（NFR-BOOK-001）](../items/NFR-BOOK-001.md) |
| 間接 | [用語集：取り置き](registry-glossary.md#取り置き) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) |
| 間接 | [用語集：取り置き](registry-glossary.md#取り置き) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) → [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) |
| 間接 | [用語集：取り置き](registry-glossary.md#取り置き) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) |
| 間接 | [ログ登録簿：配信失敗](registry-logs.md#配信失敗) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) → [予約サービスの配備（DEP-BOOK-001）](../items/DEP-BOOK-001.md) |
| 間接 | [指標登録簿：受付時間](registry-metrics.md#受付時間) → [予約応答時間（NFR-BOOK-001）](../items/NFR-BOOK-001.md) → [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) |
| 間接 | [指標登録簿：受付時間](registry-metrics.md#受付時間) → [予約応答時間（NFR-BOOK-001）](../items/NFR-BOOK-001.md) → [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) → [予約登録処理（DDES-BOOK-001）](../items/DDES-BOOK-001.md) |
| 間接 | [通知登録簿：受取案内](registry-notifications.md#受取案内) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) → [予約サービスの配備（DEP-BOOK-001）](../items/DEP-BOOK-001.md) |
| 間接 | [パラメータ：保管日数](registry-params.md#保管日数) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) |
| 間接 | [パラメータ：保管日数](registry-params.md#保管日数) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) |
| 間接 | [パラメータ：保管日数](registry-params.md#保管日数) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約サービス（DES-BOOK-001）](../items/DES-BOOK-001.md) → [予約登録処理（DDES-BOOK-001）](../items/DDES-BOOK-001.md) |
| 間接 | [パラメータ：保管日数](registry-params.md#保管日数) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約テーブル（PDATA-BOOK-001）](../items/PDATA-BOOK-001.md) |
| 間接 | [パラメータ：保管日数](registry-params.md#保管日数) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約照会の権限（PERM-BOOK-001）](../items/PERM-BOOK-001.md) |
| 間接 | [パラメータ：保管日数](registry-params.md#保管日数) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約（DATA-BOOK-001）](../items/DATA-BOOK-001.md) → [予約の状態（STATE-BOOK-001）](../items/STATE-BOOK-001.md) |
| 間接 | [パラメータ：保管日数](registry-params.md#保管日数) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [蔵書（DATA-BOOK-002）](../items/DATA-BOOK-002.md) |
| 間接 | [パラメータ：保管日数](registry-params.md#保管日数) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) |
| 間接 | [パラメータ：保管日数](registry-params.md#保管日数) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約手続き（FLOW-BOOK-001）](../items/FLOW-BOOK-001.md) → [予約の確認（TEST-BOOK-001）](../items/TEST-BOOK-001.md) |
| 間接 | [パラメータ：保管日数](registry-params.md#保管日数) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [通知の送信（IF-BOOK-001）](../items/IF-BOOK-001.md) |
| 間接 | [パラメータ：保管日数](registry-params.md#保管日数) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) |
| 間接 | [パラメータ：保管日数](registry-params.md#保管日数) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) → [予約サービスの配備（DEP-BOOK-001）](../items/DEP-BOOK-001.md) |
| 間接 | [パラメータ：保管日数](registry-params.md#保管日数) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [受取通知（JOB-BOOK-001）](../items/JOB-BOOK-001.md) → [通知の復旧（OPS-BOOK-001）](../items/OPS-BOOK-001.md) |
| 間接 | [パラメータ：保管日数](registry-params.md#保管日数) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約応答時間（NFR-BOOK-001）](../items/NFR-BOOK-001.md) |
| 間接 | [パラメータ：保管日数](registry-params.md#保管日数) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) |
| 間接 | [パラメータ：保管日数](registry-params.md#保管日数) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約確認（SCR-BOOK-002）](../items/SCR-BOOK-002.md) → [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md) |
| 間接 | [パラメータ：保管日数](registry-params.md#保管日数) → [図書の予約（REQ-BOOK-001）](../items/REQ-BOOK-001.md) → [予約受付（SPEC-BOOK-001）](../items/SPEC-BOOK-001.md) |

<details>
<summary>生成元の仕様リビジョン</summary>

8e34fd59b96c9d31f5360fd947107bd84e760dd4473780c49d2d62d1d65d0bd2

</details>

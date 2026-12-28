---
generated: TORA build
id: PERM-BOOK-001
title: 予約照会の権限
type: permission
domain: BOOK
status: 変更対象外
tags:
- tora/permission
upstream:
- DATA-BOOK-001
- POL-BOOK-001
---

# 予約照会の権限

> 識別: 図書予約｜ID: PERM-BOOK-001｜状態: 変更対象外
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../spec.md)

変更対象外は、現在の変更提案で追加・更新・削除の対象になっていない項目です。

← 前の仕様書（非機能要件）: [予約応答時間（NFR-BOOK-001）](NFR-BOOK-001.md)　｜　→ 次の仕様書（状態遷移）: [予約の状態（STATE-BOOK-001）](STATE-BOOK-001.md)

## 概要

利用者による予約照会を制御する。

**理由**: 他の利用者の情報を保護する。

## 基本情報
| 項目 | 内容 |
|---|---|
| 種別 | 権限 |
| ドメイン | 図書 |
| 状態 | 変更対象外 |

## 役割
| 名前 | 概要 |
|---|---|
| 利用者 | 図書館の登録利用者 |

## 権限表
| 対象 | 利用者 |
|---|---|
| [予約（DATA-BOOK-001）](DATA-BOOK-001.md) | 許可（照会）（本人の予約） |

## 上流・下流

### 上流

- 論理データ: [予約（DATA-BOOK-001）](DATA-BOOK-001.md)（対象）
- 方針: [予約情報の保護（POL-BOOK-001）](POL-BOOK-001.md)（適用方針）

---

← 前の仕様書（非機能要件）: [予約応答時間（NFR-BOOK-001）](NFR-BOOK-001.md)　｜　→ 次の仕様書（状態遷移）: [予約の状態（STATE-BOOK-001）](STATE-BOOK-001.md)

<details>
<summary>生成元の仕様リビジョン</summary>

8e34fd59b96c9d31f5360fd947107bd84e760dd4473780c49d2d62d1d65d0bd2

</details>

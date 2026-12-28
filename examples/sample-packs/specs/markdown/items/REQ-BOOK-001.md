---
generated: TORA build
id: REQ-BOOK-001
title: 図書の予約
type: requirement
domain: BOOK
status: 変更対象外
tags:
- tora/requirement
upstream:
- POL-BOOK-001
downstream:
- DATA-BOOK-001
- DATA-BOOK-002
- FLOW-BOOK-001
- IF-BOOK-001
- JOB-BOOK-001
- NFR-BOOK-001
- SCR-BOOK-002
- SPEC-BOOK-001
---

# 図書の予約

> 識別: 図書予約｜ID: REQ-BOOK-001｜状態: 変更対象外
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../spec.md)

変更対象外は、現在の変更提案で追加・更新・削除の対象になっていない項目です。

→ 次の仕様書（仕様）: [予約受付（SPEC-BOOK-001）](SPEC-BOOK-001.md)

## 概要

利用者が図書を予約し、受取可能になったら通知を受け取る。

**理由**: 来館前に[取り置き](../_project/registry-glossary.md#取り置き)を確認できるようにする。

## 基本情報
| 項目 | 内容 |
|---|---|
| 種別 | 要件 |
| ドメイン | 図書 |
| 状態 | 変更対象外 |
| 優先度 | 必須 |

## 用語
| 用語 | 定義 |
|---|---|
| [取り置き](../_project/registry-glossary.md#取り置き) | 予約された図書を受取まで保管すること。 |

## パラメータ
| 名前 | 値 | 単位 |
|---|---|---|
| [保管日数](../_project/registry-params.md#保管日数) | 7 | 日 |

## 上流・下流

### 上流

- 方針: [予約情報の保護（POL-BOOK-001）](POL-BOOK-001.md)（適用方針）

### 下流

- フロー: [予約手続き（FLOW-BOOK-001）](FLOW-BOOK-001.md)（満たす要件）
- 仕様: [予約受付（SPEC-BOOK-001）](SPEC-BOOK-001.md)（満たす要件）
- 画面: [予約確認（SCR-BOOK-002）](SCR-BOOK-002.md)（満たす要件）
- インターフェース: [通知の送信（IF-BOOK-001）](IF-BOOK-001.md)（満たす要件）
- 論理データ: [予約（DATA-BOOK-001）](DATA-BOOK-001.md)（満たす要件）
- 論理データ: [蔵書（DATA-BOOK-002）](DATA-BOOK-002.md)（満たす要件）
- 非機能要件: [予約応答時間（NFR-BOOK-001）](NFR-BOOK-001.md)（満たす要件）
- ジョブ: [受取通知（JOB-BOOK-001）](JOB-BOOK-001.md)（満たす要件）

---

→ 次の仕様書（仕様）: [予約受付（SPEC-BOOK-001）](SPEC-BOOK-001.md)

<details>
<summary>生成元の仕様リビジョン</summary>

58c8ba218973b6c544bc153625e2d3a98db84d3e193f93434f54c23df0daebbd

</details>

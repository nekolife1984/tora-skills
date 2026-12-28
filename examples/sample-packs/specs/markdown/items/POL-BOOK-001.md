---
generated: TORA build
id: POL-BOOK-001
title: 予約情報の保護
type: policy
domain: BOOK
status: 変更対象外
tags:
- tora/policy
downstream:
- PERM-BOOK-001
- REQ-BOOK-001
---

# 予約情報の保護

> 識別: 図書予約｜ID: POL-BOOK-001｜状態: 変更対象外
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../spec.md)

変更対象外は、現在の変更提案で追加・更新・削除の対象になっていない項目です。

← 前の仕様書（テスト）: [予約の確認（TEST-BOOK-001）](TEST-BOOK-001.md)

## 概要

予約情報を本人に限定して開示する。

**理由**: 読書履歴の漏えいを防ぐ。

## 基本情報
| 項目 | 内容 |
|---|---|
| 種別 | 方針 |
| ドメイン | 図書 |
| 状態 | 変更対象外 |
| 適用範囲 | 予約照会 |

## 方針の本文
利用者には本人の予約だけを表示する。

## 上流・下流

### 下流

- 要件: [図書の予約（REQ-BOOK-001）](REQ-BOOK-001.md)（適用方針）
- 権限: [予約照会の権限（PERM-BOOK-001）](PERM-BOOK-001.md)（適用方針）

---

← 前の仕様書（テスト）: [予約の確認（TEST-BOOK-001）](TEST-BOOK-001.md)

<details>
<summary>生成元の仕様リビジョン</summary>

58c8ba218973b6c544bc153625e2d3a98db84d3e193f93434f54c23df0daebbd

</details>

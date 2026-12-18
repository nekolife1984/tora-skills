---
id: TEST-AUTH-005
title: 認証DBの復元演習の確認
type: test
domain: auth
component: common
status: approved
version: 1.0
created: 2026-11-20
updated: 2026-11-21
approved_by: sample-reviewer
approved_at: 2026-11-20
tags:
- auth
- test
- operation
- tora/test
upstream:
- OPS-AUTH-001
---

# 認証DBの復元演習の確認

> 識別: サンプル認証システム｜ID: TEST-AUTH-005｜版: 1.0｜更新日: 2026-11-21｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../index.md)

← 前の仕様書（テスト仕様）: [デプロイと切り戻しの確認（TEST-AUTH-004）](TEST-AUTH-004.md)　｜　→ 次の仕様書（テスト仕様）: [ジョブと権限と状態遷移の確認（TEST-AUTH-006）](TEST-AUTH-006.md)

## 概要

[OPS-AUTH-001](../../operations/auth/OPS-AUTH-001.md) の復元手順どおりに予備環境へ復元し、データの整合性とログインの確認まで行えることを演習で確認する。

**理由**: 復元は手順書があるだけでは不十分で、実際に完了判定まで到達できることを演習で確かめる必要があるためである。

## 基本情報
| 項目 | 内容 |
|---|---|
| 対象 | [OPS-AUTH-001](../../operations/auth/OPS-AUTH-001.md) |
| 種別 | 受け入れ |
| 自動化 | 未実施 |

## 事前条件
- 復元可能なバックアップと予備環境が用意されている

## 手順
| 番号 | 行うこと | 期待結果 |
|---|---|---|
| 1 | 障害発生直前の復元点を選び、予備環境へ復元 | 復元がエラーなく完了する |
| 2 | ユーザー件数と失敗回数のデータを確認 | 復元時点の内容と一致する |
| 3 | 予備環境でログインを試行 | 正常にログインできる |

## 関係

### 上位

- 運用仕様: [認証DBのポイントインタイム復元（OPS-AUTH-001）](../../operations/auth/OPS-AUTH-001.md)

---

← 前の仕様書（テスト仕様）: [デプロイと切り戻しの確認（TEST-AUTH-004）](TEST-AUTH-004.md)　｜　→ 次の仕様書（テスト仕様）: [ジョブと権限と状態遷移の確認（TEST-AUTH-006）](TEST-AUTH-006.md)

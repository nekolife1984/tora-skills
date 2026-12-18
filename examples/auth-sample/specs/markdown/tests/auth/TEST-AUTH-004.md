---
id: TEST-AUTH-004
title: デプロイと切り戻しの確認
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
- deployment
- tora/test
upstream:
- DEP-AUTH-001
---

# デプロイと切り戻しの確認

> 識別: サンプル認証システム｜ID: TEST-AUTH-004｜版: 1.0｜更新日: 2026-11-21｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../index.md)

← 前の仕様書（テスト仕様）: [ログイン画面の表示と遷移の確認（TEST-AUTH-003）](../frontend/TEST-AUTH-003.md)　｜　→ 次の仕様書（テスト仕様）: [認証DBの復元演習の確認（TEST-AUTH-005）](TEST-AUTH-005.md)

## 概要

[DEP-AUTH-001](../../deployments/auth/DEP-AUTH-001.md) の昇格の進み方と、異常検知による停止と、切り戻しを確認する。

**理由**: パイプラインが正常終了することだけでは、停止条件と切り戻しの誤りを検出できないためである。

## 基本情報
| 項目 | 内容 |
|---|---|
| 対象 | [DEP-AUTH-001](../../deployments/auth/DEP-AUTH-001.md) |
| 種別 | 受け入れ |
| 自動化 | 未実施 |

## 事前条件
- 検証環境と本番の予備環境が用意されている

## 手順
| 番号 | 行うこと | 期待結果 |
|---|---|---|
| 1 | 自動テストが失敗する版を検証環境へ配置 | 昇格が停止し、本番へ進まない |
| 2 | 正常な版を本番の予備環境へ配置し、エラー率が1%以上になる状態を作る | 向き先の切り替えに進まない |
| 3 | 向き先を切り替えた後にログインできない障害を発生させ、切り戻しを行う | 旧版でログインが正常に行える |

## 関係

### 上位

- デプロイ・環境仕様: [認証サービスのデプロイ（DEP-AUTH-001）](../../deployments/auth/DEP-AUTH-001.md)

---

← 前の仕様書（テスト仕様）: [ログイン画面の表示と遷移の確認（TEST-AUTH-003）](../frontend/TEST-AUTH-003.md)　｜　→ 次の仕様書（テスト仕様）: [認証DBの復元演習の確認（TEST-AUTH-005）](TEST-AUTH-005.md)

---
id: TEST-AUTH-002
title: アカウントロックの確認
type: test
domain: auth
component: backend
status: approved
version: 1.0
created: 2026-11-20
updated: 2026-11-21
approved_by: sample-reviewer
approved_at: 2026-11-20
tags:
- auth
- test
- security
- tora/test
upstream:
- SPEC-AUTH-002
- DES-AUTH-001
- DDES-AUTH-001
- FLOW-AUTH-001
---

# アカウントロックの確認

> 識別: サンプル認証システム｜ID: TEST-AUTH-002｜版: 1.0｜更新日: 2026-11-21｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../index.md)

← 前の仕様書（テスト仕様）: [ログイン成功と失敗の確認（TEST-AUTH-001）](TEST-AUTH-001.md)　｜　→ 次の仕様書（テスト仕様）: [ログイン画面の表示と遷移の確認（TEST-AUTH-003）](../frontend/TEST-AUTH-003.md)

## 概要

[SPEC-AUTH-002](../../specifications/common/auth/SPEC-AUTH-002.md) の[ロック](../../_project/glossary.md#アカウントロック)開始とロック中の拒否を確認する。

**理由**: セキュリティ仕様は境界値の確認が要であるためである。

## 基本情報
| 項目 | 内容 |
|---|---|
| 対象 | [SPEC-AUTH-002](../../specifications/common/auth/SPEC-AUTH-002.md) |
| 種別 | 受け入れ |
| 自動化 | 未実施 |

## 事前条件
- 失敗回数=4 のユーザーが存在する

## 手順
| 番号 | 行うこと | 期待結果 |
|---|---|---|
| 1 | 誤ったパスワードでログイン | AUTH_FAILED、失敗回数=5、ロック開始 |
| 2 | 正しいパスワードでログイン | AUTH_LOCKED |

## 関係

### 上位

- 業務フロー: [アカウントロック対応フロー（FLOW-AUTH-001）](../../flows/auth/FLOW-AUTH-001.md)
- 機能仕様: [アカウントロックの振る舞い（SPEC-AUTH-002）](../../specifications/common/auth/SPEC-AUTH-002.md)（検証する）
- 設計: [AuthService.login（詳細設計）（DDES-AUTH-001）](../../designs/backend/DDES-AUTH-001.md)
- 設計: [認証サービス（バックエンド基本設計）（DES-AUTH-001）](../../designs/backend/DES-AUTH-001.md)

---

← 前の仕様書（テスト仕様）: [ログイン成功と失敗の確認（TEST-AUTH-001）](TEST-AUTH-001.md)　｜　→ 次の仕様書（テスト仕様）: [ログイン画面の表示と遷移の確認（TEST-AUTH-003）](../frontend/TEST-AUTH-003.md)

---
id: TEST-AUTH-003
title: ログイン画面の表示と遷移の確認
type: test
domain: auth
component: frontend
status: approved
version: 1.0
created: 2026-11-20
updated: 2026-11-21
approved_by: sample-reviewer
approved_at: 2026-11-20
tags:
- auth
- test
- frontend
- tora/test
upstream:
- SCR-AUTH-001
- DES-AUTH-002
---

# ログイン画面の表示と遷移の確認

> 識別: サンプル認証システム｜ID: TEST-AUTH-003｜版: 1.0｜更新日: 2026-11-21｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../index.md)

← 前の仕様書（テスト仕様）: [アカウントロックの確認（TEST-AUTH-002）](../auth/TEST-AUTH-002.md)　｜　→ 次の仕様書（テスト仕様）: [デプロイと切り戻しの確認（TEST-AUTH-004）](../auth/TEST-AUTH-004.md)

## 概要

[SCR-AUTH-001](../../specifications/frontend/auth/SCR-AUTH-001.md) のメッセージ表示と画面遷移を確認する。

**理由**: 画面仕様はAPIの結果コードと表示の対応が崩れやすいためである。

## 基本情報
| 項目 | 内容 |
|---|---|
| 対象 | [SCR-AUTH-001](../../specifications/frontend/auth/SCR-AUTH-001.md) |
| 種別 | 受け入れ |
| 自動化 | 未実施 |

## 事前条件
- ログイン画面が表示できる

## 手順
| 番号 | 行うこと | 期待結果 |
|---|---|---|
| 1 | 誤ったパスワードでログイン | AUTH_FAILED のメッセージがログイン画面に表示される |
| 2 | ロック中のアカウントでログイン | AUTH_LOCKED のメッセージが表示される |
| 3 | 正しいパスワードでログイン | ダッシュボード画面へ遷移する |

## 関係

### 上位

- 画面仕様: [ログイン画面（SCR-AUTH-001）](../../specifications/frontend/auth/SCR-AUTH-001.md)（検証する）
- 設計: [ログイン画面（フロントエンド基本設計）（DES-AUTH-002）](../../designs/frontend/DES-AUTH-002.md)

---

← 前の仕様書（テスト仕様）: [アカウントロックの確認（TEST-AUTH-002）](../auth/TEST-AUTH-002.md)　｜　→ 次の仕様書（テスト仕様）: [デプロイと切り戻しの確認（TEST-AUTH-004）](../auth/TEST-AUTH-004.md)

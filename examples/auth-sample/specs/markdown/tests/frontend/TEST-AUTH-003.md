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

> 生成物につき編集禁止。正本は specs/ のYAMLである。

## 目次

- [概要](#概要)
- [基本情報](#基本情報)
- [事前条件](#事前条件)
- [手順](#手順)
- [関係](#関係)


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
| 行うこと | 期待結果 |
|---|---|
| 誤ったパスワードでログイン | AUTH_FAILED のメッセージがログイン画面に表示される |
| ロック中のアカウントでログイン | AUTH_LOCKED のメッセージが表示される |
| 正しいパスワードでログイン | ダッシュボード画面へ遷移する |

## 関係

### 上位

- 画面仕様: [ログイン画面（SCR-AUTH-001）](../../specifications/frontend/auth/SCR-AUTH-001.md)（検証する）
- 設計: [ログイン画面（フロントエンド基本設計）（DES-AUTH-002）](../../designs/frontend/DES-AUTH-002.md)

---
id: TEST-AUTH-001
title: ログイン成功と失敗の確認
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
- tora/test
upstream:
- SPEC-AUTH-001
- IF-AUTH-001
- DES-AUTH-001
- DDES-AUTH-001
---

# ログイン成功と失敗の確認

> 生成物につき編集禁止。正本は specs/ のYAMLである。

## 目次

- [概要](#概要)
- [基本情報](#基本情報)
- [事前条件](#事前条件)
- [手順](#手順)
- [要再確認](#要再確認)
- [関係](#関係)


## 概要

[SPEC-AUTH-001](../../specifications/common/auth/SPEC-AUTH-001.md) の正常系と異常系を確認する。

**理由**: ログインの失敗には失敗回数の増加という副作用があり、応答だけでは確認できないため、正常系と異常系の両方を確認する。

## 基本情報
| 項目 | 内容 |
|---|---|
| 対象 | [SPEC-AUTH-001](../../specifications/common/auth/SPEC-AUTH-001.md) |
| 種別 | 受け入れ |
| 自動化 | 未実施 |

## 事前条件
- 登録済みユーザーが存在する

## 手順
| 行うこと | 期待結果 |
|---|---|
| 正しいパスワードでログイン | result=ok |
| 誤ったパスワードでログイン | AUTH_FAILED、失敗回数が1増える |

## 要再確認
| 変更された上流 | 付いた日 | 起点 |
|---|---|---|
| [SPEC-AUTH-001](../../specifications/common/auth/SPEC-AUTH-001.md) | 2026-11-21 | ears-pattern-introduction |

## 関係

### 上位

- 機能仕様: [ログイン処理の振る舞い（SPEC-AUTH-001）](../../specifications/common/auth/SPEC-AUTH-001.md)（検証する）
- インターフェース: [ログインAPI（IF-AUTH-001）](../../interfaces/IF-AUTH-001.md)
- 設計: [AuthService.login（詳細設計）（DDES-AUTH-001）](../../designs/backend/DDES-AUTH-001.md)
- 設計: [認証サービス（バックエンド基本設計）（DES-AUTH-001）](../../designs/backend/DES-AUTH-001.md)

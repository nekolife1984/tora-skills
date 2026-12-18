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

> 識別: サンプル認証システム｜ID: TEST-AUTH-001｜版: 1.0｜更新日: 2026-11-21｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../index.md)

← 前の仕様書（決定記録）: [パスワードのハッシュ方式に bcrypt を採用する（DEC-0001）](../../decisions/DEC-0001.md)　｜　→ 次の仕様書（テスト仕様）: [アカウントロックの確認（TEST-AUTH-002）](TEST-AUTH-002.md)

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
| 番号 | 行うこと | 期待結果 |
|---|---|---|
| 1 | 正しいパスワードでログイン | result=ok |
| 2 | 誤ったパスワードでログイン | AUTH_FAILED、失敗回数が1増える |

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

---

← 前の仕様書（決定記録）: [パスワードのハッシュ方式に bcrypt を採用する（DEC-0001）](../../decisions/DEC-0001.md)　｜　→ 次の仕様書（テスト仕様）: [アカウントロックの確認（TEST-AUTH-002）](TEST-AUTH-002.md)

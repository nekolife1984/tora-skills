---
id: DDES-AUTH-001
title: AuthService.login（詳細設計）
type: design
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
- backend
- tora/design
upstream:
- DES-AUTH-001
downstream:
- TEST-AUTH-001
- TEST-AUTH-002
---

# AuthService.login（詳細設計）

> 識別: サンプル認証システム｜ID: DDES-AUTH-001｜版: 1.0｜更新日: 2026-11-21｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../index.md)

← 前の仕様書（設計）: [ログイン画面（フロントエンド基本設計）（DES-AUTH-002）](../frontend/DES-AUTH-002.md)　｜　→ 次の仕様書（決定記録）: [パスワードのハッシュ方式に bcrypt を採用する（DEC-0001）](../../decisions/DEC-0001.md)

## 概要

ログイン処理の手順。[ロック](../../_project/glossary.md#アカウントロック)判定の順序が仕様の要であるため、詳細設計を残す対象とする。

**理由**: パスワード照合より先にロックを判定するのは、ロック中の試行に照合の計算コストをかけないためと、正しいパスワードでも成功させないことを保証するためである。

## クラス構成
| 名前 | 責務 | 配置場所 |
|---|---|---|
| AuthService | ログイン処理とロック判定 | src/auth/login.py |
| UnlockJob | 期限切れロックの自動解除 | src/auth/unlock_job.py |

## 機能
- 名前: login
  - 引数:
    | 名前 | 種類 |
    |---|---|
    | email | str |
    | password | str |
  - 戻り値: AuthResult
  - 例外処理: (なし)
  - 手順:
    - email でユーザーを取得する。存在しなければ AUTH_FAILED を返す
    - locked_until が未来ならパスワード照合をせず AUTH_LOCKED を返す
    - bcrypt でパスワードを照合する
    - 一致すれば failed_count を0に戻し ok を返す
    - 一致しなければ failed_count を1増やす。5に達したら locked_until に現在時刻+30分を設定する
    - AUTH_FAILED を返す

## 関係

### 上位

- 設計: [認証サービス（バックエンド基本設計）（DES-AUTH-001）](DES-AUTH-001.md)

### 下流

- テスト仕様: [ログイン成功と失敗の確認（TEST-AUTH-001）](../../tests/auth/TEST-AUTH-001.md)
- テスト仕様: [アカウントロックの確認（TEST-AUTH-002）](../../tests/auth/TEST-AUTH-002.md)

---

← 前の仕様書（設計）: [ログイン画面（フロントエンド基本設計）（DES-AUTH-002）](../frontend/DES-AUTH-002.md)　｜　→ 次の仕様書（決定記録）: [パスワードのハッシュ方式に bcrypt を採用する（DEC-0001）](../../decisions/DEC-0001.md)

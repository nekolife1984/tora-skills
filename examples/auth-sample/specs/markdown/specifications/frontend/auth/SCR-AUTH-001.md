---
id: SCR-AUTH-001
title: ログイン画面
type: screen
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
- frontend
- tora/screen
upstream:
- SPEC-AUTH-001
downstream:
- DES-AUTH-002
- TEST-AUTH-003
---

# ログイン画面

> 識別: サンプル認証システム｜ID: SCR-AUTH-001｜版: 1.0｜更新日: 2026-11-21｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../../index.md)


## 概要

メールアドレスとパスワードを入力し、ログインを実行する画面。
エラー表示にはエラー表示色を使い、文字サイズは基準文字サイズを基準とする。画面幅の区切り（小）未満の幅では1段組みにする。

![レイアウト図（通常時）](../../../assets/layout-login.svg)

拘束範囲（通常時）: 項目の順序とグループ分けは仕様。色・間隔・縮尺は参考

![レイアウト図（エラー時）](../../../assets/layout-login-error.svg)

拘束範囲（エラー時）: エラーメッセージの表示位置（入力欄の上）は仕様。色・間隔・縮尺は参考

**理由**: ログインに失敗しても画面を離れないのは、利用者がその場で資格情報を入れ直せるようにするためである。

## 項目
| 名前 | ラベル | 入力部品 | 必須 |
|---|---|---|---|
| email | メールアドレス | text | はい |
| password | パスワード | password | はい |

## 操作
| 名前 | ラベル | 呼び出し先 |
|---|---|---|
| login | ログイン | [IF-AUTH-001](../../../interfaces/IF-AUTH-001.md) |

## 画面遷移図
```mermaid
flowchart TD
    n1["ログイン画面"]
    n2["ダッシュボード画面"]
    n3["ログイン画面（エラーメッセージ表示）"]
    n4["ログイン画面（ロックメッセージ表示）"]
    n1 -->|ok| n2
    n1 -->|AUTH_FAILED| n3
    n1 -->|AUTH_LOCKED| n4
```

*読み方: 矢印は画面の遷移を表し、ラベルは遷移の操作を表す。*

## 画面遷移
| きっかけ | 遷移先 |
|---|---|
| ok | ダッシュボード画面 |
| AUTH_FAILED | ログイン画面（エラーメッセージ表示） |
| AUTH_LOCKED | ログイン画面（ロックメッセージ表示） |

## メッセージ
| コード | 内容 |
|---|---|
| AUTH_FAILED | メールアドレスまたはパスワードが違います |
| AUTH_LOCKED | アカウントがロックされています |

## 関係

### 上位

- 機能仕様: [ログイン処理の振る舞い（SPEC-AUTH-001）](../../common/auth/SPEC-AUTH-001.md)

### 下流

- 設計: [ログイン画面（フロントエンド基本設計）（DES-AUTH-002）](../../../designs/frontend/DES-AUTH-002.md)
- テスト仕様: [ログイン画面の表示と遷移の確認（TEST-AUTH-003）](../../../tests/frontend/TEST-AUTH-003.md)（検証する）

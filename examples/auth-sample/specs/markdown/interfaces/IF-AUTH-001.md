---
id: IF-AUTH-001
title: ログインAPI
type: interface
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
- api
- tora/interface
upstream:
- SPEC-AUTH-001
- SPEC-AUTH-002
downstream:
- DES-AUTH-001
- DES-AUTH-002
- TEST-AUTH-001
---

# ログインAPI

> 識別: サンプル認証システム｜ID: IF-AUTH-001｜版: 1.0｜更新日: 2026-11-21｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../index.md)

← 前の仕様書（画面仕様）: [ログイン画面（SCR-AUTH-001）](../specifications/frontend/auth/SCR-AUTH-001.md)　｜　→ 次の仕様書（データ（論理））: [ログイン試行（論理）（DATA-AUTH-001）](../data/logical/DATA-AUTH-001.md)

## 概要

フロントエンドからバックエンドの[認証](../_project/glossary.md#認証)処理を呼び出すAPI。契約として両者が従う。

**理由**: 成否だけでなく[ロック](../_project/glossary.md#アカウントロック)状態も応答で区別するのは、画面が利用者への案内を切り替える必要があるためである。

## 目次

- [概要](#概要)
- [基本情報](#基本情報)
- [リクエスト](#リクエスト)
- [レスポンス](#レスポンス)
- [参加システム図](#参加システム図)
- [参加システム](#参加システム)
- [配送の保証](#配送の保証)
- [契約の状態と期間](#契約の状態と期間)
- [計測イベント](#計測イベント)
- [関係](#関係)

## 基本情報
| 項目 | 内容 |
|---|---|
| 種別 | API |
| プロトコル | https |
| メソッド | POST |
| パス | /api/v1/login |
| 認証 | 認証なし |
| 業務完了の意味 | 応答はログイン判定の結果であり、業務の確定は失敗回数の更新とロック状態の反映が終わった時点とする |

## リクエスト
- コンテンツタイプ: application/json
- 項目:

| 名前 | 型 | 必須 |
|---|---|---|
| email | string | はい |
| password | string | はい |

## レスポンス
| 状態 | 本文 |
|---|---|
| 200 | { result: ok } |
| 401 | { code: AUTH_FAILED } |
| 423 | { code: AUTH_LOCKED } |

## 参加システム図
```mermaid
flowchart TD
    n1["ログイン画面（フロントエンド）（auth-web）"]
    n2["認証API（バックエンド）（auth-api）"]
    n1 --> n2
```

*読み方: 矢印は呼び出す側から提供する側へ向かう。*

## 参加システム
| システム | ロール |
|---|---|
| ログイン画面（フロントエンド）（auth-web） | 呼出元 |
| 認証API（バックエンド）（auth-api） | 提供先 |

## 配送の保証
- 順序: 同一ユーザーへのリクエストでも順序は保証しない
- 重複の扱い: 重複したリクエストは、独立したログイン試行として処理する
- 再送: 応答が届かない場合の再送は利用者の操作に委ねる。再送は新しいログイン試行として扱う

## 契約の状態と期間
- 契約バージョン: v1
- 状態: 提供中
- 適用開始日: 2026-11-20

## 計測イベント
| 名前 | 業務上の意味 | 発火条件 | 発生元 | 属性 | 重複時の数え方 |
|---|---|---|---|---|---|
| [auth.lock_screen_viewed](../_project/metrics.md#auth-lock_screen_viewed) | アカウントロックの案内が表示されたこと | ロック中にログインが試行され、案内が表示されたとき | クライアント（ログイン画面） | 日時 | 表示のたびに数える |

## 関係

### 上位

- 機能仕様: [ログイン処理の振る舞い（SPEC-AUTH-001）](../specifications/common/auth/SPEC-AUTH-001.md)
- 機能仕様: [アカウントロックの振る舞い（SPEC-AUTH-002）](../specifications/common/auth/SPEC-AUTH-002.md)

### 下流

- 設計: [認証サービス（バックエンド基本設計）（DES-AUTH-001）](../designs/backend/DES-AUTH-001.md)
- 設計: [ログイン画面（フロントエンド基本設計）（DES-AUTH-002）](../designs/frontend/DES-AUTH-002.md)
- テスト仕様: [ログイン成功と失敗の確認（TEST-AUTH-001）](../tests/auth/TEST-AUTH-001.md)

---

← 前の仕様書（画面仕様）: [ログイン画面（SCR-AUTH-001）](../specifications/frontend/auth/SCR-AUTH-001.md)　｜　→ 次の仕様書（データ（論理））: [ログイン試行（論理）（DATA-AUTH-001）](../data/logical/DATA-AUTH-001.md)

---
id: DES-AUTH-002
title: ログイン画面（フロントエンド基本設計）
type: design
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
- tora/design
upstream:
- SCR-AUTH-001
- IF-AUTH-001
downstream:
- TEST-AUTH-003
- DEP-AUTH-001
---

# ログイン画面（フロントエンド基本設計）

> 識別: サンプル認証システム｜ID: DES-AUTH-002｜版: 1.0｜更新日: 2026-11-21｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../index.md)


## 概要

ログイン画面のコンポーネント構成と状態管理。

**理由**: エラーコードの画面メッセージへの変換を呼び出し側の部品に寄せるのは、表示の文言を画面の都合でそろえるためである。

## 構成図
```mermaid
flowchart TD
    n1["LoginForm"]
    n2["AuthApiClient"]
    n1 --> n2
```

*読み方: 矢印は依存の向きを表し、依存する側から依存先へ向かう。*

## 構成要素
| 名前 | 責務 | 依存先 |
|---|---|---|
| LoginForm | 入力・バリデーション・送信 | AuthApiClient |
| AuthApiClient | [IF-AUTH-001](../../interfaces/IF-AUTH-001.md) の呼び出しとエラーコードの画面メッセージへの変換 | (なし) |

## 技術スタック
| 分類 | 名前 | 版 |
|---|---|---|
| 言語 | TypeScript | 5 |
| フレームワーク | React | 18 |

## 関係

### 上位

- 画面仕様: [ログイン画面（SCR-AUTH-001）](../../specifications/frontend/auth/SCR-AUTH-001.md)
- インターフェース: [ログインAPI（IF-AUTH-001）](../../interfaces/IF-AUTH-001.md)

### 下流

- デプロイ・環境仕様: [認証サービスのデプロイ（DEP-AUTH-001）](../../deployments/auth/DEP-AUTH-001.md)
- テスト仕様: [ログイン画面の表示と遷移の確認（TEST-AUTH-003）](../../tests/frontend/TEST-AUTH-003.md)

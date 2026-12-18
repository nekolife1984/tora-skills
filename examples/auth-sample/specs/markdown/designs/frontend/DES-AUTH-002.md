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

← 前の仕様書（設計）: [認証サービス（バックエンド基本設計）（DES-AUTH-001）](../backend/DES-AUTH-001.md)　｜　→ 次の仕様書（詳細設計）: [AuthService.login（詳細設計）（DDES-AUTH-001）](../backend/DDES-AUTH-001.md)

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

## デザインの決まり
| 対象 | 決まり | 参照トークン | 理由 |
|---|---|---|---|
| エラー表示 | 入力欄の直上にエラーメッセージを出し、エラー表示色だけに頼らず文言でも誤りを示す | エラー表示色 | 色の判別が難しい利用者にも誤りが伝わるようにするため |
| 本文の文字 | 本文は基準文字サイズを下回らない大きさで表示する | 基準文字サイズ | 画面ごとに文字が小さくなって読みにくくなるのを防ぐため |
| 狭い画面の配置 | 画面幅の区切り（小）未満では1段組みにし、入力欄と送信ボタンを縦に並べる | 画面幅の区切り（小） | 横並びのまま縮小して操作しにくくなるのを防ぐため |

## 関係

### 上位

- 画面仕様: [ログイン画面（SCR-AUTH-001）](../../specifications/frontend/auth/SCR-AUTH-001.md)
- インターフェース: [ログインAPI（IF-AUTH-001）](../../interfaces/IF-AUTH-001.md)

### 下流

- デプロイ・環境仕様: [認証サービスのデプロイ（DEP-AUTH-001）](../../deployments/auth/DEP-AUTH-001.md)
- テスト仕様: [ログイン画面の表示と遷移の確認（TEST-AUTH-003）](../../tests/frontend/TEST-AUTH-003.md)

---

← 前の仕様書（設計）: [認証サービス（バックエンド基本設計）（DES-AUTH-001）](../backend/DES-AUTH-001.md)　｜　→ 次の仕様書（詳細設計）: [AuthService.login（詳細設計）（DDES-AUTH-001）](../backend/DDES-AUTH-001.md)

---
id: DES-AUTH-001
title: 認証サービス（バックエンド基本設計）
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
- SPEC-AUTH-001
- SPEC-AUTH-002
- IF-AUTH-001
- DATA-USER-001
- PDATA-USER-001
- NFR-AUTH-001
- DEC-0001
downstream:
- DDES-AUTH-001
- TEST-AUTH-001
- TEST-AUTH-002
- DEP-AUTH-001
- OPS-AUTH-001
---

# 認証サービス（バックエンド基本設計）

> 識別: サンプル認証システム｜ID: DES-AUTH-001｜版: 1.0｜更新日: 2026-11-21｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../index.md)

← 前の仕様書（運用仕様）: [認証DBのポイントインタイム復元（OPS-AUTH-001）](../../operations/auth/OPS-AUTH-001.md)　｜　→ 次の仕様書（設計）: [ログイン画面（フロントエンド基本設計）（DES-AUTH-002）](../frontend/DES-AUTH-002.md)

## 概要

[認証](../../_project/glossary.md#認証)と[ロック](../../_project/glossary.md#アカウントロック)判定を担当するバックエンドの構成と責務。

**理由**: 認証とロック判定を1つのサービスに集めるのは、ログインと自動解除で判定の進め方がずれないようにするためである。

## 目次

- [概要](#概要)
- [構成図](#構成図)
- [構成要素](#構成要素)
- [技術スタック](#技術スタック)
- [フォルダ構成](#フォルダ構成)
- [層構成](#層構成)
- [関連する決定](#関連する決定)
- [関係](#関係)

## 構成図
```mermaid
flowchart TD
    n1["AuthService"]
    n2["UserRepository"]
    n1 --> n2
```

*読み方: 矢印は依存の向きを表し、依存する側から依存先へ向かう。*

## 構成要素
| 名前 | 責務 | 依存先 |
|---|---|---|
| AuthService | 認証とロック判定 | UserRepository |
| UserRepository | ユーザー情報の取得と失敗回数・ロック日時の更新 | (なし) |

## 技術スタック
| 分類 | 名前 | 版 |
|---|---|---|
| 言語 | Python | 3.12 |
| データベース | PostgreSQL | 15 |

## フォルダ構成
- src/
  - auth/ — 認証まわり（ログイン、ロック、自動解除ジョブ）
  - users/ — ユーザー情報の取得と更新

## 層構成
| 名前 | 責務 | 配置場所 |
|---|---|---|
| サービス層 | 認証とロック判定の業務ルール | src/auth |
| リポジトリ層 | ユーザー情報の読み書き | src/users |

## 関連する決定
- [DEC-0001](../../decisions/DEC-0001.md)

## 関係

### 上位

- 機能仕様: [ログイン処理の振る舞い（SPEC-AUTH-001）](../../specifications/common/auth/SPEC-AUTH-001.md)
- 機能仕様: [アカウントロックの振る舞い（SPEC-AUTH-002）](../../specifications/common/auth/SPEC-AUTH-002.md)
- インターフェース: [ログインAPI（IF-AUTH-001）](../../interfaces/IF-AUTH-001.md)
- データ: [ユーザー（論理）（DATA-USER-001）](../../data/logical/DATA-USER-001.md)
- データ: [users テーブル（物理）（PDATA-USER-001）](../../data/physical/PDATA-USER-001.md)
- 非機能要件: [ログインAPIの応答性能とパスワード保護（NFR-AUTH-001）](../../nonfunctional/NFR-AUTH-001.md)
- 決定記録: [パスワードのハッシュ方式に bcrypt を採用する（DEC-0001）](../../decisions/DEC-0001.md)

### 下流

- 設計: [AuthService.login（詳細設計）（DDES-AUTH-001）](DDES-AUTH-001.md)
- デプロイ・環境仕様: [認証サービスのデプロイ（DEP-AUTH-001）](../../deployments/auth/DEP-AUTH-001.md)
- 運用仕様: [認証DBのポイントインタイム復元（OPS-AUTH-001）](../../operations/auth/OPS-AUTH-001.md)
- テスト仕様: [ログイン成功と失敗の確認（TEST-AUTH-001）](../../tests/auth/TEST-AUTH-001.md)
- テスト仕様: [アカウントロックの確認（TEST-AUTH-002）](../../tests/auth/TEST-AUTH-002.md)

---

← 前の仕様書（運用仕様）: [認証DBのポイントインタイム復元（OPS-AUTH-001）](../../operations/auth/OPS-AUTH-001.md)　｜　→ 次の仕様書（設計）: [ログイン画面（フロントエンド基本設計）（DES-AUTH-002）](../frontend/DES-AUTH-002.md)

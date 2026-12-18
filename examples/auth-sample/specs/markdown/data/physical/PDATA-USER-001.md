---
id: PDATA-USER-001
title: users テーブル（物理）
type: data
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
- data
- tora/data
upstream:
- DATA-USER-001
downstream:
- DES-AUTH-001
---

# users テーブル（物理）

> 識別: サンプル認証システム｜ID: PDATA-USER-001｜版: 1.0｜更新日: 2026-11-21｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../index.md)

← 前の仕様書（データ（論理））: [ユーザー（論理）（DATA-USER-001）](../logical/DATA-USER-001.md)　｜　→ 次の仕様書（非機能要件）: [ログインAPIの応答性能とパスワード保護（NFR-AUTH-001）](../../nonfunctional/NFR-AUTH-001.md)

## 概要

論理データ [DATA-USER-001](../logical/DATA-USER-001.md) の物理化。users テーブルとしてデータベースに配置する。
意味と制約の正本は論理側であり、ここではテーブル名と物理型と主キーとインデックスだけを定義する。

**理由**: ログインIDであるメールアドレスでの参照が[認証](../../_project/glossary.md#認証)の中心になるため、一意インデックスで参照を安定させる。
主キーには、変更され得るメールアドレスではなく、サロゲートキーの id を使う。

## 基本情報
| 項目 | 内容 |
|---|---|
| テーブル | users |
| DBエンジン | PostgreSQL |
| 表の版 | 1 |
| 保持期間 | アカウント削除まで |

## 項目
| 名前 | カラム | 物理型 | 長さ | 必須 | 主キー | 一意 |
|---|---|---|---|---|---|---|
| id | id | bigint |  | はい | はい | いいえ |
| email | email | varchar | 255 | はい | いいえ | はい |
| password_hash | password_hash | varchar | 255 | はい | いいえ | いいえ |
| failed_count | failed_count | integer |  | はい | いいえ | いいえ |
| locked_until | locked_until | timestamptz |  | いいえ | いいえ | いいえ |

## インデックス
| 名前 | 列 | 一意 |
|---|---|---|
| idx_users_email | email | はい |

## 関係

### 上位

- データ: [ユーザー（論理）（DATA-USER-001）](../logical/DATA-USER-001.md)

### 下流

- 設計: [認証サービス（バックエンド基本設計）（DES-AUTH-001）](../../designs/backend/DES-AUTH-001.md)

---

← 前の仕様書（データ（論理））: [ユーザー（論理）（DATA-USER-001）](../logical/DATA-USER-001.md)　｜　→ 次の仕様書（非機能要件）: [ログインAPIの応答性能とパスワード保護（NFR-AUTH-001）](../../nonfunctional/NFR-AUTH-001.md)

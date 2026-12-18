---
id: DATA-USER-001
title: ユーザー（論理）
type: data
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
- data
- tora/data
upstream:
- SPEC-AUTH-001
- SPEC-AUTH-002
downstream:
- DES-AUTH-001
- STATE-AUTH-001
- OPS-AUTH-001
- PDATA-USER-001
---

# ユーザー（論理）

> 識別: サンプル認証システム｜ID: DATA-USER-001｜版: 1.0｜更新日: 2026-11-21｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../index.md)

← 前の仕様書（データ（論理））: [ログイン試行（論理）（DATA-AUTH-001）](DATA-AUTH-001.md)　｜　→ 次の仕様書（データ（物理））: [users テーブル（物理）（PDATA-USER-001）](../physical/PDATA-USER-001.md)

## 概要

[認証](../../_project/glossary.md#認証)に必要なユーザー情報の論理定義。意味と制約はここで1回だけ定義する。

**理由**: 失敗回数と[ロック](../../_project/glossary.md#アカウントロック)期限をユーザーに紐づけて保持するのは、ログインの試行をまたいでロックの判定を続けるためである。

## 基本情報
| 項目 | 内容 |
|---|---|
| 保持期間 | アカウント削除まで |

## データ関係図
```mermaid
flowchart TD
    n1["ユーザー（論理）（DATA-USER-001）<br/>email、password_hash、failed_count、locked_until"]
    n2["ログイン試行（論理）（DATA-AUTH-001）"]
    n2 -->|user_ref| n1
```

*読み方: 矢印は参照する側から参照される側へ向かい、ラベルは参照しているフィールド名を表す。*

## 項目
| 名前 | 型 | 必須 | 一意 | 説明 |
|---|---|---|---|---|
| email | string | はい | はい | ログインIDとして使うメールアドレス |
| password_hash | string | はい | いいえ | パスワードのハッシュ。平文は保持しない |
| failed_count | integer | はい | いいえ | 連続ログイン失敗回数 |
| locked_until | datetime | いいえ | いいえ | ロック解除日時。未ロック時は null |

## 不変条件
- failed_count は0以上であること
- locked_until が設定されているのは、failed_count が上限に達しているときだけであること

## 正本と訂正経路
- 正本システム: auth-api
- 訂正を受け付ける項目: [IF-AUTH-001](../../interfaces/IF-AUTH-001.md)

## 関係

### 上位

- 機能仕様: [ログイン処理の振る舞い（SPEC-AUTH-001）](../../specifications/common/auth/SPEC-AUTH-001.md)
- 機能仕様: [アカウントロックの振る舞い（SPEC-AUTH-002）](../../specifications/common/auth/SPEC-AUTH-002.md)

### 下流

- データ: [users テーブル（物理）（PDATA-USER-001）](../physical/PDATA-USER-001.md)
- 状態遷移: [アカウントの状態遷移（STATE-AUTH-001）](../../states/auth/STATE-AUTH-001.md)
- 設計: [認証サービス（バックエンド基本設計）（DES-AUTH-001）](../../designs/backend/DES-AUTH-001.md)
- 運用仕様: [認証DBのポイントインタイム復元（OPS-AUTH-001）](../../operations/auth/OPS-AUTH-001.md)

---

← 前の仕様書（データ（論理））: [ログイン試行（論理）（DATA-AUTH-001）](DATA-AUTH-001.md)　｜　→ 次の仕様書（データ（物理））: [users テーブル（物理）（PDATA-USER-001）](../physical/PDATA-USER-001.md)

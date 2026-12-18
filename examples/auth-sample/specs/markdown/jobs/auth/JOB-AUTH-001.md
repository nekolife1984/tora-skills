---
id: JOB-AUTH-001
title: 期限切れロックの自動解除ジョブ
type: job
domain: auth
component: backend
status: approved
version: 1.0
created: 2026-11-20
updated: 2026-11-21
approved_by: sample-reviewer
approved_at: 2026-11-20
tags:
- tora/job
upstream:
- SPEC-AUTH-002
- STATE-AUTH-001
downstream:
- TEST-AUTH-006
---

# 期限切れロックの自動解除ジョブ

> 識別: サンプル認証システム｜ID: JOB-AUTH-001｜版: 1.0｜更新日: 2026-11-21｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../index.md)

← 前の仕様書（状態遷移）: [アカウントの状態遷移（STATE-AUTH-001）](../../states/auth/STATE-AUTH-001.md)　｜　→ 次の仕様書（バッチ・ジョブ）: [ロック件数の月次集計ジョブ（JOB-AUTH-002）](JOB-AUTH-002.md)

## 概要

[ロック](../../_project/glossary.md#アカウントロック)時間が経過したアカウントを自動で解除する。

**理由**: 利用者が管理者の対応を待たずに、時間経過で自動的に復帰できるようにするため。

## 基本情報
| 項目 | 内容 |
|---|---|
| スケジュール | 1分ごと |
| きっかけ | スケジューラ |
| 入力 | ロック中のアカウント |
| 出力 | ロックが解除されたアカウント |
| 冪等性 | 解除済みのアカウントには何もしないため、再実行しても結果は変わらない。 |
| 失敗時の扱い | 失敗したアカウントは次回の実行で再処理する。全件失敗した場合は運用へ通知する。 |
| タイムアウト（分） | 5 |

## リトライ
- 最大試行回数: 3
- 間隔: 1分

## 共通パラメータ
| 名前 | 値 | 単位 | 説明 |
|---|---|---|---|
| [auth.lock_minutes](../../_project/params.md#auth-lock_minutes) | 30 | 分 | アカウントロックの継続時間 |

## ログイベント
| イベント | 説明 | メッセージ | レベル | 記録項目 | 保持期間 | 監査 |
|---|---|---|---|---|---|---|
| [auth.lock_released](../../_project/logs.md#auth-lock_released) | アカウントのロックが解除されたときに記録する |  | 情報 | ユーザーID, 日時, 解除方法 | 3年 | 対象 |

## ジョブ依存フロー図
```mermaid
flowchart TD
    n1["期限切れロックの自動解除ジョブ（JOB-AUTH-001）"]
    n2["ロック件数の月次集計ジョブ（JOB-AUTH-002）"]
    n1 -->|前月分| n2
```

*読み方: 矢印は先行ジョブから後続ジョブへ向かい、ラベルは待つ対象を表す。*

## 関係

### 上位

- 機能仕様: [アカウントロックの振る舞い（SPEC-AUTH-002）](../../specifications/common/auth/SPEC-AUTH-002.md)
- 状態遷移: [アカウントの状態遷移（STATE-AUTH-001）](../../states/auth/STATE-AUTH-001.md)

### 下流

- テスト仕様: [ジョブと権限と状態遷移の確認（TEST-AUTH-006）](../../tests/auth/TEST-AUTH-006.md)

---

← 前の仕様書（状態遷移）: [アカウントの状態遷移（STATE-AUTH-001）](../../states/auth/STATE-AUTH-001.md)　｜　→ 次の仕様書（バッチ・ジョブ）: [ロック件数の月次集計ジョブ（JOB-AUTH-002）](JOB-AUTH-002.md)

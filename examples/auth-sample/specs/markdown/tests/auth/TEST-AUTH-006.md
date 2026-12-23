---
id: TEST-AUTH-006
title: ジョブと権限と状態遷移の確認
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
- JOB-AUTH-001
- JOB-AUTH-002
- PERM-AUTH-001
- STATE-AUTH-001
---

# ジョブと権限と状態遷移の確認

> 識別: サンプル認証システム｜ID: TEST-AUTH-006｜版: 1.0｜更新日: 2026-11-21｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../index.md)

← 前の仕様書（テスト仕様）: [認証DBの復元演習の確認（TEST-AUTH-005）](TEST-AUTH-005.md)　｜　→ 次の仕様書（テスト仕様）: [アカウントロックから解除後の再ログインまでのE2E確認（TEST-AUTH-007）](TEST-AUTH-007.md)

## 概要

[JOB-AUTH-001](../../jobs/auth/JOB-AUTH-001.md) の自動解除と、[JOB-AUTH-002](../../jobs/auth/JOB-AUTH-002.md) の月次集計と、[PERM-AUTH-001](../../permissions/auth/PERM-AUTH-001.md) の権限の可否と、[STATE-AUTH-001](../../states/auth/STATE-AUTH-001.md) の状態遷移を確認する。

**理由**: ジョブと権限と状態遷移は画面を介さずに動くため、操作の結果が期待どおりかを直接確かめる必要があるためである。

## 基本情報
| 項目 | 内容 |
|---|---|
| 対象 | [JOB-AUTH-001](../../jobs/auth/JOB-AUTH-001.md) |
| 種別 | 受け入れ |
| 自動化 | 未実施 |

## 事前条件
- ロック中のユーザーと、前月分のロック記録が存在する

## 手順
| 番号 | 行うこと | 期待結果 |
|---|---|---|
| 1 | ロック時間が経過したユーザーを対象に自動解除ジョブを実行 | アカウントが通常の状態へ遷移し、ログインできる |
| 2 | 月次集計ジョブを実行 | 前月分のロック件数が集計され、記録と一致する |
| 3 | 権限のないロールで認証まわりの機能を操作 | [PERM-AUTH-001](../../permissions/auth/PERM-AUTH-001.md) の可否どおりに拒否される |
| 4 | 許可されていない状態遷移を試行 | 遷移が拒否され、状態が変わらない |

## 関係

### 上位

- 状態遷移: [アカウントの状態遷移（STATE-AUTH-001）](../../states/auth/STATE-AUTH-001.md)
- 権限マトリクス: [認証まわりの権限マトリクス（PERM-AUTH-001）](../../permissions/auth/PERM-AUTH-001.md)
- バッチ・ジョブ: [期限切れロックの自動解除ジョブ（JOB-AUTH-001）](../../jobs/auth/JOB-AUTH-001.md)
- バッチ・ジョブ: [ロック件数の月次集計ジョブ（JOB-AUTH-002）](../../jobs/auth/JOB-AUTH-002.md)

---

← 前の仕様書（テスト仕様）: [認証DBの復元演習の確認（TEST-AUTH-005）](TEST-AUTH-005.md)　｜　→ 次の仕様書（テスト仕様）: [アカウントロックから解除後の再ログインまでのE2E確認（TEST-AUTH-007）](TEST-AUTH-007.md)

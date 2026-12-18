---
id: STATE-AUTH-001
title: アカウントの状態遷移
type: state
domain: auth
component: common
status: approved
version: 1.0
created: 2026-11-20
updated: 2026-11-21
approved_by: sample-reviewer
approved_at: 2026-11-20
tags:
- tora/state
upstream:
- DATA-USER-001
- SPEC-AUTH-002
- FLOW-AUTH-001
downstream:
- JOB-AUTH-001
- TEST-AUTH-006
---

# アカウントの状態遷移

> 識別: サンプル認証システム｜ID: STATE-AUTH-001｜版: 1.0｜更新日: 2026-11-21｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../index.md)

← 前の仕様書（権限マトリクス）: [認証まわりの権限マトリクス（PERM-AUTH-001）](../../permissions/auth/PERM-AUTH-001.md)　｜　→ 次の仕様書（バッチ・ジョブ）: [期限切れロックの自動解除ジョブ（JOB-AUTH-001）](../../jobs/auth/JOB-AUTH-001.md)

## 概要

ユーザーアカウントの状態と、その遷移を定める。

**理由**: [ロック](../../_project/glossary.md#アカウントロック)の解除は時間の経過と管理者の操作の2通りあり、経路によって失敗回数の扱いが変わると、解除されたのに数え直しが起きるおそれがあるためである。

## 目次

- [概要](#概要)
- [基本情報](#基本情報)
- [状態一覧](#状態一覧)
- [状態遷移図](#状態遷移図)
- [状態遷移](#状態遷移)
- [不変条件](#不変条件)
- [共通パラメータ](#共通パラメータ)
- [関係](#関係)

## 基本情報
| 項目 | 内容 |
|---|---|
| 対象エンティティ | [DATA-USER-001](../../data/logical/DATA-USER-001.md) |
| 初期状態 | 通常 |

## 状態一覧
- 通常
- ロック中

## 状態遷移図
```mermaid
stateDiagram-v2
    state "通常" as s1
    state "ロック中" as s2
    [*] --> s1
    s1 --> s2: ログイン失敗が上限に達した
    s2 --> s1: ロック時間が経過した
    s2 --> s1: 管理者がロックを解除した
```

*読み方: 矢印は状態の遷移を表し、ラベルは遷移のきっかけを表す。*

## 状態遷移
| 遷移元 | 遷移先 | きっかけ | 条件 | 遷移時の処理 |
|---|---|---|---|---|
| 通常 | ロック中 | ログイン失敗が上限に達した | 連続失敗回数が上限値に達したこと | ロック時刻を記録する |
| ロック中 | 通常 | ロック時間が経過した | ロック時刻から所定の時間が経過したこと | 失敗回数をリセットする |
| ロック中 | 通常 | 管理者がロックを解除した | 権限マトリクスで許可されていること | 失敗回数をリセットする |

## 不変条件
- ロック中のアカウントでは、セッションが新規に開始されないこと

## 共通パラメータ
| 名前 | 値 | 単位 | 説明 |
|---|---|---|---|
| [auth.max_login_attempts](../../_project/params.md#auth-max_login_attempts) | 5 | 回 | アカウントロックまでの連続ログイン失敗回数 |
| [auth.lock_minutes](../../_project/params.md#auth-lock_minutes) | 30 | 分 | アカウントロックの継続時間 |

## 関係

### 上位

- 業務フロー: [アカウントロック対応フロー（FLOW-AUTH-001）](../../flows/auth/FLOW-AUTH-001.md)
- 機能仕様: [アカウントロックの振る舞い（SPEC-AUTH-002）](../../specifications/common/auth/SPEC-AUTH-002.md)
- データ: [ユーザー（論理）（DATA-USER-001）](../../data/logical/DATA-USER-001.md)

### 下流

- バッチ・ジョブ: [期限切れロックの自動解除ジョブ（JOB-AUTH-001）](../../jobs/auth/JOB-AUTH-001.md)
- テスト仕様: [ジョブと権限と状態遷移の確認（TEST-AUTH-006）](../../tests/auth/TEST-AUTH-006.md)

---

← 前の仕様書（権限マトリクス）: [認証まわりの権限マトリクス（PERM-AUTH-001）](../../permissions/auth/PERM-AUTH-001.md)　｜　→ 次の仕様書（バッチ・ジョブ）: [期限切れロックの自動解除ジョブ（JOB-AUTH-001）](../../jobs/auth/JOB-AUTH-001.md)

---
id: SPEC-AUTH-002
title: アカウントロックの振る舞い
type: specification
domain: auth
component: common
status: approved
version: 1.1
created: 2026-11-20
updated: 2026-11-21
approved_by: sample-reviewer
approved_at: 2026-11-20
tags:
- auth
- security
- tora/specification
upstream:
- REQ-AUTH-002
- FLOW-AUTH-001
downstream:
- IF-AUTH-001
- DATA-USER-001
- DATA-AUTH-001
- DES-AUTH-001
- TEST-AUTH-002
- PERM-AUTH-001
- STATE-AUTH-001
- JOB-AUTH-001
- JOB-AUTH-002
---

# アカウントロックの振る舞い

> 識別: サンプル認証システム｜ID: SPEC-AUTH-002｜版: 1.1｜更新日: 2026-11-21｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../../index.md)

← 前の仕様書（機能仕様）: [ログイン処理の振る舞い（SPEC-AUTH-001）](SPEC-AUTH-001.md)　｜　→ 次の仕様書（業務フロー）: [アカウントロック対応フロー（FLOW-AUTH-001）](../../../flows/auth/FLOW-AUTH-001.md)

## 概要

ログイン失敗が5回連続したら30分間アカウントを[ロック](../../../_project/glossary.md#アカウントロック)し、ロック中は正しいパスワードでも拒否する。

**理由**: ログインの失敗が続く場合は、パスワードを試し続ける行為そのものを止める必要があるためである。

## 目次

- [概要](#概要)
- [基本情報](#基本情報)
- [事前条件](#事前条件)
- [入力](#入力)
- [出力](#出力)
- [業務ルール](#業務ルール)
- [例外処理](#例外処理)
- [共通パラメータ](#共通パラメータ)
- [エラーコード](#エラーコード)
- [ログイベント](#ログイベント)
- [通知イベント](#通知イベント)
- [関係](#関係)

## 基本情報
| 項目 | 内容 |
|---|---|
| 検証方法 | テスト |

## 事前条件
- [SPEC-AUTH-001](SPEC-AUTH-001.md) のログイン処理が実行されること

## 入力
| 名前 | 種類 | 必須 | 規則 |
|---|---|---|---|
| failed_count | integer | はい | 0以上 |

## 出力
| 名前 | 種類 | 値 |
|---|---|---|
| result | enum | AUTH_LOCKED |

## 業務ルール
### イベント駆動
- **E1**: 失敗回数が5に達したとき、システムは locked_until に現在時刻+30分を設定し、auth.account_locked_mail を本人へ送信する
- **E2**: ロック期間が過ぎたとき、システムは失敗回数を0に戻す

### 状態駆動
- **S1**: アカウントがロックされている間、システムはパスワード照合を行わず AUTH_LOCKED を返す

## 例外処理
| コード | 条件 | メッセージ |
|---|---|---|
| AUTH_LOCKED | ロック期間中 | アカウントがロックされています |

## 共通パラメータ
| 名前 | 値 | 単位 | 説明 |
|---|---|---|---|
| [auth.max_login_attempts](../../../_project/params.md#auth-max_login_attempts) | 5 | 回 | アカウントロックまでの連続ログイン失敗回数 |
| [auth.lock_minutes](../../../_project/params.md#auth-lock_minutes) | 30 | 分 | アカウントロックの継続時間 |

## エラーコード
| コード | 説明 | メッセージ | HTTP状態 | 重要度 | 対応 |
|---|---|---|---|---|---|
| [E-AUTH-003](../../../_project/errors.md#e-auth-003) | ロックを解除する権限が無い利用者が解除を試みたときに発生する | ロックを解除する権限がありません | 403 | 警告 | 管理者へ問い合わせるよう案内する |

## ログイベント
| イベント | 説明 | メッセージ | レベル | 記録項目 | 保持期間 | 監査 |
|---|---|---|---|---|---|---|
| [auth.lock_released](../../../_project/logs.md#auth-lock_released) | アカウントのロックが解除されたときに記録する |  | 情報 | ユーザーID, 日時, 解除方法 | 3年 | 対象 |

## 通知イベント
| イベント | 説明 | 送信先 | 件名 | 文面 | 埋め込み項目 |
|---|---|---|---|---|---|
| [auth.account_locked_mail](../../../_project/notifications.md#auth-account_locked_mail) | アカウントがロックされたときに本人へ知らせる | メール | アカウントをロックしました | ログインの失敗が続いたため、アカウント（{ユーザーID}）をロックしました。{ロック解除予定日時}以降に再度お試しください。 | ユーザーID, ロック解除予定日時 |

## 関係

### 上位

- 要件: [連続失敗したアカウントを一時的にロックする（REQ-AUTH-002）](../../../requirements/auth/REQ-AUTH-002.md)（満たす）
- 業務フロー: [アカウントロック対応フロー（FLOW-AUTH-001）](../../../flows/auth/FLOW-AUTH-001.md)

### 下流

- インターフェース: [ログインAPI（IF-AUTH-001）](../../../interfaces/IF-AUTH-001.md)
- データ: [ログイン試行（論理）（DATA-AUTH-001）](../../../data/logical/DATA-AUTH-001.md)
- データ: [ユーザー（論理）（DATA-USER-001）](../../../data/logical/DATA-USER-001.md)
- 状態遷移: [アカウントの状態遷移（STATE-AUTH-001）](../../../states/auth/STATE-AUTH-001.md)
- 権限マトリクス: [認証まわりの権限マトリクス（PERM-AUTH-001）](../../../permissions/auth/PERM-AUTH-001.md)
- 設計: [認証サービス（バックエンド基本設計）（DES-AUTH-001）](../../../designs/backend/DES-AUTH-001.md)
- バッチ・ジョブ: [期限切れロックの自動解除ジョブ（JOB-AUTH-001）](../../../jobs/auth/JOB-AUTH-001.md)
- バッチ・ジョブ: [ロック件数の月次集計ジョブ（JOB-AUTH-002）](../../../jobs/auth/JOB-AUTH-002.md)
- テスト仕様: [アカウントロックの確認（TEST-AUTH-002）](../../../tests/auth/TEST-AUTH-002.md)（検証する）

---

← 前の仕様書（機能仕様）: [ログイン処理の振る舞い（SPEC-AUTH-001）](SPEC-AUTH-001.md)　｜　→ 次の仕様書（業務フロー）: [アカウントロック対応フロー（FLOW-AUTH-001）](../../../flows/auth/FLOW-AUTH-001.md)

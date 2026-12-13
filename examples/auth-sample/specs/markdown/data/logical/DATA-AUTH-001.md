---
id: DATA-AUTH-001
title: ログイン試行（論理）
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
- SPEC-AUTH-002
downstream:
- JOB-AUTH-002
---

# ログイン試行（論理）

> 生成物につき編集禁止。正本は specs/ のYAMLである。

## 目次

- [概要](#概要)
- [基本情報](#基本情報)
- [データ関係図](#データ関係図)
- [項目](#項目)
- [不変条件](#不変条件)
- [正本と訂正経路](#正本と訂正経路)
- [関係](#関係)


## 概要

ログイン試行そのものの記録。[ロック](../../_project/glossary.md)判定の元になり、月次集計の元データにもなる。

**理由**: ユーザー側の失敗回数のカウンタだけでは、試行の履歴と発生傾向が追えないためである。

## 基本情報
| 項目 | 内容 |
|---|---|
| 保持期間 | 13か月 |

## データ関係図
```mermaid
flowchart TD
    n1["ログイン試行（論理）（DATA-AUTH-001）<br/>user_ref、attempted_at、succeeded、failure_reason"]
    n2["ユーザー（論理）（DATA-USER-001）"]
    n1 -->|user_ref| n2
```

*読み方: 矢印は参照する側から参照される側へ向かい、ラベルは参照しているフィールド名を表す。*

## 項目
| 名前 | 型 | 必須 | 一意 | 参照先 | 説明 |
|---|---|---|---|---|---|
| user_ref | string | はい | いいえ | [DATA-USER-001](DATA-USER-001.md) | 試行した利用者。[DATA-USER-001](DATA-USER-001.md) の email で参照する |
| attempted_at | datetime | はい | いいえ |  | 試行日時 |
| succeeded | boolean | はい | いいえ |  | 試行が成功したかどうか |
| failure_reason | string | いいえ | いいえ |  | 失敗理由（パスワード不一致・ロック中・利用者不存在）。成功時は null |

## 不変条件
- succeeded が false のときだけ failure_reason が設定されること

## 正本と訂正経路
- 正本システム: auth-api
- 訂正を受け付ける項目: [IF-AUTH-001](../../interfaces/IF-AUTH-001.md)

## 関係

### 上位

- 機能仕様: [アカウントロックの振る舞い（SPEC-AUTH-002）](../../specifications/common/auth/SPEC-AUTH-002.md)

### 下流

- バッチ・ジョブ: [ロック件数の月次集計ジョブ（JOB-AUTH-002）](../../jobs/auth/JOB-AUTH-002.md)

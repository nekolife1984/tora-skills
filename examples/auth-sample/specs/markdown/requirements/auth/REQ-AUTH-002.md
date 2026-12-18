---
id: REQ-AUTH-002
title: 連続失敗したアカウントを一時的にロックする
type: requirement
domain: auth
component: common
status: approved
version: 1.0
created: 2026-11-20
updated: 2026-11-20
approved_by: sample-reviewer
approved_at: 2026-11-20
tags:
- auth
- security
- tora/requirement
downstream:
- SPEC-AUTH-002
- FLOW-AUTH-001
---

# 連続失敗したアカウントを一時的にロックする

> 識別: サンプル認証システム｜ID: REQ-AUTH-002｜版: 1.0｜更新日: 2026-11-20｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../index.md)

← 前の仕様書（要件）: [メールアドレスとパスワードでログインできる（REQ-AUTH-001）](REQ-AUTH-001.md)　｜　→ 次の仕様書（機能仕様）: [ログイン処理の振る舞い（SPEC-AUTH-001）](../../specifications/common/auth/SPEC-AUTH-001.md)

## 概要

不正ログインを防ぐため、パスワード入力を連続して失敗したアカウントを一時的に[ロック](../../_project/glossary.md#アカウントロック)する。

**理由**: 総当たり攻撃による不正アクセスを抑止するためである。

## 基本情報
| 項目 | 内容 |
|---|---|
| 出典 | サンプル要件（検証用） |
| 優先度 | 必須 |
| 分類 | セキュリティ |
| 検証方法 | テスト |

## 制約
- ロック中も管理者による解除は可能であること

## 受け入れ条件の参照先
- [SPEC-AUTH-002](../../specifications/common/auth/SPEC-AUTH-002.md)

## 関係

### 下流

- 業務フロー: [アカウントロック対応フロー（FLOW-AUTH-001）](../../flows/auth/FLOW-AUTH-001.md)
- 機能仕様: [アカウントロックの振る舞い（SPEC-AUTH-002）](../../specifications/common/auth/SPEC-AUTH-002.md)（満たす）

---

← 前の仕様書（要件）: [メールアドレスとパスワードでログインできる（REQ-AUTH-001）](REQ-AUTH-001.md)　｜　→ 次の仕様書（機能仕様）: [ログイン処理の振る舞い（SPEC-AUTH-001）](../../specifications/common/auth/SPEC-AUTH-001.md)

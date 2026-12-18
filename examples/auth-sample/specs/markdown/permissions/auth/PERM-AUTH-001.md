---
id: PERM-AUTH-001
title: 認証まわりの権限マトリクス
type: permission
domain: auth
component: common
status: approved
version: 1.0
created: 2026-11-20
updated: 2026-11-21
approved_by: sample-reviewer
approved_at: 2026-11-20
tags:
- tora/permission
upstream:
- SPEC-AUTH-001
- SPEC-AUTH-002
- FLOW-AUTH-001
downstream:
- TEST-AUTH-006
---

# 認証まわりの権限マトリクス

> 識別: サンプル認証システム｜ID: PERM-AUTH-001｜版: 1.0｜更新日: 2026-11-21｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../index.md)

← 前の仕様書（非機能要件）: [ログインAPIの応答性能とパスワード保護（NFR-AUTH-001）](../../nonfunctional/NFR-AUTH-001.md)　｜　→ 次の仕様書（状態遷移）: [アカウントの状態遷移（STATE-AUTH-001）](../../states/auth/STATE-AUTH-001.md)

## 概要

[認証](../../_project/glossary.md#認証)まわりの機能について、ロールごとの可否を一覧化する。

**理由**: [ロック](../../_project/glossary.md#アカウントロック)の解除を本人に許すと、ロックによる防御が意味をなくしてしまうため、解除は管理者に限る。

## ロール
- 一般ユーザー
- 管理者

## 権限マトリクス
| 対象 | 一般ユーザー | 管理者 |
|---|---|---|
| [SPEC-AUTH-001](../../specifications/common/auth/SPEC-AUTH-001.md) | 許可（本人の資格情報であること） | 許可（本人の資格情報であること） |
| [SPEC-AUTH-002](../../specifications/common/auth/SPEC-AUTH-002.md) | 禁止（ロック解除は自分では行えない） | 許可（本人確認が取れていること） |

## 関係

### 上位

- 業務フロー: [アカウントロック対応フロー（FLOW-AUTH-001）](../../flows/auth/FLOW-AUTH-001.md)
- 機能仕様: [ログイン処理の振る舞い（SPEC-AUTH-001）](../../specifications/common/auth/SPEC-AUTH-001.md)
- 機能仕様: [アカウントロックの振る舞い（SPEC-AUTH-002）](../../specifications/common/auth/SPEC-AUTH-002.md)

### 下流

- テスト仕様: [ジョブと権限と状態遷移の確認（TEST-AUTH-006）](../../tests/auth/TEST-AUTH-006.md)

---

← 前の仕様書（非機能要件）: [ログインAPIの応答性能とパスワード保護（NFR-AUTH-001）](../../nonfunctional/NFR-AUTH-001.md)　｜　→ 次の仕様書（状態遷移）: [アカウントの状態遷移（STATE-AUTH-001）](../../states/auth/STATE-AUTH-001.md)

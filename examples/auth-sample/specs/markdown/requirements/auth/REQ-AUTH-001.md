---
id: REQ-AUTH-001
title: メールアドレスとパスワードでログインできる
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
- tora/requirement
downstream:
- SPEC-AUTH-001
- NFR-AUTH-001
---

# メールアドレスとパスワードでログインできる

> 識別: サンプル認証システム｜ID: REQ-AUTH-001｜版: 1.0｜更新日: 2026-11-20｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../index.md)

→ 次の仕様書（要件）: [連続失敗したアカウントを一時的にロックする（REQ-AUTH-002）](REQ-AUTH-002.md)

## 概要

登録済みの利用者は、メールアドレスとパスワードでログインできる。

**理由**: 本人だけがシステムを利用できるようにするための基本要件である。

## 基本情報
| 項目 | 内容 |
|---|---|
| 出典 | サンプル要件（検証用） |
| 優先度 | 必須 |
| 分類 | 機能 |
| 検証方法 | テスト |

## 受け入れ条件の参照先
- [SPEC-AUTH-001](../../specifications/common/auth/SPEC-AUTH-001.md)

## 関係

### 下流

- 機能仕様: [ログイン処理の振る舞い（SPEC-AUTH-001）](../../specifications/common/auth/SPEC-AUTH-001.md)（満たす）
- 非機能要件: [ログインAPIの応答性能とパスワード保護（NFR-AUTH-001）](../../nonfunctional/NFR-AUTH-001.md)

---

→ 次の仕様書（要件）: [連続失敗したアカウントを一時的にロックする（REQ-AUTH-002）](REQ-AUTH-002.md)

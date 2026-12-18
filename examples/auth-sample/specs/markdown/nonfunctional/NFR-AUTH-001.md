---
id: NFR-AUTH-001
title: ログインAPIの応答性能とパスワード保護
type: nonfunctional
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
- nfr
- tora/nonfunctional
upstream:
- REQ-AUTH-001
downstream:
- DES-AUTH-001
- DEC-0001
- OPS-AUTH-001
---

# ログインAPIの応答性能とパスワード保護

> 識別: サンプル認証システム｜ID: NFR-AUTH-001｜版: 1.0｜更新日: 2026-11-20｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../index.md)

← 前の仕様書（データ（物理））: [users テーブル（物理）（PDATA-USER-001）](../data/physical/PDATA-USER-001.md)　｜　→ 次の仕様書（権限マトリクス）: [認証まわりの権限マトリクス（PERM-AUTH-001）](../permissions/auth/PERM-AUTH-001.md)

## 概要

ログインAPIの性能目標と、パスワード保護に関する非機能要件。

**理由**: ログインは利用者が毎回通る処理で、応答の遅さがそのまま利用体験の悪化につながるため、応答時間に上限を設ける。

## 指標
| 指標名 | しきい値 | 測定方法 |
|---|---|---|
| ログインAPI応答時間 | 95パーセンタイルで500ms以下 | 本番相当環境で月次計測 |
| パスワード保存方式 | 平文保存禁止、bcryptによるハッシュのみ | コードレビューとDEC-0001の確認 |

## 関係

### 上位

- 要件: [メールアドレスとパスワードでログインできる（REQ-AUTH-001）](../requirements/auth/REQ-AUTH-001.md)

### 下流

- 設計: [認証サービス（バックエンド基本設計）（DES-AUTH-001）](../designs/backend/DES-AUTH-001.md)
- 運用仕様: [認証DBのポイントインタイム復元（OPS-AUTH-001）](../operations/auth/OPS-AUTH-001.md)
- 決定記録: [パスワードのハッシュ方式に bcrypt を採用する（DEC-0001）](../decisions/DEC-0001.md)

---

← 前の仕様書（データ（物理））: [users テーブル（物理）（PDATA-USER-001）](../data/physical/PDATA-USER-001.md)　｜　→ 次の仕様書（権限マトリクス）: [認証まわりの権限マトリクス（PERM-AUTH-001）](../permissions/auth/PERM-AUTH-001.md)

---
id: TEST-AUTH-005
title: 認証DBの復元演習の確認
type: test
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
- test
- operation
- tora/test
upstream:
- OPS-AUTH-001
---

# 認証DBの復元演習の確認

> 生成物につき編集禁止。正本は specs/ のYAMLである。

## 目次

- [概要](#概要)
- [基本情報](#基本情報)
- [事前条件](#事前条件)
- [手順](#手順)
- [関係](#関係)


## 概要

[OPS-AUTH-001](../../operations/auth/OPS-AUTH-001.md) の復元手順どおりに予備環境へ復元し、データの整合性とログインの確認まで行えることを演習で確認する。

**理由**: 復元は手順書があるだけでは不十分で、実際に完了判定まで到達できることを演習で確かめる必要があるためである。

## 基本情報
| 項目 | 内容 |
|---|---|
| 対象 | [OPS-AUTH-001](../../operations/auth/OPS-AUTH-001.md) |
| 種別 | 受け入れ |
| 自動化 | 未実施 |

## 事前条件
- 復元可能なバックアップと予備環境が用意されている

## 手順
| 行うこと | 期待結果 |
|---|---|
| 障害発生直前の復元点を選び、予備環境へ復元 | 復元がエラーなく完了する |
| ユーザー件数と失敗回数のデータを確認 | 復元時点の内容と一致する |
| 予備環境でログインを試行 | 正常にログインできる |

## 関係

### 上位

- 運用仕様: [認証DBのポイントインタイム復元（OPS-AUTH-001）](../../operations/auth/OPS-AUTH-001.md)

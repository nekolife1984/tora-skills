---
id: FLOW-AUTH-001
title: アカウントロック対応フロー
type: flow
domain: auth
component: common
status: approved
version: 1.0
created: 2026-11-20
updated: 2026-11-20
approved_by: sample-reviewer
approved_at: 2026-11-20
tags:
- tora/flow
upstream:
- REQ-AUTH-002
downstream:
- SPEC-AUTH-002
- STATE-AUTH-001
- PERM-AUTH-001
- TEST-AUTH-002
- TEST-AUTH-007
---

# アカウントロック対応フロー

> 識別: サンプル認証システム｜ID: FLOW-AUTH-001｜版: 1.0｜更新日: 2026-11-20｜状態: 承認済み（approved）
>
> 生成物につき編集禁止。正本は specs/ のYAMLである。
> このファイルは現在の項目のみを載せており、全仕様ではない。

[← 仕様目次へ戻る](../../index.md)

← 前の仕様書（機能仕様）: [アカウントロックの振る舞い（SPEC-AUTH-002）](../../specifications/common/auth/SPEC-AUTH-002.md)　｜　→ 次の仕様書（画面仕様）: [ログイン画面（SCR-AUTH-001）](../../specifications/frontend/auth/SCR-AUTH-001.md)

## 概要

ログインの失敗から、アカウントの[ロック](../../_project/glossary.md#アカウントロック)と解除までの業務全体の流れを定める。

**理由**: ロックの対応は画面の中だけで完結せず、通知と解除の依頼が絡むため、担当者と引渡しを含めた流れとして扱う。

## 基本情報
| 項目 | 内容 |
|---|---|
| 開始条件 | 利用者がログインを試行すること |
| 終了条件 | 認証に成功するか、ロックされたアカウントが所定の方法で解除され、通常の状態に戻ること |

## 業務フロー図
```mermaid
flowchart TD
    n6(["終了"])
    subgraph lane1["利用者"]
        n1["ログイン試行の受付"]
    end
    subgraph lane2["システム"]
        n2["失敗回数の記録と判定"]
        n3["アカウントのロックと通知"]
    end
    subgraph lane3["利用者・管理者"]
        n4["解除の受付"]
    end
    subgraph lane4["システム・管理者"]
        n5["ロックの解除"]
    end
    n1 -->|認証の成否| n2
    n2 -->|上限到達の有無| n3
    n3 -->|アカウントがロック中であること| n4
    n4 -->|解除の可否| n5
    n2 -->|上限に達しない| n6
```

*読み方: 段階の順序を表し、ラベルは段階間の引き継ぎと分岐の条件を表す。*

## 段階
| 段階 | 担当者 | 説明 | 引渡し条件 |
|---|---|---|---|
| ログイン試行の受付 | 利用者 | IDとパスワードを入力してログインを試行する | 認証の成否 |
| 失敗回数の記録と判定 | システム | 連続失敗回数を記録し、上限値と比べる | 上限到達の有無 |
| アカウントのロックと通知 | システム | 上限に達したらアカウントをロックし、利用者へ通知する | アカウントがロック中であること |
| 解除の受付 | 利用者・管理者 | 利用者はロック時間の経過を待つか、管理者へ解除を依頼する | 解除の可否 |
| ロックの解除 | システム・管理者 | 失敗回数をリセットし、アカウントを通常の状態に戻す | 再ログインが可能な状態 |

## 分岐
| 段階 | 条件 | 分岐先 |
|---|---|---|
| 失敗回数の記録と判定 | 上限に達しない | 終了 |

## 共通パラメータ
| 名前 | 値 | 単位 | 説明 |
|---|---|---|---|
| [auth.max_login_attempts](../../_project/params.md#auth-max_login_attempts) | 5 | 回 | アカウントロックまでの連続ログイン失敗回数 |
| [auth.lock_minutes](../../_project/params.md#auth-lock_minutes) | 30 | 分 | アカウントロックの継続時間 |

## 関係

### 上位

- 要件: [連続失敗したアカウントを一時的にロックする（REQ-AUTH-002）](../../requirements/auth/REQ-AUTH-002.md)

### 下流

- 機能仕様: [アカウントロックの振る舞い（SPEC-AUTH-002）](../../specifications/common/auth/SPEC-AUTH-002.md)
- 状態遷移: [アカウントの状態遷移（STATE-AUTH-001）](../../states/auth/STATE-AUTH-001.md)
- 権限マトリクス: [認証まわりの権限マトリクス（PERM-AUTH-001）](../../permissions/auth/PERM-AUTH-001.md)
- テスト仕様: [アカウントロックの確認（TEST-AUTH-002）](../../tests/auth/TEST-AUTH-002.md)
- テスト仕様: [アカウントロックから解除後の再ログインまでのE2E確認（TEST-AUTH-007）](../../tests/auth/TEST-AUTH-007.md)（検証する）

---

← 前の仕様書（機能仕様）: [アカウントロックの振る舞い（SPEC-AUTH-002）](../../specifications/common/auth/SPEC-AUTH-002.md)　｜　→ 次の仕様書（画面仕様）: [ログイン画面（SCR-AUTH-001）](../../specifications/frontend/auth/SCR-AUTH-001.md)

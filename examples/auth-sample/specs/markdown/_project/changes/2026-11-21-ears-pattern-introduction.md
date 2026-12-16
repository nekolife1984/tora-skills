# 機能仕様のルールへの EARS pattern の導入

> 生成物につき編集禁止。正本は specs/yaml/_plans/archive/2026-11-21-ears-pattern-introduction.change.yaml である。

[← 仕様目次へ戻る](../../index.md)

- 状態: 反映済み ／ 作成: 2026-11-21 ／ 承認: sample-reviewer（2026-11-21）
- 理由: ルールの書き方をそろえ、異常系の書き漏れに気づけるようにするため。

| 項目 | 種別 | 変更前 | 変更後 | 概要 |
|---|---|---|---|---|
| [ログイン処理の振る舞い（SPEC-AUTH-001）](../../specifications/common/auth/SPEC-AUTH-001.md) | 変更 | ルールに書き方の種類が付いていない | ルールに EARS の pattern（event-driven／unwanted）が付く | ログイン処理のルールへ pattern を付ける。  |
| [アカウントロックの振る舞い（SPEC-AUTH-002）](../../specifications/common/auth/SPEC-AUTH-002.md) | 変更 | ルールに書き方の種類が付いていない | ルールに EARS の pattern（event-driven／state-driven）が付く | アカウントロックのルールへ pattern を付ける。  |

変えない範囲:

| 項目 | 変えない振る舞い | 備考 |
|---|---|---|
| [ログイン処理の振る舞い（SPEC-AUTH-001）](../../specifications/common/auth/SPEC-AUTH-001.md) | ルールの内容そのもの | pattern は書き方の注記であり、振る舞いは変更しない。 |

影響候補:

| 項目 | 方向 | ホップ数 | 扱い | 備考 |
|---|---|---|---|---|
| [ログイン試行（論理）（DATA-AUTH-001）](../../data/logical/DATA-AUTH-001.md) | 下流 | 1 | 影響なし |  |
| [ユーザー（論理）（DATA-USER-001）](../../data/logical/DATA-USER-001.md) | 下流 | 1 | 影響なし |  |
| [認証サービス（バックエンド基本設計）（DES-AUTH-001）](../../designs/backend/DES-AUTH-001.md) | 下流 | 1 | 影響なし |  |
| [アカウントロック対応フロー（FLOW-AUTH-001）](../../flows/auth/FLOW-AUTH-001.md) | 上流 | 1 | 影響なし |  |
| [ログインAPI（IF-AUTH-001）](../../interfaces/IF-AUTH-001.md) | 下流 | 1 | 影響なし |  |
| [期限切れロックの自動解除ジョブ（JOB-AUTH-001）](../../jobs/auth/JOB-AUTH-001.md) | 下流 | 1 | 影響なし |  |
| [ロック件数の月次集計ジョブ（JOB-AUTH-002）](../../jobs/auth/JOB-AUTH-002.md) | 下流 | 1 | 影響なし |  |
| [認証まわりの権限マトリクス（PERM-AUTH-001）](../../permissions/auth/PERM-AUTH-001.md) | 下流 | 1 | 影響なし |  |
| [メールアドレスとパスワードでログインできる（REQ-AUTH-001）](../../requirements/auth/REQ-AUTH-001.md) | 上流 | 1 | 影響なし |  |
| [連続失敗したアカウントを一時的にロックする（REQ-AUTH-002）](../../requirements/auth/REQ-AUTH-002.md) | 上流 | 1 | 影響なし |  |
| [ログイン画面（SCR-AUTH-001）](../../specifications/frontend/auth/SCR-AUTH-001.md) | 下流 | 1 | 影響なし |  |
| [アカウントの状態遷移（STATE-AUTH-001）](../../states/auth/STATE-AUTH-001.md) | 下流 | 1 | 影響なし |  |
| [ログイン成功と失敗の確認（TEST-AUTH-001）](../../tests/auth/TEST-AUTH-001.md) | 下流 | 1 | 追随する | 異常系ルールへの unwanted の付与に伴い、確認観点の漏れを再確認するため要再確認の印を付けた。 |
| [アカウントロックの確認（TEST-AUTH-002）](../../tests/auth/TEST-AUTH-002.md) | 下流 | 1 | 影響なし |  |
| [users テーブル（物理）（PDATA-USER-001）](../../data/physical/PDATA-USER-001.md) | 下流 | 2 | 影響なし |  |
| [AuthService.login（詳細設計）（DDES-AUTH-001）](../../designs/backend/DDES-AUTH-001.md) | 下流 | 2 | 影響なし |  |
| [認証サービスのデプロイ（DEP-AUTH-001）](../../deployments/auth/DEP-AUTH-001.md) | 下流 | 2 | 影響なし |  |
| [ログイン画面（フロントエンド基本設計）（DES-AUTH-002）](../../designs/frontend/DES-AUTH-002.md) | 下流 | 2 | 影響なし |  |
| [認証DBのポイントインタイム復元（OPS-AUTH-001）](../../operations/auth/OPS-AUTH-001.md) | 下流 | 2 | 影響なし |  |
| [ログイン画面の表示と遷移の確認（TEST-AUTH-003）](../../tests/frontend/TEST-AUTH-003.md) | 下流 | 2 | 影響なし |  |
| [ジョブと権限と状態遷移の確認（TEST-AUTH-006）](../../tests/auth/TEST-AUTH-006.md) | 下流 | 2 | 影響なし |  |
| [デプロイと切り戻しの確認（TEST-AUTH-004）](../../tests/auth/TEST-AUTH-004.md) | 下流 | 3 | 影響なし |  |
| [認証DBの復元演習の確認（TEST-AUTH-005）](../../tests/auth/TEST-AUTH-005.md) | 下流 | 3 | 影響なし |  |

- [変更提案の一覧へ戻る](../changes.md)

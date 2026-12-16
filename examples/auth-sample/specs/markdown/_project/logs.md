# ログ一覧

> 生成物につき編集禁止。正本は specs/yaml/_project/logs.yaml である。

[← 仕様目次へ戻る](../index.md)

| イベント | 説明 | メッセージ | レベル | 記録項目 | 保持期間 | 監査 | 使っている項目 |
|---|---|---|---|---|---|---|---|
| <a id="auth-login_success"></a>auth.login_success | ログインが成功したときに記録する |  | 情報 | ユーザーID, 日時, IPアドレス | 1年 | 対象 | [ログイン処理の振る舞い（SPEC-AUTH-001）](../specifications/common/auth/SPEC-AUTH-001.md) |
| <a id="auth-login_failure"></a>auth.login_failure | ログインが失敗したときに記録する | ログインに失敗しました（ユーザーID: {ユーザーID}、失敗回数: {失敗回数}） | 警告 | ユーザーID, 日時, IPアドレス, 失敗回数 | 1年 | 対象 | [ログイン処理の振る舞い（SPEC-AUTH-001）](../specifications/common/auth/SPEC-AUTH-001.md) |
| <a id="auth-account_locked"></a>auth.account_locked | 連続した失敗でアカウントがロックされたときに記録する |  | 警告 | ユーザーID, 日時, ロック理由 | 3年 | 対象 | [ログイン処理の振る舞い（SPEC-AUTH-001）](../specifications/common/auth/SPEC-AUTH-001.md)、[ロック件数の月次集計ジョブ（JOB-AUTH-002）](../jobs/auth/JOB-AUTH-002.md) |
| <a id="auth-lock_released"></a>auth.lock_released | アカウントのロックが解除されたときに記録する |  | 情報 | ユーザーID, 日時, 解除方法 | 3年 | 対象 | [アカウントロックの振る舞い（SPEC-AUTH-002）](../specifications/common/auth/SPEC-AUTH-002.md)、[期限切れロックの自動解除ジョブ（JOB-AUTH-001）](../jobs/auth/JOB-AUTH-001.md) |

共通項目（全イベントに記録する）: 実行ID、対象業務日、入力版、処理版、出力識別子、照合結果、再実行元ID

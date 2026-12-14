# 共通パラメータ

> 生成物につき編集禁止。正本は specs/yaml/_project/params.yaml である。

[← 仕様目次へ戻る](../index.md)

| 名前 | 値 | 単位 | 説明 | 使っている項目 |
|---|---|---|---|---|
| <a id="auth-max_login_attempts"></a>auth.max_login_attempts | 5 | 回 | アカウントロックまでの連続ログイン失敗回数 | [アカウントロック対応フロー（FLOW-AUTH-001）](../flows/auth/FLOW-AUTH-001.md)、[アカウントロックの振る舞い（SPEC-AUTH-002）](../specifications/common/auth/SPEC-AUTH-002.md)、[アカウントの状態遷移（STATE-AUTH-001）](../states/auth/STATE-AUTH-001.md) |
| <a id="auth-lock_minutes"></a>auth.lock_minutes | 30 | 分 | アカウントロックの継続時間 | [アカウントロック対応フロー（FLOW-AUTH-001）](../flows/auth/FLOW-AUTH-001.md)、[アカウントロックの振る舞い（SPEC-AUTH-002）](../specifications/common/auth/SPEC-AUTH-002.md)、[アカウントの状態遷移（STATE-AUTH-001）](../states/auth/STATE-AUTH-001.md)、[期限切れロックの自動解除ジョブ（JOB-AUTH-001）](../jobs/auth/JOB-AUTH-001.md) |

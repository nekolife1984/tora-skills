# 通知一覧

> 生成物につき編集禁止。正本は specs/yaml/_project/notifications.yaml である。

[← 仕様目次へ戻る](../index.md)

| イベント | 説明 | 送信先 | 件名 | 文面 | 埋め込み項目 | 使っている項目 |
|---|---|---|---|---|---|---|
| <a id="auth-account_locked_mail"></a>auth.account_locked_mail | アカウントがロックされたときに本人へ知らせる | メール | アカウントをロックしました | ログインの失敗が続いたため、アカウント（{ユーザーID}）をロックしました。{ロック解除予定日時}以降に再度お試しください。 | ユーザーID, ロック解除予定日時 | [アカウントロックの振る舞い（SPEC-AUTH-002）](../specifications/common/auth/SPEC-AUTH-002.md) |

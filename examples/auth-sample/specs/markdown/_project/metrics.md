# 計測イベント一覧

> 生成物につき編集禁止。正本は specs/yaml/_project/metrics.yaml である。

| 名前 | 業務上の意味 | 発火条件 | 発生元 | 属性 | 重複時の数え方 | 使っている項目 |
|---|---|---|---|---|---|---|
| auth.login_succeeded | ログインが成功したこと | ログインAPIが成功応答を返したとき | クライアント（ログイン画面） | ユーザーID, 日時 | 同じ操作の再送で複数回発火しても1回として数える | [ログイン処理の振る舞い（SPEC-AUTH-001）](../specifications/common/auth/SPEC-AUTH-001.md) |
| auth.lock_screen_viewed | アカウントロックの案内が表示されたこと | ロック中にログインが試行され、案内が表示されたとき | クライアント（ログイン画面） | 日時 | 表示のたびに数える | [ログインAPI（IF-AUTH-001）](../interfaces/IF-AUTH-001.md) |

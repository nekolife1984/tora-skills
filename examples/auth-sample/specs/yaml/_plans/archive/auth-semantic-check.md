# 意味的チェック: auth（見本）

- 対象: SPEC-AUTH-002 アカウントロックの振る舞い
- 実施日: 2026-11-20
- 材料: 正本YAML、登録簿（params、errors、logs）、TEST-AUTH-002、impl/ のコード
- 注意: この判定はAIの所見であり、証拠ではない。最終判定はテストの実行結果と人の確認で行う。
- 見本の impl/ は impl_check 用のダミーであり、機械チェック（ID参照）は通るが中身は未実装である。意味的チェックでは、その差が判定に出る。

## SPEC-AUTH-002 アカウントロックの振る舞い

| 条件 | 判定 | 根拠箇所 | 備考 |
|---|---|---|---|
| E1: 失敗回数が5に達したら locked_until に現在時刻+30分を設定する | 未充足 | src/auth/login.py: login() | login() は NotImplementedError のみで、失敗回数の判定も locked_until の設定も無い。境界値5回と30分は params（auth.max_login_attempts=5、auth.lock_minutes=30）と仕様側では一致 |
| S1: ロック期間中はパスワード照合を行わず AUTH_LOCKED を返す | 未充足 | src/auth/login.py: login() | login() にロック判定が無く、コード全体に AUTH_LOCKED が存在しない |
| E2: ロック期間が過ぎたら失敗回数を0に戻す | 未充足 | src/auth/login.py: login(); src/auth/unlock_job.py: run_unlock_job() | login() に該当処理が無い。unlock_job.py は return 0 のスタブで、解除処理は無い。解除は JOB-AUTH-001 の範囲でもある |
| ロック解除を auth.lock_released としてログに出す | 未充足 | src/auth/unlock_job.py: run_unlock_job() | コード全体に lock_released が存在しない |
| エラー E-AUTH-003 を返す | 未充足 | src/auth/login.py: login() | コード全体に E-AUTH-003 が存在しない |

## 集計（所見ベースの参考値）

条件5件のうち、充足0件、部分的0件、未充足5件、不明0件である。
機械チェックの参照カバー率とは別の数え方であり、混ぜて扱わない。

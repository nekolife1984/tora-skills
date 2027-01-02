<!-- 定義からの生成物です。編集は definitions/ の正本で行ってください。 -->

# 運用の項目と登録簿

項目IDは `種別-ドメイン-連番` の形式で書きます（例 `REQ-COMMON-001`）。
上流リンクには関係を示す `relation` と参照先の `id` を書きます。
下流は参照の逆引きで表示します。
状態と承認は記録から導出します。

## 核の項目からの参照

TEST の `upstream` で `verifies` を使い、JOB・DEP・OPS を参照できます。

## ジョブ（JOB）

| 欄 | 表示名 | 型 | 必須条件 | 表示 | 選択肢・参照先 |
| --- | --- | --- | --- | --- | --- |
| `id` | 項目ID | ID | 必須 | 単記 |  |
| `title` | タイトル | 文字列 | 必須 | 見出し |  |
| `description` | 概要 | 文字列 | 必須 | 本文 |  |
| `rationale` | 理由 | 文字列 | 必須 | 本文 |  |
| `component` | 構成要素 | 文字列 | 任意 | 単記 |  |
| `owner` | 担当 | 文字列 | 任意 | 単記 |  |
| `tags` | タグ | 文字列の一覧 | 任意 | 一覧 |  |
| `open_questions` | 未決事項 | 文字列の一覧 | 任意 | 一覧 |  |
| `pending_confirmations` | 確認待ち | 行の一覧 | 任意 | 表 |  |
| `pending_confirmations[].what` | 確認内容 | 文字列 | 必須 | 単記 |  |
| `pending_confirmations[].owner` | 担当 | 文字列 | 必須 | 単記 |  |
| `pending_confirmations[].evidence` | 必要な証拠 | 文字列 | 必須 | 単記 |  |
| `pending_confirmations[].blocks` | 停止する工程 | 文字列 | 必須 | 単記 |  |
| `pending_confirmations[].due` | 期限 | 文字列 | 任意 | 単記 |  |
| `pending_confirmations[].target` | 対象ID | 文字列 | 任意 | 単記 |  |
| `uses_terms` | 用語 | 登録簿参照 | 任意 | 一覧 | 用語集の `term` |
| `uses_params` | パラメータ | 登録簿参照 | 任意 | 一覧 | パラメータの `name` |
| `upstream` | 上流 | 上流リンク | 必須、1件以上 | 表 | 満たす要件（satisfies → REQ）、根拠（based_on → DEC・SPEC） |
| `dependencies` | 依存ジョブ | 行の一覧 | 任意 | 表 |  |
| `dependencies[].job` | 先行ジョブ | 項目参照 | 必須 | 単記 | JOB |
| `dependencies[].condition` | 条件 | 文字列 | 任意 | 単記 |  |
| `trigger` | 契機 | 文字列 | 必須 | 単記 |  |
| `schedule` | スケジュール | 文字列 | 任意 | 単記 |  |
| `uses_calendars` | カレンダー | 登録簿参照 | 任意 | 一覧 | カレンダー登録簿の `name` |
| `uses_notifications` | 通知 | 登録簿参照 | 任意 | 一覧 | 通知登録簿の `event` |
| `uses_logs` | ログ | 登録簿参照 | 任意 | 一覧 | ログ登録簿の `event` |
| `steps` | 手順 | 文字列の一覧 | 必須、1件以上 | 一覧 |  |
| `retry` | 再試行 | 文字列 | 必須 | 本文 |  |

## 配備（DEP）

| 欄 | 表示名 | 型 | 必須条件 | 表示 | 選択肢・参照先 |
| --- | --- | --- | --- | --- | --- |
| `id` | 項目ID | ID | 必須 | 単記 |  |
| `title` | タイトル | 文字列 | 必須 | 見出し |  |
| `description` | 概要 | 文字列 | 必須 | 本文 |  |
| `rationale` | 理由 | 文字列 | 必須 | 本文 |  |
| `component` | 構成要素 | 文字列 | 任意 | 単記 |  |
| `owner` | 担当 | 文字列 | 任意 | 単記 |  |
| `tags` | タグ | 文字列の一覧 | 任意 | 一覧 |  |
| `open_questions` | 未決事項 | 文字列の一覧 | 任意 | 一覧 |  |
| `pending_confirmations` | 確認待ち | 行の一覧 | 任意 | 表 |  |
| `pending_confirmations[].what` | 確認内容 | 文字列 | 必須 | 単記 |  |
| `pending_confirmations[].owner` | 担当 | 文字列 | 必須 | 単記 |  |
| `pending_confirmations[].evidence` | 必要な証拠 | 文字列 | 必須 | 単記 |  |
| `pending_confirmations[].blocks` | 停止する工程 | 文字列 | 必須 | 単記 |  |
| `pending_confirmations[].due` | 期限 | 文字列 | 任意 | 単記 |  |
| `pending_confirmations[].target` | 対象ID | 文字列 | 任意 | 単記 |  |
| `uses_terms` | 用語 | 登録簿参照 | 任意 | 一覧 | 用語集の `term` |
| `uses_params` | パラメータ | 登録簿参照 | 任意 | 一覧 | パラメータの `name` |
| `upstream` | 上流 | 上流リンク | 必須、1件以上 | 表 | 根拠（based_on → DEC・JOB） |
| `environments` | 環境 | 文字列の一覧 | 必須、1件以上 | 一覧 |  |
| `components` | 構成要素 | 行の一覧 | 必須、1件以上 | 表 |  |
| `components[].name` | 名前 | 文字列 | 必須 | 単記 |  |
| `components[].artifact` | 成果物 | 文字列 | 必須 | 単記 |  |
| `components[].environment` | 環境 | 文字列 | 必須 | 単記 |  |
| `steps` | 手順 | 文字列の一覧 | 必須、1件以上 | 一覧 |  |
| `rollback` | 切り戻し | 文字列 | 必須 | 本文 |  |

## 運用（OPS）

| 欄 | 表示名 | 型 | 必須条件 | 表示 | 選択肢・参照先 |
| --- | --- | --- | --- | --- | --- |
| `id` | 項目ID | ID | 必須 | 単記 |  |
| `title` | タイトル | 文字列 | 必須 | 見出し |  |
| `description` | 概要 | 文字列 | 必須 | 本文 |  |
| `rationale` | 理由 | 文字列 | 必須 | 本文 |  |
| `component` | 構成要素 | 文字列 | 任意 | 単記 |  |
| `owner` | 担当 | 文字列 | 任意 | 単記 |  |
| `tags` | タグ | 文字列の一覧 | 任意 | 一覧 |  |
| `open_questions` | 未決事項 | 文字列の一覧 | 任意 | 一覧 |  |
| `pending_confirmations` | 確認待ち | 行の一覧 | 任意 | 表 |  |
| `pending_confirmations[].what` | 確認内容 | 文字列 | 必須 | 単記 |  |
| `pending_confirmations[].owner` | 担当 | 文字列 | 必須 | 単記 |  |
| `pending_confirmations[].evidence` | 必要な証拠 | 文字列 | 必須 | 単記 |  |
| `pending_confirmations[].blocks` | 停止する工程 | 文字列 | 必須 | 単記 |  |
| `pending_confirmations[].due` | 期限 | 文字列 | 任意 | 単記 |  |
| `pending_confirmations[].target` | 対象ID | 文字列 | 任意 | 単記 |  |
| `uses_terms` | 用語 | 登録簿参照 | 任意 | 一覧 | 用語集の `term` |
| `uses_params` | パラメータ | 登録簿参照 | 任意 | 一覧 | パラメータの `name` |
| `upstream` | 上流 | 上流リンク | 必須、1件以上 | 表 | 根拠（based_on → DEC・DEP・JOB） |
| `trigger` | 契機 | 文字列 | 必須 | 単記 |  |
| `steps` | 手順 | 行の一覧 | 必須、1件以上 | 表 |  |
| `steps[].actor` | 担当 | 文字列 | 必須 | 単記 |  |
| `steps[].action` | 操作 | 文字列 | 必須 | 単記 |  |
| `steps[].expected` | 完了条件 | 文字列 | 必須 | 単記 |  |
| `uses_logs` | ログ | 登録簿参照 | 任意 | 一覧 | ログ登録簿の `event` |
| `uses_metrics` | 計測指標 | 登録簿参照 | 任意 | 一覧 | 指標登録簿の `name` |
| `uses_notifications` | 通知 | 登録簿参照 | 任意 | 一覧 | 通知登録簿の `event` |
| `escalation` | エスカレーション | 文字列 | 必須 | 本文 |  |

## 外部システム登録簿（external_systems）

| 欄 | 表示名 | 型 | 必須条件 | 表示 | 選択肢・参照先 |
| --- | --- | --- | --- | --- | --- |
| `systems` | 外部システム | 行の一覧 | 必須 | 表 |  |
| `systems[].name` | 名前 | 文字列 | 必須 | 単記 |  |
| `systems[].purpose` | 用途 | 文字列 | 必須 | 本文 |  |
| `systems[].contact` | 連絡先 | 文字列 | 必須 | 単記 |  |

## ログ登録簿（logs）

| 欄 | 表示名 | 型 | 必須条件 | 表示 | 選択肢・参照先 |
| --- | --- | --- | --- | --- | --- |
| `events` | ログイベント | 行の一覧 | 必須 | 表 |  |
| `events[].event` | イベント名 | 文字列 | 必須 | 単記 |  |
| `events[].severity` | 重大度 | 選択 | 必須 | 単記 | 情報（info）、警告（warning）、エラー（error）、重大（critical） |
| `events[].trigger` | 契機 | 文字列 | 必須 | 単記 |  |
| `events[].fields` | 記録項目 | 文字列の一覧 | 必須 | 一覧 |  |

## 指標登録簿（metrics）

| 欄 | 表示名 | 型 | 必須条件 | 表示 | 選択肢・参照先 |
| --- | --- | --- | --- | --- | --- |
| `metrics` | 指標 | 行の一覧 | 必須 | 表 |  |
| `metrics[].name` | 名前 | 文字列 | 必須 | 単記 |  |
| `metrics[].unit` | 単位 | 文字列 | 必須 | 単記 |  |
| `metrics[].aggregation` | 集計方法 | 文字列 | 必須 | 単記 |  |
| `metrics[].source` | 計測元 | 文字列 | 必須 | 単記 |  |

## カレンダー登録簿（calendars）

| 欄 | 表示名 | 型 | 必須条件 | 表示 | 選択肢・参照先 |
| --- | --- | --- | --- | --- | --- |
| `calendars` | カレンダー | 行の一覧 | 必須 | 表 |  |
| `calendars[].name` | 名前 | 文字列 | 必須 | 単記 |  |
| `calendars[].timezone` | タイムゾーン | 文字列 | 必須 | 単記 |  |
| `calendars[].business_days` | 営業日の規則 | 文字列 | 必須 | 本文 |  |
| `calendars[].exceptions` | 例外日 | 文字列の一覧 | 任意 | 一覧 |  |

## 通知登録簿（notifications）

| 欄 | 表示名 | 型 | 必須条件 | 表示 | 選択肢・参照先 |
| --- | --- | --- | --- | --- | --- |
| `notifications` | 通知 | 行の一覧 | 必須 | 表 |  |
| `notifications[].event` | イベント名 | 文字列 | 必須 | 単記 |  |
| `notifications[].trigger` | 契機 | 文字列 | 必須 | 単記 |  |
| `notifications[].channel` | 通知手段 | 文字列 | 必須 | 単記 |  |
| `notifications[].recipient` | 宛先 | 文字列 | 必須 | 単記 |  |
| `notifications[].message` | 通知内容 | 文字列 | 必須 | 本文 |  |

## 検証の区分

- エラー（構造破損、壊れた参照、未有効パックの項目・登録簿・参照、承認記録の不備）
- 警告（内容の妥当性に関する判断）

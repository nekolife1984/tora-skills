<!-- 定義からの生成物です。編集は definitions/ の正本で行ってください。 -->

# データの項目と登録簿

項目IDは `種別-ドメイン-連番` の形式で書きます（例 `REQ-COMMON-001`）。
上流リンクには関係を示す `relation` と参照先の `id` を書きます。
下流は参照の逆引きで表示します。
状態と承認は記録から導出します。

## 核の項目からの参照

SPEC の `upstream` で `based_on` を使い、IF・DATA・PERM を参照できます。
SPEC の `uses_errors` にはエラー登録簿の `code` を列挙できます。
TEST の `upstream` で `verifies` を使い、IF・DATA・PDATA・PERM を参照できます。

## インターフェース（IF）

出力の各行には name、type を書き、required は省いてください。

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
| `kind` | 種類 | 選択 | 必須 | 単記 | API（api）、ファイル（file）、メッセージ（message）、その他（other） |
| `participants` | 参加者 | 行の一覧 | 必須、1件以上 | 表 |  |
| `participants[].system` | 外部システム | 登録簿キー | 必須 | 単記 | 外部システム登録簿の `name` |
| `participants[].role` | 役割 | 文字列 | 必須 | 単記 |  |
| `protocol` | 通信方式 | 文字列 | 必須 | 単記 |  |
| `endpoint` | 接続先 | 文字列 | 必須 | 単記 |  |
| `method` | メソッド | 文字列 | 任意 | 単記 |  |
| `inputs` | 入力 | 行の一覧 | 必須 | 表 |  |
| `inputs[].name` | 名前 | 文字列 | 必須 | 単記 |  |
| `inputs[].type` | 型 | 文字列 | 必須 | 単記 |  |
| `inputs[].required` | 必須 | 真偽値 | 必須 | 単記 |  |
| `outputs` | 出力 | 行の一覧 | 必須 | 表 |  |
| `outputs[].name` | 名前 | 文字列 | 必須 | 単記 |  |
| `outputs[].type` | 型 | 文字列 | 必須 | 単記 |  |
| `uses_errors` | エラー | 登録簿参照 | 任意 | 一覧 | エラー登録簿の `code` |
| `idempotency` | 冪等性 | 文字列 | 必須 | 本文 |  |
| `auth` | 認証方式 | 文字列 | 必須 | 単記 |  |

## 論理データ（DATA）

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
| `upstream` | 上流 | 上流リンク | 必須、1件以上 | 表 | 満たす要件（satisfies → REQ）、根拠（based_on → DEC・SPEC・DATA） |
| `attributes` | 属性 | 行の一覧 | 必須、1件以上 | 表 | キーは `name` |
| `attributes[].name` | 名前 | 文字列 | 必須 | 単記 |  |
| `attributes[].type` | 型 | 文字列 | 必須 | 単記 |  |
| `attributes[].required` | 必須 | 真偽値 | 必須 | 単記 |  |
| `attributes[].key` | キー | 真偽値 | 必須 | 単記 |  |
| `attributes[].description` | 説明 | 文字列 | 必須 | 単記 |  |
| `attributes[].reference` | 参照先 | 項目参照 | 任意 | 単記 | DATA |
| `relationships` | 関係 | 行の一覧 | 任意 | 表 |  |
| `relationships[].target` | 相手 | 項目参照 | 必須 | 単記 | DATA |
| `relationships[].kind` | 種類 | 文字列 | 必須 | 単記 |  |
| `relationships[].cardinality` | 多重度 | 文字列 | 必須 | 単記 |  |
| `relationships[].description` | 説明 | 文字列 | 必須 | 単記 |  |

## 物理データ（PDATA）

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
| `upstream` | 上流 | 上流リンク | 必須、1件以上 | 表 | 実現する論理データ（realizes → DATA）、根拠（based_on → DEC）、`realizes` が必須 |
| `table` | 表名 | 文字列 | 必須 | 単記 |  |
| `columns` | 列 | 行の一覧 | 必須、1件以上 | 表 | キーは `name` |
| `columns[].name` | 名前 | 文字列 | 必須 | 単記 |  |
| `columns[].type` | 型 | 文字列 | 必須 | 単記 |  |
| `columns[].nullable` | NULL可 | 真偽値 | 必須 | 単記 |  |
| `columns[].key` | キー | 真偽値 | 必須 | 単記 |  |
| `columns[].default` | 既定値 | 任意の値 | 任意 | 単記 |  |
| `indexes` | 索引 | 行の一覧 | 任意 | 表 |  |
| `indexes[].name` | 名前 | 文字列 | 必須 | 単記 |  |
| `indexes[].columns` | 対象列 | 項目内参照の一覧 | 必須、1件以上 | 一覧 | `columns[].name` |
| `indexes[].unique` | 一意 | 真偽値 | 必須 | 単記 |  |

## 権限（PERM）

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
| `upstream` | 上流 | 上流リンク | 必須、1件以上 | 表 | 満たす要件（satisfies → REQ）、適用方針（governed_by → POL）、根拠（based_on → DEC・SPEC・DATA・IF） |
| `roles` | 役割 | 行の一覧 | 必須、1件以上 | 表 | キーは `name` |
| `roles[].name` | 名前 | 文字列 | 必須 | 単記 |  |
| `roles[].description` | 説明 | 文字列 | 必須 | 単記 |  |
| `matrix` | 権限表 | 行の一覧 | 必須、1件以上 | 表 |  |
| `matrix[].role` | 役割 | 項目内参照 | 必須 | 単記 | `roles[].name` |
| `matrix[].target` | 対象 | 項目参照 | 必須 | 単記 | SPEC・DATA・IF |
| `matrix[].action` | 操作 | 文字列 | 必須 | 単記 |  |
| `matrix[].effect` | 判定 | 選択 | 必須 | 単記 | 許可（allow）、拒否（deny） |
| `matrix[].condition` | 条件 | 文字列 | 任意 | 単記 |  |

## エラー登録簿（errors）

| 欄 | 表示名 | 型 | 必須条件 | 表示 | 選択肢・参照先 |
| --- | --- | --- | --- | --- | --- |
| `errors` | エラー | 行の一覧 | 必須 | 表 |  |
| `errors[].code` | コード | 文字列 | 必須 | 単記 |  |
| `errors[].message` | メッセージ | 文字列 | 必須 | 単記 |  |
| `errors[].severity` | 重大度 | 選択 | 必須 | 単記 | 情報（info）、警告（warning）、エラー（error）、重大（critical） |
| `errors[].remedy` | 対処 | 文字列 | 必須 | 本文 |  |

## 検証の区分

- エラー（構造破損、壊れた参照、未有効パックの項目・登録簿・参照、承認記録の不備）
- 警告（内容の妥当性に関する判断）

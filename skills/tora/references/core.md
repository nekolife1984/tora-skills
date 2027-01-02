<!-- 定義からの生成物です。編集は definitions/ の正本で行ってください。 -->

# 核の項目と登録簿

項目IDは `種別-ドメイン-連番` の形式で書きます（例 `REQ-COMMON-001`）。
上流リンクには関係を示す `relation` と参照先の `id` を書きます。
下流は参照の逆引きで表示します。
状態と承認は記録から導出します。

## 要件（REQ）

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
| `upstream` | 上流 | 上流リンク | 任意 | 表 | 適用方針（governed_by → POL）、根拠（based_on → DEC・REQ） |
| `source` | 発生源 | 文字列 | 任意 | 単記 |  |
| `priority` | 優先度 | 選択 | 必須 | 単記 | 必須（must）、推奨（should）、任意（could） |
| `category` | 分類 | 文字列 | 任意 | 単記 |  |
| `constraints` | 制約 | 文字列の一覧 | 任意 | 一覧 |  |
| `examples` | 具体例 | 行の一覧 | 任意 | 表 |  |
| `examples[].given` | 前提 | 文字列 | 必須 | 単記 |  |
| `examples[].when` | 契機 | 文字列 | 必須 | 単記 |  |
| `examples[].then` | 結果 | 文字列 | 必須 | 単記 |  |
| `verification_method` | 確認方法 | 選択 | 任意 | 単記 | テスト（test）、点検（inspection）、分析（analysis）、実演（demonstration） |

## 仕様（SPEC）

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
| `upstream` | 上流 | 上流リンク | 必須、1件以上 | 表 | 満たす要件（satisfies → REQ）、根拠（based_on → DEC・SPEC）、適用方針（governed_by → POL） |
| `preconditions` | 前提条件 | 文字列の一覧 | 任意 | 一覧 |  |
| `postconditions` | 事後条件 | 文字列の一覧 | 任意 | 一覧 |  |
| `inputs` | 入力 | 行の一覧 | 任意 | 表 |  |
| `inputs[].name` | 名前 | 文字列 | 必須 | 単記 |  |
| `inputs[].type` | 型 | 文字列 | 必須 | 単記 |  |
| `inputs[].required` | 必須 | 真偽値 | 必須 | 単記 |  |
| `inputs[].rule` | 制約 | 文字列 | 任意 | 単記 |  |
| `outputs` | 出力 | 行の一覧 | 任意 | 表 |  |
| `outputs[].name` | 名前 | 文字列 | 必須 | 単記 |  |
| `outputs[].type` | 型 | 文字列 | 必須 | 単記 |  |
| `rules` | 振る舞い | 行の一覧 | 必須、1件以上 | 表 |  |
| `rules[].id` | 規則ID | 文字列 | 必須 | 単記 |  |
| `rules[].pattern` | 定型 | 選択 | 必須 | 単記 | 常時（ubiquitous）、契機（event-driven）、状態（state-driven）、任意（optional）、異常（unwanted）、その他（plain） |
| `rules[].text` | 規則 | 文字列 | 必須 | 本文 |  |
| `rules[].verification_method` | 確認方法 | 選択 | 任意 | 単記 | テスト（test）、点検（inspection）、分析（analysis）、実演（demonstration）、検証できない（unverifiable） |
| `rules[].verification_note` | 確認の補足 | 文字列 | 任意 | 本文 |  |
| `exceptions` | 例外 | 行の一覧 | 任意 | 表 |  |
| `exceptions[].code` | コード | 文字列 | 必須 | 単記 |  |
| `exceptions[].condition` | 条件 | 文字列 | 必須 | 単記 |  |
| `exceptions[].message` | メッセージ | 文字列 | 必須 | 単記 |  |
| `verification_method` | 確認方法 | 選択 | 任意 | 単記 | テスト（test）、点検（inspection）、分析（analysis）、実演（demonstration） |

## テスト（TEST）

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
| `upstream` | 上流 | 上流リンク | 必須、1件以上 | 表 | 検証対象（verifies → SPEC・REQ） |
| `kind` | テストの種類 | 選択 | 必須 | 単記 | 受入（acceptance）、回帰（regression）、単体（unit）、結合（integration） |
| `preconditions` | 前提条件 | 文字列の一覧 | 任意 | 一覧 |  |
| `steps` | 手順 | 行の一覧 | 必須、1件以上 | 表 |  |
| `steps[].action` | 操作 | 文字列 | 必須 | 単記 |  |
| `steps[].expected` | 期待結果 | 文字列 | 必須 | 単記 |  |
| `automation` | 自動化 | 選択 | 必須 | 単記 | 未実施（not_yet）、自動化済み（automated）、対象外（not_applicable） |
| `code_ref` | テストコードの参照 | 文字列 | 自動化が「自動化済み」のとき必須 | 単記 |  |

## 決定記録（DEC）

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
| `upstream` | 上流 | 上流リンク | 任意 | 表 | 根拠（based_on → REQ・POL・DEC）、置き換える決定（supersedes → DEC） |
| `context` | 背景 | 文字列 | 必須 | 本文 |  |
| `basis` | 決定の区分 | 選択 | 必須 | 単記 | 決まったこと（agreed）、おまかせで決めたこと（delegated） |
| `delegation` | 委任された範囲 | 文字列 | 決定の区分が「おまかせで決めたこと」のとき必須 | 本文 |  |
| `decision` | 決定内容 | 文字列 | 必須 | 本文 |  |
| `alternatives` | 見送り案 | 行の一覧 | 任意 | 表 |  |
| `alternatives[].option` | 案 | 文字列 | 必須 | 単記 |  |
| `alternatives[].rejected_reason` | 見送り理由 | 文字列 | 必須 | 単記 |  |
| `consequences` | 影響 | 文字列 | 必須 | 本文 |  |

## 方針（POL）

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
| `upstream` | 上流 | 上流リンク | 任意 | 表 | 根拠（based_on → DEC・POL） |
| `scope` | 適用範囲 | 文字列 | 必須 | 単記 |  |
| `policy` | 方針の本文 | 文字列 | 必須 | 本文 |  |
| `exceptions` | 例外 | 文字列の一覧 | 任意 | 一覧 |  |
| `reference` | 外部文書 | 文字列 | 任意 | 単記 |  |

## 用語集（glossary）

| 欄 | 表示名 | 型 | 必須条件 | 表示 | 選択肢・参照先 |
| --- | --- | --- | --- | --- | --- |
| `terms` | 用語 | 行の一覧 | 必須 | 表 |  |
| `terms[].term` | 用語 | 文字列 | 必須 | 単記 |  |
| `terms[].aliases` | 別名 | 文字列の一覧 | 任意 | 一覧 |  |
| `terms[].deprecated_synonyms` | 非推奨同義語 | 文字列の一覧 | 任意 | 一覧 |  |
| `terms[].definition` | 定義 | 文字列 | 必須 | 本文 |  |

## パラメータ（params）

| 欄 | 表示名 | 型 | 必須条件 | 表示 | 選択肢・参照先 |
| --- | --- | --- | --- | --- | --- |
| `parameters` | パラメータ | 行の一覧 | 必須 | 表 |  |
| `parameters[].name` | 名前 | 文字列 | 必須 | 単記 |  |
| `parameters[].value` | 値 | 任意の値 | 必須 | 単記 |  |
| `parameters[].unit` | 単位 | 文字列 | 任意 | 単記 |  |
| `parameters[].description` | 説明 | 文字列 | 任意 | 本文 |  |

## 検証の区分

- エラー（構造破損、壊れた参照、未有効パックの項目・登録簿・参照、承認記録の不備）
- 警告（内容の妥当性に関する判断）

<!-- 定義からの生成物です。編集は definitions/ の正本で行ってください。 -->

# 設計の項目と登録簿

項目IDは `種別-ドメイン-連番` の形式で書きます（例 `REQ-COMMON-001`）。
上流リンクには関係を示す `relation` と参照先の `id` を書きます。
下流は参照の逆引きで表示します。
状態と承認は記録から導出します。

## 核の項目からの参照

SPEC の `upstream` で `based_on` を使い、NFR を参照できます。
TEST の `upstream` で `verifies` を使い、DES・DDES・NFR を参照できます。

## 設計（DES）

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
| `upstream` | 上流 | 上流リンク | 必須、1件以上 | 表 | 実現する仕様（realizes → SPEC）、満たす要件（satisfies → REQ）、根拠（based_on → DEC・DES・NFR） |
| `components` | 構成要素 | 行の一覧 | 必須、1件以上 | 表 |  |
| `components[].name` | 名前 | 文字列 | 必須 | 単記 |  |
| `components[].responsibility` | 責務 | 文字列 | 必須 | 単記 |  |
| `components[].technology` | 技術 | 文字列 | 必須 | 単記 |  |

## 詳細設計（DDES）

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
| `upstream` | 上流 | 上流リンク | 必須、1件以上 | 表 | 詳細化する設計（details → DES）、根拠（based_on → DEC・SPEC・NFR）、`details` が必須 |
| `modules` | モジュール | 行の一覧 | 必須、1件以上 | 表 |  |
| `modules[].name` | 名前 | 文字列 | 必須 | 単記 |  |
| `modules[].path` | パス | 文字列 | 必須 | 単記 |  |
| `modules[].responsibility` | 責務 | 文字列 | 必須 | 単記 |  |
| `processing` | 処理の詳細 | 文字列 | 必須 | 本文 |  |

## 非機能要件（NFR）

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
| `upstream` | 上流 | 上流リンク | 必須、1件以上 | 表 | 満たす要件（satisfies → REQ）、適用方針（governed_by → POL）、根拠（based_on → DEC・SPEC） |
| `category` | 分類 | 選択 | 必須 | 単記 | 性能（performance）、可用性（availability）、セキュリティ（security）、保守性（maintainability）、その他（other） |
| `measures` | 測定 | 行の一覧 | 必須、1件以上 | 表 |  |
| `measures[].indicator` | 指標 | 文字列 | 必須 | 単記 |  |
| `measures[].goal` | 目標値 | 文字列 | 必須 | 単記 |  |
| `measures[].method` | 測定方法 | 文字列 | 必須 | 単記 |  |
| `verification_method` | 確認方法 | 選択 | 任意 | 単記 | テスト（test）、点検（inspection）、分析（analysis）、実演（demonstration） |

## 検証の区分

- エラー（構造破損、壊れた参照、未有効パックの項目・登録簿・参照、承認記録の不備）
- 警告（内容の妥当性に関する判断）

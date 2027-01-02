<!-- 定義からの生成物です。編集は definitions/ の正本で行ってください。 -->

# 画面の項目と登録簿

項目IDは `種別-ドメイン-連番` の形式で書きます（例 `REQ-COMMON-001`）。
上流リンクには関係を示す `relation` と参照先の `id` を書きます。
下流は参照の逆引きで表示します。
状態と承認は記録から導出します。

## 画面サンプルの提案

配置や操作の流れ、入力エラー時の表示を文章だけで決めにくいときは、画面サンプルの提案を検討します。
画面サンプルはPoCの一形態で、聞き取りのPoC先行の認識合わせで選んだ場合のほか、仕様作成中に決めにくさが分かった場合も提案できます。
ただし、聞き取りでPoC先行を断られた場合、または文章で仕様を固めるよう指定された場合は、その目的と同じ目的で画面サンプルを再提案しません。別の目的や無関係な新しい変更では改めて提案できます。
利用者と操作場面を人に確認し、サンプルで表示内容、操作順、操作後の状態を確かめてもらいます。
サンプルには実データを使わず、架空のデータで作ります。個人情報や認証情報を含む材料しかない場合は、サンプルを作る前、遅くとも依頼者に見せる前と保存する前に伏せます。伏せた内容は書き戻しのときも仕様へ転記しません。
確認の範囲は、配置（情報の優先順位、主な操作の分かりやすさ、見切れや重なり）、操作（順序、遷移先、戻り先、無効になる条件）、状態（関係する初期・空・読み込み中・成功・失敗や入力エラー・権限なし）です。
確認する幅は利用場面から決め、対象の機器が分かればその幅で確かめます。スマートフォン中心なら狭い幅（目安390px）と通常幅、PC中心なら通常幅（目安1280px）と狭めた幅で、見切れ・重なり・横スクロール・押せる大きさ・主な操作・戻り先を確かめます。
書き戻しは、決まったこと・未決・見送りを分けてから行います。要件と仕様の規則（入力エラーの文言と条件を含む）はREQとSPEC、表示と操作はSCRの `elements` と `actions`、操作の流れはFLOW、状態遷移はSTATE、共通の色・余白・文字の規則だけはデザイン登録簿とSCRの `uses_design` に書きます。
幅で変わる配置や表示の条件はSCRの説明かSPECの規則に書き、実機で確かめる必要があるものは確認方法の補足か確認待ちに残します。画面イメージは代表する状態と幅の1枚でよく、全ての幅は要りません。
未決は `open_questions` か `pending_confirmations` に残し、対象を登録して `validate` と `next` を実行し、正式なレビュー・提示・承認へ戻します。サンプルだけに残った決定がないか確かめ、サンプルと仕様が食い違えば仕様を正とし、変える場合は仕様を変更して再承認を受けます。
サンプルは書き戻しと正式承認の後も原則 `poc/` に材料として残し、正本にはしません。場所は変更記録の `references` に `{source: "画面サンプル poc/<日付>-<名前>/", version: "<確認した日付>"}` の形で残し、聞き取り記録の `agreed` には「画面サンプルは `poc/<日付>-<名前>/` に材料として残し、正本にはしない」と書きます。依頼者が削除を選んだら、削除したことと理由を同じ場所に記録します。
画面イメージは原則必須です。理由がある場合だけ省略し、その理由をSCRの `screen_image_reason` に書きます。イメージと理由の両方、またはどちらもない場合は検証エラーです。
採用した画面をSVGまたはPNGで `specs/yaml/assets/` に保存し、SCRの任意欄に `screen_image: screens/selection.svg` のように相対パスを書きます。
名前には文字、数字、下線、ハイフンを使い、拡張子は `.svg` か `.png` にします。絶対パス、親ディレクトリ、シンボリックリンクは使えません。
画像は8 MiB以下です。PNGは縦横各8192px以下、合計1600万画素以下、SVGはviewBoxかwidth・heightの縦横各8192以下です。画面ページの「画面イメージ」で確認できます。
SVGのルート要素には `xmlns="http://www.w3.org/2000/svg"` が必要です。SVGではscript、foreignObject、image、a、animate、イベント属性（on〜）、外部参照、DOCTYPE、ENTITY、コメント、処理命令は使えません。参照は同一文書内の `#id` だけにします。
通常のSVG属性、`xlink:href`（`#id` 参照のみ）、`xml:space`（`preserve` または `default`）が使えます。その他の名前空間付き属性は使えません。
PNGで使えるチャンクは `IHDR`、`IDAT`、`IEND` と、表示用の `PLTE`、`tRNS`、`gAMA`、`pHYs`、`sRGB` です。
`eXIf`、`tEXt`、`zTXt`、`iTXt` などのメタデータやその他のチャンクがあると検証エラーになります。許可されていないチャンクを除去したPNGを再登録してください。
画像を差し替えると、同じパスでもその画面を対象や上流に含む変更の仕様リビジョンが変わります。再レビュー、再提示、再承認を行います。
画面が下流の影響候補にある場合は、画像だけの差し替えでも現在の `impact_basis` で影響を判断し直します。

## 核の項目からの参照

TEST の `upstream` で `verifies` を使い、SCR・FLOW・STATE を参照できます。

## 画面（SCR）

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
| `upstream` | 上流 | 上流リンク | 必須、1件以上 | 表 | 満たす要件（satisfies → REQ）、実現する仕様（realizes → SPEC）、根拠（based_on → DEC・POL） |
| `screen_image` | 画面イメージ | PNG・SVGの相対パス | 任意 | 画像 |  |
| `screen_image_reason` | 画面イメージを省略する理由 | 文字列 | 任意 | 本文 |  |
| `elements` | 画面要素 | 行の一覧 | 必須、1件以上 | 表 |  |
| `elements[].name` | 名前 | 文字列 | 必須 | 単記 |  |
| `elements[].kind` | 種類 | 文字列 | 必須 | 単記 |  |
| `elements[].description` | 説明 | 文字列 | 必須 | 単記 |  |
| `actions` | 操作 | 行の一覧 | 必須 | 表 |  |
| `actions[].action` | 操作 | 文字列 | 必須 | 単記 |  |
| `actions[].calls` | 呼び出し先 | 項目参照 | 任意 | 単記 | SPEC・IF |
| `actions[].destination` | 遷移先 | 項目参照 | 任意 | 単記 | SCR |
| `actions[].condition` | 条件 | 文字列 | 任意 | 単記 |  |
| `uses_design` | デザイントークン | 登録簿参照 | 任意 | 一覧 | デザイン登録簿の `name` |

## フロー（FLOW）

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
| `upstream` | 上流 | 上流リンク | 必須、1件以上 | 表 | 満たす要件（satisfies → REQ）、根拠（based_on → DEC・POL） |
| `steps` | 手順 | 行の一覧 | 必須、1件以上 | 表 | キーは `id` |
| `steps[].id` | 手順ID | 文字列 | 必須 | 単記 |  |
| `steps[].actor` | 担当 | 文字列 | 必須 | 単記 |  |
| `steps[].action` | 操作 | 文字列 | 必須 | 単記 |  |
| `steps[].screen` | 画面 | 項目参照 | 任意 | 単記 | SCR |
| `steps[].spec` | 仕様 | 項目参照 | 任意 | 単記 | SPEC |
| `steps[].next` | 次手順 | 項目内参照 | 任意 | 単記 | `steps[].id` |
| `steps[].condition` | 条件 | 文字列 | 任意 | 単記 |  |
| `branches` | 分岐 | 行の一覧 | 任意 | 表 |  |
| `branches[].from` | 分岐元 | 項目内参照 | 必須 | 単記 | `steps[].id` |
| `branches[].condition` | 条件 | 文字列 | 必須 | 単記 |  |
| `branches[].to` | 分岐先 | 項目内参照 | 任意 | 単記 | `steps[].id` |

## 状態遷移（STATE）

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
| `upstream` | 上流 | 上流リンク | 必須、1件以上 | 表 | 対象エンティティ（entity → DATA）、根拠（based_on → DEC・SPEC）、`entity` が必須 |
| `states` | 状態 | 行の一覧 | 必須、1件以上 | 表 | キーは `name` |
| `states[].name` | 名前 | 文字列 | 必須 | 単記 |  |
| `states[].initial` | 初期状態 | 真偽値 | 必須 | 単記 |  |
| `states[].final` | 終了状態 | 真偽値 | 必須 | 単記 |  |
| `transitions` | 遷移 | 行の一覧 | 必須 | 表 |  |
| `transitions[].from` | 遷移元 | 項目内参照 | 必須 | 単記 | `states[].name` |
| `transitions[].to` | 遷移先 | 項目内参照 | 必須 | 単記 | `states[].name` |
| `transitions[].trigger` | 契機 | 文字列 | 必須 | 単記 |  |
| `transitions[].condition` | 条件 | 文字列 | 任意 | 単記 |  |
| `transitions[].action` | 動作 | 文字列 | 任意 | 単記 |  |

警告（judgment）

初期状態がありません。開始時の状態を確認してください。

## デザイン登録簿（design）

| 欄 | 表示名 | 型 | 必須条件 | 表示 | 選択肢・参照先 |
| --- | --- | --- | --- | --- | --- |
| `tokens` | デザイントークン | 行の一覧 | 必須 | 表 |  |
| `tokens[].name` | 名前 | 文字列 | 必須 | 単記 |  |
| `tokens[].category` | 分類 | 文字列 | 必須 | 単記 |  |
| `tokens[].value` | 値 | 任意の値 | 必須 | 単記 |  |
| `tokens[].usage` | 使い方 | 文字列 | 必須 | 本文 |  |

## 検証の区分

- エラー（構造破損、壊れた参照、未有効パックの項目・登録簿・参照、承認記録の不備）
- 警告（内容の妥当性に関する判断）

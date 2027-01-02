#!/usr/bin/env python3
"""TORAのワークフローCLI。"""

import argparse
from datetime import datetime
import json
from pathlib import Path
import sys

import yaml

from tora_lib.actions import action, intake_records, semantic_material
from tora_lib.approval import save_snapshot
from tora_lib.bindings import SPLIT_GUIDANCE
from tora_lib.build import build, check_build_record_path
from tora_lib.definitions import enabled_packs
from tora_lib.intake import pending_message
from tora_lib.project import CLI_VERSION, CONFIG, OVERVIEW_LABELS, Project
from tora_lib.revision import specification
from tora_lib.workflow import (MISSING_COMPLETION, POLICY_CHECK, WITHDRAWAL_GUIDANCE,
                               completion_problem, load_changes, make_completion, mechanical_check_failure,
                               pending_additions, workflow)
from tora_lib.records import COMPLETION_GUIDANCE, append_record, recorded_at, validate_record


RECORD_COMMANDS = ("import", "complete", "withdraw", "request", "approve", "check", "record-test", "semantic")
COMMANDS = {
    "init": "specs/tora.yaml に版と有効パックを記録し、プロジェクトの概要を設定できます。specs/yaml にスキーマ、雛形、空の登録簿を配置します。既定は核のみです。",
    "pack": "pack list は初期化前でも一覧を表示します。init 後に pack enable <名前> で依存先も含めて追加します。パックは追加のみで外せません。追加後は validate で再検証してください。",
    "import": "import <変更ID> で原典対応表とREQ候補を表示します。変更IDが必要です。\n"
              "取り込みはパックではなく常時有効です。kind: import の source_maps に specs/intake/*.source-map.yaml を指定します。\n"
              "import <変更ID> --present --actor <提示者> --evidence <根拠> で全対応表の候補提示を記録します。\n"
              "import <変更ID> --confirm --actor <確認者> --evidence <根拠> [--at <日時>] で粒度確認を記録します。\n"
              "確認日時はタイムゾーン付きで現在以前にします。最新の提示と現在の digest が一致する場合だけ確認できます。\n"
              "粒度確認は承認ではありません。判断事項の解決は、表示される判断事項digestを decision の judgment に記して記録します。\n"
              "対応付け先には項目のほか登録簿の行（glossary:用語 など）も指定でき、変更対象にも同じ形で指定します。\n"
              "原典ディレクトリの digest では、進行で変わるTORAの正本・生成物・管理ファイル（対応表、変更記録、設定、specs/yaml/ 以下、specs/spec.md・spec.html・specs/markdown/ 以下、specs/.tora/ 以下）と、add やコミットで変わるバージョン管理の管理領域（.git・.svn・.hg、入れ子リポジトリのものを含む）を除きます。\n"
              "原典の digest は独立した有効な束縛コメント行を除いて計算します。実装の版には含めます。\n"
              "specs 自体やプロジェクトルートも原典にできます。外部の原典は source.revision に版を記します。\n"
              "確認後に項目化し、通常の仕様レビュー、request での提示、approve での承認を受けてください。",
    "request": "仕様レビュー後に差分と詳細を生成し、依頼IDを発行して presentation を追記し、通常の生成物を更新します。",
    "approve": "AIが最新の提示記録から取得した依頼IDと現在の版、提示内容を照合し、approval を追記します。",
    "withdraw": "提示済みの変更を中止する人の判断を withdrawal に追記し、競合の待機を解除します。",
    "check": "編集前に項目と決定を表示し、編集後に束縛、アンカー、境界を検査します。",
    "record-test": "テストの対応付けを確認して test_plan を記録し、実行結果と受入判定を test に追記します。",
    "semantic": "受入条件と証拠を表示し、実装者と別の判定者の結果を semantic に追記します。",
    "status": "現在地として、変更単位ごとの工程、レビュー方針、受入条件、仕様リビジョン、実装の版など全体像を表示します。",
    "next": "次にやることとして、変更単位ごとの工程、停止理由、戻り先、次の行動、人の判断、参照文書を表示します。",
    "validate": "構造、参照、承認記録の合否を表示します。全体像は status、次の行動は next で確認します。判断事項は警告です。工程の停止理由は検証結果と別に表示します。",
    "complete": "正本、実装、記録を再検証し、完了条件がそろった変更にだけ完了記録を追記します。",
    "build": "検証に通った正本から生成目次 specs/spec.md、項目別Markdown specs/markdown/ 以下、閲覧HTML specs/spec.html を生成します。生成先の一覧は --json の files で確認できます。",
    "impact": "IDから上流と下流をたどります。直接は1辺、間接は2辺以上です。path は起点からの最短経路です。",
    "context": "IDと上下流の経路、関連する正本、関係、変更提案と判断記録を表示します。",
    "help": "全体の使い方を表示します。tora help <コマンド> と tora <コマンド> --help は同じ個別ヘルプを表示します。",
}
OUTPUT = """--json で output_version、command、ok を含むJSONを出力します。
終了コードは成功が0、検証エラー・工程の停止が1、引数・版・入出力のエラーが2です。"""
PACKS = """初期化後は core（核）が常に有効です。画面があれば screen、データベースや外部連携があれば data、設計の記録が要れば design、ジョブや運用があれば operations を提案し、合意してから有効化します。
どれもなければ核のみで足り、必要になった時点で後から追加できます。screen は data を、data は operations を追加します。
design と operations は単独で追加できます。任意の参照からの自動追加はありません。
packs は有効なパック名の一覧です。"""
VALIDATE_REASON_LIMIT = 3
VALIDATION = f"""errors は構造・参照・パック・承認記録のエラー、warnings は判断事項です。
人向け表示では停止理由の総数と先頭{VALIDATE_REASON_LIMIT}件までを示します。全件は next、status または validate --json で確認できます。
error_count はエラー件数、warning_count は警告件数です。
changes には変更単位ごとの id、phase（工程）、stop_reasons（停止理由）を示します。
specs/tora.yaml の forbidden_terms には項目種別ごとに語の一覧を指定します（例 forbidden_terms: {{REQ: [SQL]}}）。
用語集の deprecated_synonyms と specs/tora.yaml の forbidden_terms に該当する本文の表現は警告です。
参照先が無ければ reference、未有効の項目・登録簿の作成や参照は pack です。
検証エラーがある間は request と approve が停止します。
SCR の screen_image は原則必須です。省略する場合は理由を screen_image_reason に書きます。両方、またはどちらもない場合はエラーです。
SCR の screen_image は specs/yaml/assets/ からの相対パスです（例 screens/selection.svg、PNGも可）。
画像は8 MiB以下です。PNGは縦横各8192px以下、合計1600万画素以下、SVGはviewBoxかwidth・heightの縦横各8192以下です。欠落、不正なパス、シンボリックリンク、形式の不備はエラーです。
通常のSVG属性、xlink:href（#id 参照のみ）、xml:space（preserve または default）が使えます。他の名前空間付き属性は使えません。
SVGのルート要素には xmlns="http://www.w3.org/2000/svg" が必要です。SVGではscript、foreignObject、image、a、animate、イベント属性、外部参照、DOCTYPE、ENTITY、コメント、処理命令は使えません。参照は同一文書内の #id だけです。
PNGで使えるチャンクは IHDR、IDAT、IEND、PLTE、tRNS、gAMA、pHYs、sRGB です。
Exifやテキストなどの許可されていないチャンクを除去したPNGを再登録してください。
実装履歴の各記録で、削除対象以外の束縛の消失と moves を照合します。移動記録の欠落は検証エラーです。
旧形式の記録は現行形式で書き直してください。
{COMPLETION_GUIDANCE}。"""
IMAGE_IMPACT = "画面が下流の影響候補にある場合は、画像だけの差し替えでも現在の impact_basis で影響を判断し直します。"
PREDECESSOR_HELP = """未完了の引き継ぎ元がある変更単位には、作成時から predecessor_guidance を示します。
各要素は change（引き継ぎ元の変更ID）、phase（工程）、approval（valid は有効、expired は失効、none は未承認）、completion（missing は完了記録が未記録）、order（進める順序）、message（案内文）です。
明示的な引き継ぎが循環する場合は cycle（循環する変更ID）と cycle_handoffs（見直すべき引き継ぎ判断の change・target・successor）も示し、少なくとも1件の判断を見直して循環を解消するよう案内します。
案内文は next_actions にも含めます。
検証エラーがある場合は先に修正・再検証し、解消後の順序を確認します。
未決事項・確認待ちやレビュー継続の判断待ちが解消したら、引き継ぎ先の作成とレビューは先に進められます。"""

STATE = f"""status は現在地の全体像です。次の行動は next、検証の合否は validate で確認します。
changes の各要素に phase（工程）、return_to（戻り先）、next_actions（次の行動）、
stop_reasons（停止理由）、human_decisions（人の判断）、references（参照文書）を示します。
{PREDECESSOR_HELP}
review_policy は利用者範囲に応じたレビュー方針です。人向け表示では作成・実装の確認点と中止する場合の案内を次の行動と分けて示します。
JSON の next_actions には両方の案内を含めます。
人向け表示の影響候補は、完了した変更単位では件数に畳み、進行中の単位では根拠が一致する判断済み候補の根拠ハッシュを省きます。
候補・根拠・判断の詳細は --json の impact_candidates、impact_basis、impact_decisions で確認します。
完了・取り下げした変更単位の案内は、全体が完了・取り下げで閉じたときにだけ示します。他の単位が残る間は示しません。
references はスキルルート（SKILL.md のあるディレクトリ）からの相対パスです。
工程が止まっていても検証に通れば成功します。追記後の出力は追記後の工程と操作許可を示します。
聞き取りで対象IDが未定なら targets の add、update、delete をすべて [] にします。
revision は対象と上流の仕様リビジョンです。対象IDが未定の間は null です。
対象と上流の SCR の画面イメージは内容の SHA-256 を含めます。同じパスで差し替えても再レビュー、再提示、再承認が必要です。
{IMAGE_IMPACT}
対象と上流に SPEC がない場合は受入条件の proposal も revision に含めます。
提案を変更したら再レビュー、再提示、再承認、再判定が必要です。
変更単位の preserved_behaviors（変えない振る舞い）がある場合も revision に含め、変更したら再レビュー、再提示、再承認、再判定が必要です。
route は工程の重さの選択です。mode が standard（通常）か light（軽量）、actor は選んだ人、reason は理由です。route が無い変更単位は通常ルートとして扱い、route も revision に含めます。
implementation_version はコード、テスト、設定等の実装の版です。
test_targets はこの変更の検証対象です。tests は、テスト計画が有効な場合は回帰を含めて結果記録が必要な全件、計画が無効または未計画の間は再計画後に確定する暫定集合です。
test_inputs は個別の TEST の入力版、semantic_targets は意味的チェックの受入条件です。
人向け表示は受入条件の件数を示し、検証工程で対象IDを表示します。全工程の一覧は --json で確認できます。
intake は原典対応表ごとの配列です。取り込み以外では [] です。詳細は help import を参照してください。
検証工程の変更単位には収束チェック converge が出ます。ready は機械判定できるズレが残っていないこと、blockers は残ったズレの停止理由、exceptions は ready のときに完了記録へ固定される例外の topic です。
例外受け入れの候補がある検証工程の変更単位には exception_candidates が出ます。対象 target、結果 result、partial の理由の種類 partial_reason と表示名 label、未確認内容 evidence、影響 impact（要記入。機械は捏造しません）、期限の案 expires_proposal（対応する確認待ちの due があればその日、無ければ null）と期限の案内 expires_note を示します。確認待ちの対象でそのまま実機確認待ちとして引き継げない候補（条件を満たさないことが分かっている場合と、再判定可能な partial の場合）には、その旨を handover_note に示します。対象ID付き確認待ちに due がない候補には confirmation_due_missing が付き、expires_note で、決めた期限を確認待ちの due にも記入して例外の expires と同日にする旨を示します（expires にだけ記録すると完了判定で止まります）。各候補を受け入れるか、受け入れを見送って修正・追加確認に戻すかを依頼者または承認者に確認し、判断がない間は exception 記録を作りません。
意味的チェックの partial がある検証工程の変更単位には partial_summary が出ます。理由の種類 reason（evidence_gap は証拠不足、implementation_gap は実装未達、rejudgeable は再判定可能、種類が無い既存記録は null で種類未記録）ごとに、件数 count、対象 targets、例外で受け入れ済みの accepted_targets、まだ残っている pending_targets、次の一手 next_action を示します。
検証がそろうと completion_template に完了記録の雛形が出ます。完了には converge の ready を確認して complete を使います。
提示済みで未完了の変更は can_withdraw が true なら withdraw で取り下げられます。
取り下げた変更は工程が「取り下げ」になり、withdrawal に判断者、理由、日時と依頼IDを示します。
重なる変更の先行順位は最初の承認日時で決まり、再承認後も維持されます。
確認待ちの blocks は聞き取り、作成、レビュー、承認、実装、検証、完了のいずれかです。
review_prep はレビュー依頼の下ごしらえです。mechanical_check は構造と必須欄、参照とリンク、未決事項と確認待ち、記録の形式、受入条件の有無を機械で確認した結果で、passed が真のときだけレビューを依頼します。
mode は full（全体）、diff（前回レビューからの差分と影響項目だけ）、current（現在の版はレビュー済み）のいずれかです。
scope_items は全体レビューの対象範囲、context_items は上流・兄弟経路の文脈項目です。
diff では changed_items（追加・変更・関係・削除・範囲の出入り・追加対象を合わせた起点）、modified_items（内容変更だけ）、affected_items（影響を受ける項目）、deleted_items（削除項目）、scope_exit_items（項目は残るが対象範囲から外れた項目）、previous_findings（前回指摘）を示します。
added_items は追加された項目、relation_only_items は関係だけが変わった項目、targets_added は追加された変更対象です。
relation_changes は関係の追加・削除で、両端を影響を受ける項目へ入れます。item_changes と reasons は項目ごとの差分と理由です。
対象の追加だけでは全体レビューに戻さず、追加分と影響先の差分レビューにします。
承認後に版が変わった変更単位には approval_expiry を示します。scope が limited の場合は再確認を recheck_items（追加・変更・関係だけの変更・削除と影響先）に限ります。
unchanged_items は内容が変わっていない項目で、再確認の対象にしません。
scope が full の場合は、設定や提案など判断の前提が変わったか、承認時の保存済み正本を読めないため、全体を再確認します。
個人情報・認証情報・金銭・法規制に触れる項目は、範囲を狭めず確認します。
変更・影響・文脈の順に各項目を一度だけ数えます。削除項目は変更項目の内訳です。
previous_findings は必須指摘だけです。削除項目の削除前の内容は deleted_evidence が示す保存済み正本 specs/.tora/revisions/<版>.json の content で確認します。
前回の比較範囲外から追加した削除対象を基準版で補った場合は evidence_sources に補完元を示します。補完できない項目は unknown_items に示し、全体レビューに戻します。
履歴の証拠は一致、変更を確認、比較不能に分けます。古い保存済み正本がなくても後続承認が現在の内容と一致すれば承認後に変わった扱いにしませんが、比較不能の警告は残します。
前回レビューした版の保存済み正本がない場合や、設定・提案が変わった場合は full に戻し、reason に理由を示します。
対象範囲が大きく変わったかどうかは機械では判定しません。大きく変わったと判断したら全体レビューに戻します。
警告（judgment）は mechanical_check の合否に入れず、warning_count に件数を示します。
変更がない場合や全件が完了・取り下げ済みの場合も、全体の generated_state に生成物の状態、generated_outputs に案内を示します。
review_prep にも同じ情報を示します。current（一致）、stale（要再生成）、missing（要再生成、照合記録なし）のうち、一致以外ならレビュー依頼前に build します。
viewpoints はレビュアーに渡す判断観点です。観点ごとに担当を分けません。"""
NEXT_STATE = f"""next は次にやること専用です。全体像は status、検証の合否は validate で確認します。
phase（工程）、return_to（戻り先）、next_actions（次の行動）、
stop_reasons（停止理由）、human_decisions（人の判断）、references（参照文書）と、
操作できる場合の can_request、can_approve、can_implement、can_withdraw と、確認待ちで止まっている場合の confirmation_block を示します。
検証工程の変更単位には収束チェック converge（ready、blockers、exceptions）も示します。complete の前に ready を確認してください。
意味的チェックの partial がある場合は partial_summary に理由の種類ごとの件数、対象、受け入れ済みと残っている対象、次の一手を示します。種類が無い既存記録は種類未記録として数えます。
例外受け入れの候補がある場合は exception_candidates に対象、結果、未確認内容、影響（要記入）、期限の案を示します。確認待ちの対象でそのまま実機確認待ちとして引き継げない候補（条件を満たさないことが分かっている場合と、再判定可能な partial の場合）には、その旨を handover_note に示します。対象ID付き確認待ちに due がない候補には confirmation_due_missing が付き、決めた期限を確認待ちの due にも記入して例外の expires と同日にする旨を示します（expires にだけ記録すると完了判定で止まります）。各候補を受け入れる（まとめて／個別に）か、受け入れを見送って修正・追加確認に戻すかを依頼者または承認者に確認し、判断がない間は exception 記録を作りません。
{PREDECESSOR_HELP}
route は工程の重さの選択（mode、選んだ人 actor、理由 reason）です。route が無い変更単位は mode が standard の通常ルートです。
changes の各要素も同じ項目だけです。仕様リビジョン、実装の版、レビュー方針、受入条件、
影響候補、完了記録の雛形などの全体像は status で確認します。
review_policy の確認点と中止する場合の案内は、人向け表示では次の行動と分けて示します。
JSON の next_actions には両方の案内を含めます。
references はスキルルート（SKILL.md のあるディレクトリ）からの相対パスです。
targets.add の項目が未作成なら正本の作成とIDの確認を案内します。個別の検証エラーは --json の errors で確認できます。
レビュー工程や作成工程での再レビュー待ちには next_actions に review_prep の下ごしらえ案内（機械チェックの合否、全体／差分レビューの別、読む項目の件数と status 参照、判断観点）を含めます。項目の一覧は status の review_prep で確認します。
変更がない場合や全件が完了・取り下げ済みの場合も、全体の generated_state に生成物の状態、generated_outputs に案内を示します。
完了・取り下げした変更単位の案内は、全体が完了・取り下げで閉じたときにだけ示します。他の単位が残る間、完了・取り下げ単位の next_actions と references は空です。
承認後に版が変わった変更単位には approval_expiry を示し、scope が limited の場合は再確認の範囲を recheck_items に限る旨を next_actions に示します。
review_prep がある変更単位にも generated_state を示します。current（一致）なら生成済み、stale（要再生成）や missing（要再生成、照合記録なし）なら再レビューの前にも build が必要です。
工程が止まっていても検証に通れば成功します。
{IMAGE_IMPACT}
確認待ちの blocks は聞き取り、作成、レビュー、承認、実装、検証、完了のいずれかです。"""
REVIEW_LIMIT = """specs/tora.yaml の review_limit は人の確認なしで続けられる回数です（0 以上の整数、既定 2）。
変更単位ごとに仕様と実装のレビューで必須指摘が残った連続回数を別々に数えます。
上限を超えたら人の判断を待ちます。継続を決めたら records に次の記録を追記します。
- {type: review_continue, review: review, actor: 依頼者, reason: 修正方針を確認した}
実装レビューでは review に implementation_review を指定します。
対象の回数をリセットし、必須指摘を解消して再レビューします。"""
INTAKE_EXCLUDE = """specs/tora.yaml の intake_exclude は原典から除くプロジェクト相対パスの一覧です（既定 []）。
例では生成物のディレクトリとキャッシュファイルを除きます。
intake_exclude: [dist, cache/index.json]
除外後の原典の digest が変わったら対応表を更新し、候補の提示と粒度確認をやり直します。"""
REVIEW = """仕様レビュー review には impact_candidates と impact_basis をそのまま記録します。
候補がない場合は [] と {} を記録します。レビュー時点の候補には一致する判断が必要です。
impact 記録には revision と候補の basis を転記します。後から追加した子の判断は完了までに記録します。
候補を後続の変更単位へ回す場合は提示の前後どちらでも action を include にし、successor に引き継ぎ先の変更IDを記録します。
親のレビュー後に追加した子の影響が未判断なら、親の提示を優先します。
仕様・実装レビューには author、reviewer、evidence、必須の findings と assessment を記録します。
author は仕様の作成者または boundary.author と同じ実装者、reviewer は別のレビュー担当者です。
findings は必須指摘の文字列の一覧です。記録例は references/review.md と references/verification.md にあります。
assessment は category、finding、reason を持つ指摘の一覧です。指摘がなければ両方 [] です。
normal（通常利用）、privacy（個人情報）、credentials（認証情報）、money（金銭）、legal（法規制）
は常に必須、access（権限・データの取り違え）は限定以上、abuse（悪用）は公開で必須です。"""
IMAGE_REAPPROVAL = "同じパスで差し替えても再レビュー、再提示、再承認が必要です。"
PRESENTATION = f"""request は差分と詳細を specs/.tora/requests/ に保存します。
presentation と approval に request_id、revision、digest、detail（パスとハッシュ）を残します。
提案が受入条件の場合は digest.json の proposal と Markdown・HTML に本文を表示します。
詳細の確認ダイジェストには承認対象と影響範囲、差分（変更した欄は日本語ラベル）、未決事項、
承認するとどうなるかを示し、対象と上流の項目別ページを単一ファイルにまとめます。
対象と上流に限った概要図と画面イメージを Markdown と HTML に埋め込みます。
対象と上流の画面イメージの内容が変わると提示と承認は失効します。差分の changes[].image_change に変更前後の SHA-256 を示します。
過去の承認がある場合は、digest.json の since_approval に最新の承認後に変わった差分と再確認の範囲を示します。
{IMAGE_REAPPROVAL}"""
RESULT = """記録には --target、--actor、--result、--evidence、--revision、--implementation が必要です。
仕様リビジョンと実装の版は status --json の revision と implementation_version で確認します。"""
HELP = {
    "init": """核のみで始められます。必要なパックは合意後に追加します（詳細は help pack）。
概要は省略時に維持し、空文字で解除します。背景と未設定の項目は仕様リビジョンに含めません。
目的・対象利用者・ゴール・やらないこと・題名・ドメイン名が提示・承認時と異なる間は提示と承認が失効します。元の値に戻すと同じ版です。
3.1.0 の旧定義は init で更新し、validate で確認します。用語集を含む進行中の変更は再レビュー、再提示、再承認が必要です。
運用設定の詳細は、review_limit は help status または help next、intake_exclude は help import、forbidden_terms は help validate で確認できます。""",
    "pack": PACKS + "\npack list の initialized は初期化済みなら true です。未初期化なら packs は空です。\navailable は各パックの説明、構成（項目・登録簿の日本語名を含む）と依存先を示します。",
    "validate": VALIDATION,
    "status": STATE + "\n" + REVIEW + "\n" + REVIEW_LIMIT,
    "next": NEXT_STATE + "\n" + REVIEW_LIMIT,
    "import": """intake の各要素に path、原典 source と現在の source_digest、候補の版 digest、
提示 presented、粒度確認 confirmed、候補 candidates、節 entries、状態別件数 counts、
判断事項 judgments（各 digest と解決 resolved）、停止理由 stop_reasons と警告 warnings を示します。
粒度確認前の通常表示では未対応行を件数にまとめ、判断待ちの論点と区別します。行ごとの詳細は --json で確認できます。"""
              + "\n" + INTAKE_EXCLUDE,
    "build": """project_revision は正本全体の版です。全体と各変更の revision の正本を保存します。
人向け表示は生成結果と工程・停止理由の要約です。全体像は status、次の行動は next、保存した版と生成先の一覧は build --json の project_revision と files で確認します。
生成物の照合に使う版とファイルごとの SHA-256 を specs/.tora/build.json に保存します。
base_revision は保存した版、新規は empty です。完了後も承認時の受入条件の proposal を表示します。
取り下げた変更の受入条件は、最新の提示の digest.json に保存した proposal を表示します。
生成目次は specs/spec.md、項目は specs/markdown/items/、プロジェクト共通（概要、確認ダイジェスト、
変更提案、トレーサビリティ対応表、繋がり図、全体図、登録簿、未決事項）は specs/markdown/_project/、
変更提案ごとのページは specs/markdown/changes/ に出します。生成物は手で編集しません。
目次とプロジェクト概要、HTML のトップとプロジェクト概要に正本から生成した概要図を表示します。
SCR の screen_image は画面ページに表示します。Markdown 用の概要図と画面イメージは specs/markdown/_project/assets/ に出します。
閲覧HTML specs/spec.html は単一ファイルで、カード／リスト切替、検索（節名と抜粋の強調）、
状態での絞り込み、図の拡大を持ちます。項目ページには前後の仕様書へのリンク、ページ内目次、
登録簿参照の内容展開、図と読み方を持ち、スマホ幅では説明中心の表を縦並びにします。
テスト到達は承認済みあり、接続あり・承認未確認、未承認のみ、削除済みのみ、TEST未接続の5区分です。
変更対象外の既存TESTへの接続は「接続あり・承認未確認」に数えます。""",
    "impact": IMAGE_IMPACT + """\n候補を今回に含める場合は、承認前に対象（targets）へ候補IDを加えます。提示後の追加は、追加分と影響先の再レビューと再提示が必要です。
候補を後続の変更単位へ回す場合は、提示の前後どちらでも impact の action を include にし、
successor に引き継ぎ先の変更IDを記録します。引き継ぎ先の変更単位を先に作り、その targets に候補IDが必要です。
後続へ回す意図は successor と reason に残し、見送りの defer には successor を付けません。
根拠の再確認中も最新の include にある引き継ぎ先は元の変更の完了または取り下げを待ちます。
見送りや引き継ぎ先の変更を記録すると待機先が更新されます。""",
    "request": PRESENTATION + """
提示記録の追記後に通常の Markdown と HTML を更新し、確認ダイジェストに承認待ちを反映します。
人向け表示は依頼ID、仕様リビジョン、差分件数、差分と詳細の保存先を示し、--json には差分の全文を含めます。
--reuse は追記前の生成物を画像も含めて照合します。
承認記録が無い間は targets へ対象の追加だけができ、追加後は追加分と影響先の再レビューと再提示が必要です。提示した対象を外す、区分を変える、差し替える場合と、承認後の追加は新しい変更単位で扱います。
仕様レビューと影響判断の記録は help status を参照してください。""",
    "approve": f"""人が正式に承認した後、最新の提示と現在の仕様リビジョンを照合して承認を記録します。
対象と上流の画面イメージの内容が変わると提示と承認は失効します。{IMAGE_REAPPROVAL}
最新の提示の request_id を --request-id に、承認者を --actor に指定します。
承認日時は現在以前にします。人向け表示は承認の要約を示し、--json には差分の全文を含めます。""",
    "withdraw": """withdraw <変更ID> --request-id <最新の依頼ID> --actor <判断者> --reason <理由> [--at <日時>]
提示済みで未完了の変更を、承認前でも承認後でも取り下げられます。日時は承認以降、現在以前にします。
withdrawal は最新の提示の版と依頼ID、判断者、理由、日時、取り下げ時点の対象 targets、履歴の照合値 withdrawal_digest を保存します。
取り下げ後に現在の対象が記録した targets と異なると検証エラーになるため、未提示の追加分も含めて取り下げ時点の対象を変えないでください。
対象と依存先の競合予約と引き継ぎ待ちを解除します。対象、提示・承認の履歴、正本、実装はそのまま残ります。
正本から消えたIDの削除履歴は維持します。そのIDを更新する変更は対象の復旧まで作成工程で待ちます。
追記後の再判定で検証エラーが出た場合は終了コード1です。記録は追記済みです。修正後に validate を実行してください。
取り下げた変更は閉じ、続きは新しい変更単位で扱います。生成物の更新には build を使います。""",
    "check": f"""check --before --file <パス> は項目と決定を表示します。--author を付けると boundary を記録します。
check --after は境界内のファイル、Implements: SPEC-ID、Verifies: TEST-ID と任意の @定義名を検査し、
implementation の files、bindings、tests、semantic_targets を記録します。--file と --test は繰り返せます。
同じ承認後に各パスを初めて記録した境界の束縛と、現在の仕様の版で成立した最新の実装記録の束縛を保護します。
境界を再記録しても、編集途中で誤って追加した束縛は実装記録が成立する前に取り消せます。
初回の境界から同じパス、種類、ID、アンカーの対象外の束縛は維持できます。
追加する Implements は対象と上流、Verifies は検証対象の TEST に限ります。
check --after には対象と上流のすべてのSPECに Implements: の束縛が必要です。部分実装では先に進めません。{SPLIT_GUIDANCE}
有効な test_plan の回帰 TEST も含めます。--test での再指定は不要です。
計画が無効になる場合は、編集後に追加した Verifies を維持する回帰 TEST を --test で再指定してください。
再指定した TEST は実装上の必須 TEST になります。
承認済みの targets.delete の束縛は取り除き、他の束縛は維持してください。
関数名やファイルを変える場合は、編集前に両方のパスを境界に含めます。編集後に次の形で移動を記録します。
check <変更ID> --after --move Implements SPEC-COUNT-001 code.py count util.py count_text --actor <判断者> --reason <理由>
--move は種類、ID、旧パス、旧アンカー、新パス、新アンカーの順です。アンカー名の @ は省きます。
旧アンカーが無い場合は - を指定します。新アンカーの定義が移動先に必要です。
追記時と進行中の検証で、文字列やコメントを除いたコードの定義を照合します。
同じ種類とIDの消失した束縛と新しい束縛を一対一で対応させます。--move は繰り返せます。
判断者と理由は各対応とともに implementation の moves に残します。
検証では現物と最新の実装記録の束縛を集合として照合します。束縛を追加したら再記録してください。""",
    "record-test": """--plan --actor <確認者> --evidence <根拠> に回帰 --regression <TEST-ID> と
除外 --exclude <TEST-ID=理由> を必要な数だけ追加し、全候補の対応付けを確認します。
自動テストを追加する場合は、その code_ref を編集境界に含め、code_ref のファイルに
Verifies: <TEST-ID> が必要です。code_ref が編集境界の外にある場合は、先に
check <変更ID> --before --author <実装者> --file <既存の全ファイル> --file <code_ref> で
境界を再記録してください。
候補外の回帰 TEST は check <変更ID> --after --test <TEST-ID> で検証対象に追加してから
record-test <変更ID> --plan を再実行します。実装で追加済みの TEST も --test で再指定してください。
候補の追加で旧計画が無効になるため、追加した Verifies を維持する回帰 TEST も --test で再指定します。
再指定した TEST は実装上の必須 TEST になります。
計画後は status --json の tests の全件について、実行結果と受入判定を1件ずつ記録します。
--plan では --revision と --implementation を外し、実行結果の記録時に指定してください。
test_plan の version は完了記録の test_plan_version と照合します。
""" + RESULT + """
test は --acceptance と --input も必要です。実行時に確認した対象TESTの test_inputs の値を指定します。
仕様と実装の版、TEST ID、個別の入力版がすべて一致する最新の結果を使います。
入力を元に戻した場合も一致する結果を再利用できます。該当する結果がなければ再実行してください。""",
    "semantic": RESULT + """
対象と上流の各 SPEC-ID/規則ID を --target に1件ずつ指定します。SPEC がない場合は変更IDで proposal を判定します。
preserved_behaviors がある場合は変更ID/preserved-番号 も1件ずつ判定します。
判定者は実装レビューの author と別の担当者にします。pass は充足、partial は部分的、fail は未充足、unknown は不明です。
partial のときは理由の種類を --partial-reason で指定します。evidence_gap（証拠不足）、implementation_gap（実装未達）、rejudgeable（再判定可能）のいずれかで、partial 以外では指定しません。記録の partial_reason に残ります。
例外の topic に受入条件、reason に未達内容、impact に影響、actor に受入者を記録してください。
exception には revision、implementation、expires（YYYY-MM-DD）も必要です。""",
    "complete": f"""status の completion_template は確認用です。収束チェック converge の ready を確認し、例外がある場合は exceptions を確認してから実行します。--actor と --evidence が必要です。
仕様レビュー、提示、承認、境界、実装の順に記録し、完了日時は承認日時以降にします。
revision と implementation は完了時の仕様と実装の版です。
implementation_files は実装ファイルの path と内容の SHA-256 hash の一覧です。
implementation_bindings は完了時の束縛の一覧です。最新の実装記録の bindings と照合します。
実装履歴の各記録で、削除対象以外の束縛の消失と moves を照合します。移動記録が欠けていると完了できません。
tests は必須テスト、semantic_targets は意味的チェック対象、unresolved は未決事項（空）です。
review_policy と test_plan_version は完了時のレビュー方針とテストの対応付けの版です。
exceptions は使用した例外、pending_confirmations は確認待ちです。
impact_candidates、impact_basis、impact_decisions は影響候補、判断根拠、判断記録です。
{IMAGE_IMPACT}
impact_decisions の各判断にも revision と basis が必要です。引き継ぐ場合は successor も記録します。
履歴と完了記録の照合値 completion_digest を付けます。例外の期限は --at の現地日付で判定します。
完了後の変更は新しい変更単位で扱います。{COMPLETION_GUIDANCE}。""",
}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(f"引数を確認してください。{message}")


def parsers():
    common = {"add_help": False, "formatter_class": argparse.RawDescriptionHelpFormatter}
    root = Parser(prog="tora", description=f"TORA {CLI_VERSION}　プロジェクトのルートで実行します。\n"
                  "Python 3.10 以降と PyYAML、jsonschema が必要です。\n"
                  "項目は specs/yaml/items/ に、登録簿は specs/yaml/ に、変更提案と記録は specs/changes/ に置きます。", epilog=OUTPUT, **common)
    sub = root.add_subparsers(dest="command", metavar="コマンド")
    choices = {"": root}
    for name, description in COMMANDS.items():
        epilog = "\n\n".join(filter(None, (HELP.get(name), OUTPUT)))
        parser = sub.add_parser(name, description=description, help=description.splitlines()[0],
                                epilog=epilog, **common)
        choices[name] = parser
        if name in ("impact", "context"):
            parser.add_argument("id", nargs="?", metavar="ID", help="項目IDまたは登録簿名:キー")
        if name == "pack":
            parser.add_argument("operation", nargs="?", choices=["list", "enable", "disable"], help="一覧、追加、無効化の拒否")
            parser.add_argument("name", nargs="?", metavar="名前", help="追加するパック名")
        if name == "init":
            parser.usage = "%(prog)s [オプション]"
            parser.add_argument("--packs", metavar="名前,名前", help="追加するパックをカンマ区切りで指定（例 --packs screen,design）")
            parser.add_argument("--review-policy", choices=["personal", "limited", "public"],
                                help="利用者範囲（review_policy）を設定。既定は公開")
            for key, label in OVERVIEW_LABELS.items():
                parser.add_argument("--" + key.replace("_", "-"), metavar=label,
                                    help=f"プロジェクトの{label}を設定（空文字で解除）")
            parser.add_argument("--title", metavar="題名", help="プロジェクト題名を設定（空文字で解除）")
            parser.add_argument("--domain", action="append", metavar="コード=題名", help="ドメイン名を設定（複数指定可）")
        if name in RECORD_COMMANDS:
            parser.add_argument("id", nargs="?", metavar="変更ID")
        if name == "import":
            mode = parser.add_mutually_exclusive_group()
            mode.add_argument("--present", action="store_true", help="候補一覧を提示した記録を追記")
            mode.add_argument("--confirm", action="store_true", help="人による粒度確認を追記")
            parser.add_argument("--actor", help="--present は候補の提示者、--confirm は粒度を確認した人")
            parser.add_argument("--evidence", help="提示または確認の根拠")
            parser.add_argument("--at", help="タイムゾーン付き確認日時。省略時は実行日時")
        if name == "request":
            parser.add_argument("--reuse", action="store_true", help="既存の build 生成物が現行版と一致することを確認")
        if name in ("approve", "withdraw"):
            parser.add_argument("--request-id", help="AIが最新の提示記録から取得した依頼ID")
        if name == "withdraw":
            parser.add_argument("--actor", help="取り下げを決めた依頼者または承認者")
            parser.add_argument("--reason", help="取り下げの理由")
            parser.add_argument("--at", help="タイムゾーン付き取り下げ日時。省略時は実行日時")
        if name == "check":
            mode = parser.add_mutually_exclusive_group()
            mode.add_argument("--before", action="store_true", help="編集前の項目と決定を確認")
            mode.add_argument("--after", action="store_true", help="編集後の検査と実装記録（既定）")
            parser.add_argument("--file", action="append", help="実装ファイルの相対パス。複数指定可")
            parser.add_argument("--author", help="編集前に実装者と境界を記録")
            parser.add_argument("--test", action="append", help="検証対象の追加 TEST ID")
            parser.add_argument("--move", nargs=6, action="append",
                                metavar=("種類", "ID", "旧パス", "旧アンカー", "新パス", "新アンカー"),
                                help="編集後に記録する束縛の移動。複数指定可")
            parser.add_argument("--actor", help="--move で指定した束縛の移動を認めた人")
            parser.add_argument("--reason", help="束縛の移動を認めた理由")
        if name in ("record-test", "semantic"):
            parser.add_argument("--target", help="TEST ID または受入条件")
            parser.add_argument("--revision", help="確認した仕様リビジョン")
            parser.add_argument("--implementation", help="確認した実装の版")
            results = ["pass", "fail", "unknown", "partial"] if name == "semantic" else ["pass", "fail", "error"]
            parser.add_argument("--result", choices=results, help="実行結果または充足判定")
        if name == "record-test":
            parser.add_argument("--plan", action="store_true", help="対応付けの網羅性と除外理由を確認して記録")
            parser.add_argument("--regression", action="append", help="回帰 TEST ID")
            parser.add_argument("--exclude", action="append", help="TEST-ID=除外理由")
            parser.add_argument("--input", help="実行時に確認した対象TESTの入力版")
            parser.add_argument("--acceptance", choices=["pass", "fail", "unknown"], help="受入判定")
            parser.add_argument("--actor", help="--plan は網羅性と除外理由の確認者、結果記録はテストの実行者")
        if name == "semantic":
            parser.add_argument("--actor", help="実装者と別に意味的チェックを行った判定者")
            parser.add_argument("--partial-reason",
                                choices=["evidence_gap", "implementation_gap", "rejudgeable"],
                                help="partial の理由の種類（証拠不足、実装未達、再判定可能）。partial のとき必須")
        if name in ("record-test", "semantic"):
            parser.add_argument("--evidence", help="確認の根拠")
        if name == "approve":
            parser.add_argument("--actor", help="差分と詳細を確認して正式承認した人（承認者）")
            parser.add_argument("--at", help="タイムゾーン付き承認日時。省略時は実行日時")
        if name == "complete":
            parser.add_argument("--actor", metavar="完了者", help="検証の証拠を確認して完了記録を残す担当者")
            parser.add_argument("--evidence", metavar="証拠", help="完了確認の証拠")
            parser.add_argument("--at", metavar="日時", help="タイムゾーン付きISO 8601日時。省略時は実行日時")
        if name == "help":
            parser.add_argument("topic", nargs="?", choices=list(COMMANDS), metavar="コマンド", help="個別のヘルプを読むコマンド名")
    for parser in choices.values():
        parser.add_argument("-h", "--help", action="store_true", help="使い方と出力の読み方を表示")
        parser.add_argument("--json", action="store_true", help="機械可読なJSONで表示")
    return choices


def related(project, ident, context):
    if ident not in project.nodes:
        raise ValueError(f"ID {ident} が見つかりません。")
    result = {"id": ident, "upstream": project.paths(ident, "upstream"),
              "downstream": project.paths(ident, "downstream")}
    if context:
        ids = {ident} | {row["id"] for direction in ("upstream", "downstream") for row in result[direction]}
        result["items"] = {key: project.nodes[key] for key in sorted(ids)}
        result["relations"] = [e for e in project.edges if e["source"] in ids and e["target"] in ids]
        result["proposals"] = [c for c in project.changes.values() if ident in project.scope(c)
                               or ident in project.candidates(c)]
    return result


def completion_record(args, change, unit, result):
    if not args.actor or not args.evidence:
        raise ValueError("変更ID、--actor、--evidence を指定してください。")
    if "completion_template" not in unit:
        reasons = unit["stop_reasons"] or ["この変更は完了しています。"]
        result.update(stop_reasons=reasons, message=" ".join(reasons))
        return
    record = make_completion(change, unit["completion_template"], args.actor, args.at, args.evidence)
    if problem := completion_problem(change["records"], record, change):
        result.update(stop_reasons=[problem], message=problem)
        return
    return record


def build_outputs(project, result, source_warnings):
    try:
        if result["command"] == "build":
            save_snapshot(project)
            for unit in result["changes"]:
                if unit["revision"] and unit["phase"] not in ("完了", "取り下げ"):
                    save_snapshot(project, project.changes[unit["id"]])
        result["files"] = build(project, result["project_revision"], result["changes"])
    except (OSError, ValueError, TypeError, yaml.YAMLError):
        # 描画用の生成後の状態を、実際の生成物に基づく工程・案内に戻す。
        project.warnings[:] = source_warnings
        result.update(workflow(project))
        raise


def write_records(project, args, result, base, source_warnings):
    if args.id not in project.changes:
        raise ValueError(f"変更ID {args.id} が見つかりません。")
    change = project.changes[args.id]
    unit = next(row for row in result["changes"] if row["id"] == args.id)
    if unit["phase"] == "取り下げ" or (unit["phase"] == "完了" and args.command == "withdraw"):
        message = f"{args.id} は{unit['phase']}済みです。続きは新しい変更単位で扱ってください。"
        result.update(stop_reasons=[message], message=message)
        return 1
    details = {}
    if args.command == "semantic" and unit["phase"] == "検証" and unit.get("can_implement"):
        # 判定の検査や追記に失敗しても、検証時点の材料を出力に残す。
        result["material"] = semantic_material(project, change, unit)
    if args.command == "import":
        result.update(unit, changes=[unit])
        records = intake_records(args, unit, result)
        if not records:
            return 1 if result.get("action_failed") else 0
        details["records"] = records
    elif args.command == "complete":
        record = completion_record(args, change, unit, result)
        if not record:
            return 1
        records = [record]
        details["completion"] = record
    else:
        record = action(project, args, unit, result["changes"], details)
        if not record:
            result.update(details)
            return 0 if result.get("message") and not result.get("action_failed") else 1
        presentations = {r["request_id"]: r for r in change["records"] if r["type"] == "presentation"}
        validate_record(record, presentations)
        records = [record]
        details["record"] = record

    append_record(project.change_paths[args.id], change, *records)
    change["records"].extend(records)
    # 追記後に消えた操作許可や証拠を残さないよう、出力を新しい工程判定から組み直す。
    project.warnings[:] = source_warnings
    state = workflow(project, building=args.command == "request")
    if args.command in ("import", "semantic"):
        unit = next(row for row in state["changes"] if row["id"] == args.id)
        if args.command == "import":
            state = {**unit, "changes": [unit]}
        else:
            details["material"] = semantic_material(project, change, unit)
    label = {"complete": "完了記録", "withdraw": "取り下げ記録"}.get(args.command, records[0]["type"])
    result.clear()
    result.update(base, errors=project.errors, warnings=project.warnings,
                  message=f"{args.id} の {label} を追記しました。")
    result.update(state)
    result.update(details)
    if args.command == "withdraw" and project.errors:
        result["message"] = (f"{args.id} の取り下げ記録は追記済みです。"
                             "検証エラーを修正し、validate で再検証してください。")
        return 1
    if args.command == "request":
        # 提示時のファイルは保存済み。通常の生成物には追記後の工程を反映する。
        try:
            build_outputs(project, result, source_warnings)
        except (OSError, ValueError, TypeError, yaml.YAMLError) as error:
            raise ValueError(f"依頼ID {record['request_id']} の提示記録は追記済みです。"
                             f"生成物の更新に失敗しました。{error} 原因を解消して build を実行してください。") from error
    return 0


def pack_command(project, args, result):
    if args.operation == "disable":
        raise ValueError("パックは追加のみで外せません。")
    if args.operation == "list" and not args.name:
        result["initialized"] = (project.root / CONFIG).exists()
        if result["initialized"]:
            project.configure()
        else:
            project.enabled = []
            result["message"] = "未初期化です。プロジェクトのルートで init を実行した後に pack enable <名前> で有効化できます。"
    elif args.operation == "enable" and args.name:
        project.configure(enable=[args.name])
        result["message"] = "パックを有効化しました。validate で再検証してください。"
    else:
        raise ValueError("pack list または pack enable <名前> を指定してください。")
    available = {}
    for name, pack in project.packs.items():
        available[name] = {**pack,
                           "item_labels": {kind: project.definitions["items"][kind]["label"]
                                           for kind in pack["items"]},
                           "registry_labels": {kind: project.definitions["registries"][kind]["label"]
                                               for kind in pack["registries"]}}
    result.update(packs=project.enabled, available=available)
    return 0


def execute(args, result, *, human_output=False):
    project = Project(Path.cwd())
    result["versions"] = project.versions
    if args.command == "pack":
        return pack_command(project, args, result)
    if args.command in ("build", "request"):
        check_build_record_path(project.root)
    packs = getattr(args, "packs", None)
    project.configure(init=args.command == "init", review_policy=getattr(args, "review_policy", None),
                      **{key: getattr(args, key, None) for key in OVERVIEW_LABELS},
                      title=getattr(args, "title", None),
                      domains=getattr(args, "domain", None),
                      enable=[name.strip() for name in packs.split(",")] if packs is not None else [])
    result["packs"] = project.enabled
    project.load()
    load_changes(project)
    source_warnings = project.warnings.copy()
    if args.command == "complete":
        if args.at is None:
            args.at = datetime.now().astimezone().isoformat()
        completed_at = recorded_at({"type": "completion", "at": args.at})
        state = workflow(project, completion_id=args.id, completed_at=completed_at)
    else:
        state = workflow(project, building=args.command == "build")
    base = result.copy()
    result.update(errors=project.errors, warnings=project.warnings, **state)
    if project.errors:
        if args.command == "next" and human_output:
            # まとめて案内した追加対象の欠落だけを省き、他の参照エラーは個別に示す。
            grouped = pending_additions(project)
            result["errors"] = [error for error in project.errors
                                if len(grouped[error["target"]]) <= 1 or error not in grouped[error["target"]]]
        if args.command == "approve" and not any(error["category"] == "pack" for error in project.errors):
            result["message"] = "提示内容と検証エラーを確認し、進行条件を満たした後に request で新しい差分を提示してください。"
        return 1
    result["project_revision"] = specification(project)
    if args.command in RECORD_COMMANDS:
        base["project_revision"] = result["project_revision"]
        return write_records(project, args, result, base, source_warnings)
    if args.command == "build":
        build_outputs(project, result, source_warnings)
    elif args.command in ("impact", "context"):
        result.update(related(project, args.id, args.command == "context"))
    elif args.command == "init":
        result["message"] = "有効パックを配置しました。版と設定は specs/tora.yaml にあります。"
    return 0


def show_intake(summary):
    print("原典対応表", summary["path"], "候補の digest", summary["digest"] or "確認できません")
    source = summary.get("source")
    if source:
        version = source.get("path") or source.get("revision") or "版の記載なし"
        print("原典", source["locator"], "版", version,
              "現在の digest", summary.get("source_digest") or source.get("digest") or "なし")
    if summary.get("target"):
        print("対象範囲", summary["target"])
    print("候補提示", "提示済み" if summary["presented"] else "未提示",
          "粒度確認", "確認済み" if summary["confirmed"] else "未確認")
    labels = {"pending": "未対応", "mapped": "対応済み", "out_of_scope": "対象外", "unconfirmed": "未確認"}
    counts = {key: f"{label} {summary['counts'][key]}件" for key, label in labels.items()}
    if not summary["confirmed"] and summary["counts"]["pending"]:
        current = sum(1 for entry in summary["entries"] if entry["status"] == "pending" and "order" in entry)
        later = summary["counts"]["pending"] - current
        counts["pending"] += f"（今回の対象 {current}件、後回し {later}件）"
    print("　".join(counts.values()))
    locators = {entry["id"]: entry["locator"] for entry in summary["entries"]}
    for candidate in summary["candidates"]:
        print("REQ候補", candidate["id"], candidate["title"], candidate.get("item", ""))
        print("　粒度の理由", candidate["rationale"])
        print("　根拠", "、".join(f"{key}（{locators.get(key, '参照先なし')}）" for key in candidate["entries"]))
    if not summary["confirmed"] and summary["counts"]["pending"]:
        print("未対応の行は粒度確認後に対応付けます。行ごとの詳細は --json で確認できます。")
    for entry in summary["entries"]:
        if not summary["confirmed"] and entry["status"] == "pending":
            continue
        label = labels[entry["status"]]
        if not summary["confirmed"] and entry["status"] == "unconfirmed":
            scope = "今回の対象" if "order" in entry else "後回し"
            label += f"（{scope}）"
        print(label, entry["id"], entry["locator"], "、".join(entry.get("items", [])),
              entry.get("reason", ""))
        if "divergence" in entry:
            print("　原典との差異", entry["divergence"], entry["decision"])
    for judgment in summary["judgments"]:
        print("判断事項", "解決済み" if judgment["resolved"] else "判断待ち",
              judgment["topic"], judgment["kind"], judgment["reason"],
              "自動検出" if judgment.get("detected") else "手書き")
        print("　判断事項digest（decision の judgment に転記）", judgment["digest"])
        if judgment.get("entries") or judgment.get("items"):
            print("　関係する節", "、".join(judgment.get("entries", [])) or "なし",
                  "関係する項目", "、".join(judgment.get("items", [])) or "なし")


def compact_import(unit):
    """初回は対応表で説明する行を警告、停止理由、人の判断に繰り返さない。"""
    hidden = set()
    for summary in unit["intake"]:
        if summary["confirmed"]:
            continue
        for entry in summary["entries"]:
            if entry["status"] in ("pending", "unconfirmed"):
                message = pending_message(entry)
                hidden.update((message, f"{summary['path']} {message}"))
        for judgment in summary["judgments"]:
            if not judgment["resolved"]:
                message = f"判断事項（{judgment['topic']}） {judgment['reason']}"
                hidden.update((message, f"{summary['path']} {message}", judgment["topic"]))
    return {**unit, **{key: [text for text in unit[key] if text not in hidden]
                       for key in ("stop_reasons", "human_decisions")}}, hidden


def print_pack_contents(packs, names):
    for group, labels, heading in (("items", "item_labels", "項目"),
                                   ("registries", "registry_labels", "登録簿")):
        entries = [f"{packs[name][labels][kind]}（{kind}）"
                   for name in names for kind in packs[name][group]]
        print(f"　{heading} {'、'.join(entries) or 'なし'}")


def print_guidance(unit):
    converge = unit.get("converge")
    limits = unit.get("guidance", {}).get("limits", {})
    for item in unit["human_decisions"]:
        if item not in limits.values():
            print("人の判断", item)
    for item in unit["stop_reasons"]:
        if item in limits.values() or item in unit["human_decisions"]:
            continue
        if converge and converge["ready"] and item == MISSING_COMPLETION:
            continue
        print("停止理由", item)
    handoffs = {entry["message"] for entry in unit.get("predecessor_guidance", [])}
    for item in unit["next_actions"]:
        if item in handoffs:
            print("引き継ぎ", item)
        elif item.startswith(WITHDRAWAL_GUIDANCE):
            print("中止する場合", item.removeprefix(WITHDRAWAL_GUIDANCE).strip(),
                  "（AIが最新の提示と照合するために依頼IDを使用します。依頼者の入力は不要です）")
        elif item.startswith(POLICY_CHECK):
            print("確認点", item)
        elif "\n" in item:
            print("次の行動", item, sep="\n")
        else:
            print("次の行動", item)
    if converge:
        if converge["ready"]:
            print("収束チェック　完了可能（complete で完了記録を残してください）")
            if converge["exceptions"]:
                print("例外として残すズレ", "、".join(converge["exceptions"]))
        else:
            print(f"収束チェック　ズレ{len(converge['blockers'])}件（停止理由を分類して戻す）")
    for entry in unit.get("partial_summary", []):
        parts = []
        if entry["pending_targets"]:
            parts.append(f"残り{len(entry['pending_targets'])}件 {'、'.join(entry['pending_targets'])}")
        if entry["accepted_targets"]:
            parts.append(f"例外で受け入れ済み{len(entry['accepted_targets'])}件 "
                         f"{'、'.join(entry['accepted_targets'])}")
        print(f"partial内訳　{entry['label']}{entry['count']}件（{'、'.join(parts)}）")
    candidates = unit.get("exception_candidates", [])
    if candidates:
        print(f"例外候補　{len(candidates)}件（受け入れを見送って修正・追加確認に戻す"
              "選択肢もある。判断がない間は記録を作らない）")
        for entry in candidates:
            expires = entry["expires_proposal"] or "依頼者または承認者と決める"
            if entry.get("confirmation_due_missing"):
                expires += "（決めた期限は確認待ちの due にも記入し、例外の expires と同日にする）"
            note = f"　{entry['handover_note']}" if entry.get("handover_note") else ""
            print(f"例外候補　{entry['target']}　{entry['label']}　未確認内容 {entry['evidence']}"
                  f"　影響 {entry['impact']}　期限の案 {expires}{note}")


def print_references(units, packs):
    references = {}
    for unit in units:
        for path in dict.fromkeys(unit["references"]):
            references.setdefault(path, []).append(unit.get("id"))
    if not references:
        return
    print("参照文書（パスはスキルフォルダ基準）")
    guides = {f"references/{name}.md" for name in packs}
    for path, ids in references.items():
        if path == "references/core.md":
            label = "核"
        elif path in guides or path.startswith("references/combinations/"):
            label = "必要に応じて"
        else:
            label = "工程"
        suffix = f"（{'、'.join(ids)}）" if len(ids) < len(units) else ""
        print(label, path + suffix)


NEXT_KEYS = ("phase", "return_to", "next_actions", "stop_reasons", "human_decisions", "references",
             "can_request", "can_approve", "can_implement", "can_withdraw", "confirmation_block", "converge",
             "partial_summary", "exception_candidates",
             "route", "handover_confirmations", "predecessor_guidance", "approval_expiry")


def slim_state(result, *, human_output=False):
    """next は次の行動、validate は合否と工程の停止理由に絞る。"""
    keys = NEXT_KEYS if result["command"] == "next" else ("phase", "stop_reasons")
    if human_output:
        keys += ("guidance",)
    slim = {key: result[key] for key in
            ("output_version", "command", "ok", "errors", "warnings", "message")
            if key in result}
    if result["command"] == "validate":
        slim.update(error_count=len(result["errors"]), warning_count=len(result["warnings"]))
    else:
        slim.update({key: result[key] for key in ("packs", "generated_state", "generated_outputs") if key in result})
    slim.update({key: result[key] for key in keys if key in result})
    slim["changes"] = []
    for unit in result["changes"]:
        change = {key: unit[key] for key in ("id", *keys) if key in unit}
        if result["command"] == "next" and "review_prep" in unit:
            change["generated_state"] = unit["review_prep"]["generated_state"]
        slim["changes"].append(change)
    return slim


def human(result, target_id=None):
    def needs_shortening(value):
        return result["command"] == "status" and bool(value) and len(value) > 12

    def version_text(value):
        if needs_shortening(value):
            return value[:12] + "…"
        return value

    def shows_details(unit):
        return unit.get("phase") and (target_id is None or unit.get("id") == target_id)

    if "help" in result:
        print(result["help"], end="")
        return
    units = result.get("changes") or [result]
    hidden = set()
    if result["command"] == "import" and result.get("intake"):
        unit, hidden = compact_import(result)
        units = [unit]
    version_shortened = needs_shortening(result.get("project_revision")) or any(
        needs_shortening(unit.get("revision"))
        or needs_shortening(unit.get("implementation_version"))
        or needs_shortening(unit.get("test_plan_version"))
        or any(needs_shortening(value) for value in unit.get("test_inputs", {}).values())
        for unit in units if shows_details(unit)
    )
    if result["command"] == "validate":
        print("検証合格" if result["ok"] else "検証不合格",
              f"エラー{len(result['errors'])}件", f"警告{len(result['warnings'])}件")
    if result["command"] == "build":
        print("生成成功" if result["ok"] else "生成失敗",
              f"生成物 {result.get('generated_state', '不明')}",
              f"エラー{len(result['errors'])}件", f"警告{len(result['warnings'])}件",
              f"生成ファイル{len(result.get('files', []))}件")
    for unit in units:
        if shows_details(unit):
            for reason in unit.get("guidance", {}).get("limits", {}).values():
                print("人の判断", unit["id"], reason)
    if "message" in result:
        print(result["message"])
    if "available" in result:
        available = result["available"]
        for name, pack in available.items():
            status = "有効" if name in result["packs"] else "未有効"
            if not result.get("initialized", True):
                status = "未初期化（init後は常に有効）" if name == "core" else "未初期化"
            dependencies = "、".join(pack["depends_on"]) or "なし"
            print(f"{name}　{pack['label']}　{status}　依存先 {dependencies}")
            print(f"　{pack['description']}")
            print_pack_contents(available, [name])
            if pack["depends_on"]:
                # 常に有効な核は独立して表示し、選んだパックとその依存先をまとめる。
                names = [key for key in enabled_packs(available, [name]) if key != "core"]
                labels = "、".join(available[key]["label"] for key in names)
                print(f"　依存込みで書けるもの（{labels}）")
                print_pack_contents(available, names)
    for key, label in (("errors", "エラー"), ("warnings", "警告")):
        if result["command"] == "build" and key == "warnings":
            continue
        for issue in result[key]:
            if key == "warnings" and issue["target"] == target_id and issue["message"] in hidden:
                continue
            origin = f"　項目ID {issue['item_id']}" if "item_id" in issue else ""
            print(f"{label}　{issue['target']}　{issue['message']}{origin}")
    for item in result.get("handover_confirmations", []):
        overdue = "　期限切れ" if item.get("overdue") else ""
        print(f"例外を受け入れて完了（実機確認待ち）　{item['change']}　{item.get('target') or ''}"
              f"　{item['what']}　担当 {item['owner']}　期限 {item.get('due') or 'なし'}{overdue}")
    if result.get("project_revision") and result["command"] != "build":
        print("正本全体の仕様リビジョン", version_text(result["project_revision"]))
    if version_shortened:
        print("版の全文は status --json で確認できます。")
    record = result.get("record", {})
    guided_units = []
    remaining = VALIDATE_REASON_LIMIT
    if result["command"] == "validate":
        count = sum(len(unit["stop_reasons"]) for unit in units if unit.get("phase"))
        if count:
            print(f"停止理由 {count}件")
        if count > remaining:
            print(f"先頭{remaining}件を表示します。全件は next または status で確認してください。")
    for unit in units:
        if not unit.get("phase"):
            continue
        phase = unit["phase"]
        if unit.get("guidance", {}).get("kind") == "rereview":
            phase += "（再レビュー待ち）"
        print(f"工程　{unit.get('id', '')}　{phase}")
        if not shows_details(unit):
            continue
        if result["command"] in ("validate", "build"):
            reasons = unit["stop_reasons"]
            if result["command"] == "validate":
                reasons = reasons[:remaining]
                remaining -= len(reasons)
            for reason in reasons:
                print("停止理由", reason)
            continue
        if route := unit.get("route"):
            label = "軽量" if route["mode"] == "light" else "通常"
            detail = f"（選んだ人: {route['actor']}、理由: {route['reason']}）" if "actor" in route else ""
            print(f"工程の重さ　{label}ルート{detail}")
        guided_units.append(unit)
        print_guidance(unit)
        if len(guided_units) == 1 and result["command"] in ("status", "next") and "generated_state" in result:
            print("生成物", result["generated_state"], result["generated_outputs"])
            if result["generated_state"] == "stale" and any(u.get("converge", {}).get("ready") for u in units):
                print("完了可能な変更単位は、現在の正本・実装・検証記録を直接照合しているため、生成物が古くても完了できます。")
        if result["command"] == "next":
            continue
        if withdrawal := unit.get("withdrawal"):
            print("取り下げ", withdrawal["request_id"], "判断者", withdrawal["actor"],
                  "日時", withdrawal["at"], "理由", withdrawal["reason"])
        if result["command"] == "import":
            for summary in unit["intake"]:
                show_intake(summary)
        for key, label in (("revision", "仕様リビジョン"), ("implementation_version", "実装の版")):
            if unit.get(key):
                print(label, version_text(unit[key]))
        if unit.get("return_to"):
            print("戻り先", unit["return_to"])
        candidates = unit.get("impact_candidates", [])
        if candidates and unit["phase"] == "完了":
            # 完了単位は件数に畳む。照合用の候補・根拠・判断は JSON にそのまま残す。
            print(f"影響候補 {len(candidates)}件（判断済み。候補・根拠・判断の詳細は"
                  " status --json の impact_candidates、impact_basis、impact_decisions で確認）")
        elif candidates:
            decisions = unit.get("impact_decisions", {})
            omitted_basis = False
            for target in candidates:
                state = unit.get("impact_removed", {}).get(target)
                decision = decisions.get(target)
                label = target
                if state:
                    label += f"（{state}）"
                basis = unit.get("impact_basis", {})
                decided = bool(decision) and target in basis and decision.get("basis") == basis[target]
                if decision:
                    handoff = f"→{decision['successor']}" if decision.get("successor") else ""
                    status = "判断済み" if decided else "要再確認"
                    action = decision.get("action")
                    label += f"（{status}: {action}{handoff}）" if action else f"（{status}）"
                print("影響候補", label)
                # 根拠ハッシュは、判断の記録・再確認に転記が必要な候補だけ示す。
                if target in basis:
                    if decided:
                        omitted_basis = True
                    else:
                        print("影響判断の根拠", target, basis[target])
            if omitted_basis:
                print("判断済み候補の根拠は status --json の impact_basis で確認")
        if unit.get("review_policy"):
            print("レビュー方針", unit["review_policy"])
        # 聞き取り記録がまだ無い単位では、機械チェックやレビュー方式を出さない。
        if (prep := unit.get("review_prep")) and unit["phase"] != "聞き取り":
            check = prep["mechanical_check"]
            print("機械チェック", "合格" if check["passed"] else mechanical_check_failure(check),
                  f"警告{check['warning_count']}件")
            modes = {"full": "全体レビュー", "diff": "差分レビュー", "current": "現在の版はレビュー済み"}
            mode = modes[prep["mode"]]
            if prep.get("reference_only"):
                print("レビュー方式（参考）", mode)
            elif prep["reason"] == f"{mode}です。":
                print("レビュー方式", mode)
            else:
                print("レビュー方式", mode, prep["reason"])
            print("レビュー範囲",
                  f"対象{len(prep['scope_items'])}件、変更{len(prep['changed_items'])}件、"
                  f"影響{len(prep['affected_items'])}件、文脈{len(prep['context_items'])}件、"
                  f"削除{len(prep['deleted_items'])}件（変更の内訳。項目の一覧は status --json の review_prep）")
            if prep["mode"] != "current" and prep["previous_findings"]:
                if prep.get("reference_only"):
                    print(f"前回の必須指摘（参考） {len(prep['previous_findings'])}件")
                else:
                    print(f"前回指摘{len(prep['previous_findings'])}件の解消確認を行う")
        if unit.get("test_plan_version"):
            print("テストの対応付けの版", version_text(unit["test_plan_version"]))
        if unit.get("presentation") and unit["presentation"]["request_id"] != record.get("request_id"):
            print("依頼ID（AIが承認・取り下げに使用）", unit["presentation"]["request_id"])
            for ref in [unit["presentation"]["digest"], *unit["presentation"]["detail"]]:
                print("提示", ref["path"])
        if "test_targets" in unit:
            scope = "全件" if unit.get("test_plan_version") else "暫定件数（再計画後に確定）"
            print(f"この変更の検証対象 {len(unit['test_targets'])}件（test_targets）"
                  f"、結果記録が必要な{scope} {len(unit['tests'])}件（tests、回帰を含む）")
        for target, version in unit.get("test_inputs", {}).items():
            print("テスト候補", target, "入力版", version_text(version))
        targets = unit.get("semantic_targets", [])
        if targets:
            print(f"意味的チェックの受入条件 {len(targets)}件")
            if unit["phase"] == "検証" and "completion_template" not in unit:
                for target in targets:
                    print("　", target, sep="")
        if "completion_template" in unit:
            print("完了記録の雛形（確認用）")
            print(yaml.safe_dump([unit["completion_template"]], allow_unicode=True, sort_keys=False), end="")
    print_references(guided_units, result.get("packs", []))
    if result["command"] == "build":
        return
    if result["command"] == "request" and "files" in result:
        print("確認ダイジェスト specs/markdown/_project/digest.md（閲覧HTML specs/spec.html）")
    if record and result["command"] in ("request", "approve"):
        if result["command"] == "approve":
            print("承認", record["request_id"], "承認者", record["actor"], "承認日時", record["at"])
            print("承認した仕様リビジョン", record["revision"])
        else:
            print("依頼ID", record["request_id"])
            print("提示した仕様リビジョン", record["revision"])
        delta = result["delta"]
        count = len(delta["changes"]) + len(delta.get("setting_changes") or [])
        print(f"差分 {count}件", record["digest"]["path"])
        for ref in record["detail"]:
            print("詳細", ref["path"])
        return
    for path in result.get("files", []):
        print("検査対象" if result["command"] == "check" else "生成", path)
    show_check_material = result["command"] == "check" and record.get("type") != "implementation"
    if show_check_material and "bindings" in result:
        print("束縛")
        print(yaml.safe_dump(result["bindings"], allow_unicode=True, sort_keys=False), end="")
    for key, label in (("upstream", "上流"), ("downstream", "下流")):
        if key in result:
            print(label, result["id"])
            for row in result[key]:
                print(row["kind"], " → ".join(row["path"]))
    if "items" in result and (not record or show_check_material):
        print(yaml.safe_dump({"正本": result["items"], "関係": result.get("relations", []),
                              "変更提案": result.get("proposals", [])}, allow_unicode=True, sort_keys=False))
    if result["command"] == "check" and record:
        print("束縛", len(record["bindings"]), "件")
        for move in record.get("moves", []):
            old, new = move["from"], move["to"]
            print("束縛の移動", old["kind"], old["id"], old["path"], old.get("anchor", "-"),
                  "→", new["path"], new["anchor"], "判断者", move["actor"], "理由", move["reason"])
    if "target" in record:
        summary = ["判定対象", record["target"], "結果", record["result"]]
        if "partial_reason" in record:
            labels = {"evidence_gap": "証拠不足", "implementation_gap": "実装未達",
                      "rejudgeable": "再判定可能"}
            summary.extend(["理由の種類", labels[record["partial_reason"]]])
        if "acceptance" in record:
            labels = {"pass": "合格", "fail": "不合格", "unknown": "不明"}
            summary.extend(["受入判定", labels[record["acceptance"]], "実行者"])
        else:
            summary.append("判定者")
        print(*summary, record["actor"])
    if "material" in result and not record:
        print("判定材料")
        print(yaml.safe_dump(result["material"], allow_unicode=True, sort_keys=False), end="")


def configure_utf8():
    """Windowsコンソールの既定の文字コードでも日本語出力が文字化けしないようにする。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass


def main(argv):
    configure_utf8()
    output_json = "--json" in argv
    argv = [arg for arg in argv if arg != "--json"]
    result = {
        "output_version": 1, "command": argv[0] if argv else "help", "ok": False,
        "phase": None, "return_to": None, "next_actions": [], "stop_reasons": [],
        "human_decisions": [], "references": [], "revision": None, "project_revision": None,
        "implementation_version": None, "errors": [], "warnings": [], "changes": [], "intake": [],
    }
    target_id = None
    try:
        choices = parsers()
        args = choices[""].parse_args(argv)
        if args.command in RECORD_COMMANDS:
            target_id = args.id
        if args.help or args.command in (None, "help"):
            topic = (args.topic or ("help" if args.help else None)) if args.command == "help" else args.command
            result.update(command="help", help=choices[topic or ""].format_help())
            code = 0
        elif args.command in ("impact", "context") and not args.id:
            raise ValueError("項目IDまたは登録簿のキーを指定してください。")
        elif args.command in RECORD_COMMANDS and not args.id:
            raise ValueError(f"変更IDを指定してください。{args.command} <変更ID> の形で実行します。")
        else:
            code = execute(args, result, human_output=not output_json)
    except (OSError, ValueError, TypeError, yaml.YAMLError) as error:
        result["message"] = str(error)
        result["stop_reasons"] = [str(error)]
        code = 2
    result.pop("action_failed", None)
    result["ok"] = code == 0
    if result["command"] in ("next", "validate") and "help" not in result:
        result = slim_state(result, human_output=not output_json)
    if output_json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        human(result, target_id)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

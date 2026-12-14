# 変更提案（差分の提案）

## 位置づけ

承認済みの項目は、合意済みの正本である。
その内容を変えるときは、正本を直接書き換える前に、変更のまとまりを変更提案としてまとめ、レビューと承認を経てから反映する。
提案は「何がどう変わるか」の差分の単位であり、決定（DEC）が「なぜそう決めたか」の記録である点で、役割が異なる。
判断を伴う変更は、従来どおり DEC にも記録する。

## 対象

対象は、承認済み項目の変更と廃止、および、追加に伴って必要になる承認済み項目の変更とする。
draft の項目だけの編集と、新規項目だけの追加は対象外であり、直接編集してよい。
承認されるまで、正本は変更しない。

## 置き場所と形式

提案は `specs/yaml/_plans/<change-name>.change.yaml` に置く。
change-name は、変更を表す短い名前とする。
形式は次とする。

```yaml
change:
  name: <change-name>
  title: <変更の題>
  status: proposed
  created: <YYYY-MM-DD>
  # expires_at: <YYYY-MM-DD>
  # waiver_closed_at: <YYYY-MM-DD>
  reason: |
    <なぜ変えるか>
  reason_kind: null
  approved_by: null
  approved_at: null
changes:
  - item: <項目ID>
    kind: modify
    before: <変更前の振る舞い>
    after: <変更後の振る舞い>
    summary: |
      <何がどう変わるか>
unchanged:
  - <変えない項目IDや振る舞い>
  - item: <項目ID>
    criterion: <変えない振る舞い・受け入れ条件の要旨>
    note: <任意の補足>
impacts:
  - item: <影響候補の項目ID>
    direction: downstream
    hops: 1
    disposition: null
```

status は proposed、approved、applied、rejected のいずれかとする。
kind は add（追加）、modify（変更）、deprecate（廃止）のいずれかとする。
新規項目の追加は、item に `new:<種類>`（例: new:specification）と書く。
add は、承認済み項目の変更を伴う変更のまとまりに新規項目の追加が含まれる場合に使う。
新規項目だけの追加では、提案自体を作らない。
approved_by と approved_at は承認時に記録し、approved_at は created と同じ日付形式（YYYY-MM-DD）とする。
任意の `change.expires_at` に、提案の有効期限または適用済みの期限付き例外（waiver）の失効期限を YYYY-MM-DD 形式で書く。
YAML の日付と、引用符で囲んだ日付文字列のどちらでもよい。
期限を設定しない場合は、欄を省略する。
定期点検では、proposed・approved・applied の提案について、期限が今日より前なら期限切れ、今日から14日以内なら期限間近として報告する。
期限付き例外は applied になった後も監視する。例外が終了したら `change.waiver_closed_at` に終了日を YYYY-MM-DD 形式で記録すると、期限監視の対象から外れる。
reason_kind は任意で、変更理由の主因を environment_change（環境変化）、operational_learning（運用で得た知見）、definition_correction（定義の修正）のいずれか1つで書く。未分類でもよい。
主因の判定は、承認時点ですでに成り立っていた条件を見落としていたなら定義の修正とし、承認後に条件が変わったなら環境変化、承認後に運用で分かったなら運用で得た知見とする。
理由の文章は reason に書き、reason_kind は主因の分類だけを書く。
summary には、変更前と変更後の違いがレビューで判断できる粒度で書く。
before と after は任意で、振る舞いの要旨を短く書く。
modify では before と after の両方を、add では after を、deprecate では before を書く。
正本の項目そのものの差分ではなく、振る舞いとして何が変わるかを書く場所であり、細部の差分は反映後の正本と Git の履歴で追う。
unchanged は任意で、この変更で変えない項目や振る舞いを列挙する。
近くの項目も一緒に直したくなったときに、変更の範囲を広げないための宣言として書く。
要素は、文字列で項目や範囲を宣言する形と、item と criterion で振る舞い単位に書く形の、どちらでもよい。
criterion には、その項目の今の振る舞いや受け入れ条件のうち、この変更の後も保たれるものを要旨で書く。note は任意の補足である。
バグ修正のように「直す部分以外は今の振る舞いを保つ」ことが要点の変更では、振る舞い単位の形で書く。
保たれる振る舞いは、実装とレビューで unchanged の確認対象になる。
impacts は任意で、変更対象の項目からリンクを辿って届く影響候補の一覧である。
手で書かず、ツール（proposal_impact.py）が生成して提案ファイルへ添付する。
各要素は、候補の項目IDと、対象からの方向（upstream／downstream／both）と、最短のホップ数と、扱い（disposition）を持つ。
disposition は、承認の前後で候補ごとに記録する。
follow は変更に追随して直す、unaffected は影響なしと判断した、を表し、未記録は null とする。
note は任意の補足である。
候補はリンクで辿れる範囲だけであり、リンクで拾えない影響は別に確認する。
`proposal_impact.py` の起点は、提案に変更対象として記載した項目IDである。
登録簿の値が変更の起点となる場合は、起草前に `impact.py --registry <登録簿名> <キー>` で直接参照する項目とその下流を確認する。
直接参照する項目は変更対象に含めるか `unchanged` に宣言するかを決め、下流候補の扱いは `disposition` や提案の理由（`reason`）に残す。
前提や用語の意味の変化、データの移行、運用手順、外部システムとの契約、利用者への周知が、確認の観点になる。
拾えない影響への判断は、理由（reason）や unchanged や DEC に文章で残す。

## 手順

1. 変更提案を作る（status は proposed）。
   提案を作成・更新するときは、変更の担当者が次を実行して影響候補を提案ファイルへ添付する。

   ```bash
   python3 specs/yaml/tools/proposal_impact.py <project>/specs <change-name> [--depth N]
   ```

   提案の対象項目から上下流を辿った候補（方向・ホップ数つき）を、提案の `impacts` に書き戻す。
   再実行で候補は現在のリンクから作り直され、記録済みの扱い（disposition）と、到達できなくなった項目の記録済みの要素は保持される。
   承認の前に、並行する変更提案との重なりを次のコマンドで確認する。

   ```bash
   python3 specs/yaml/tools/proposal_conflicts.py <project>/specs
   ```

   同じ項目を変える提案同士や、片方が変えて片方が unchanged と宣言した項目は、承認順序で結果が変わるため、重なりがあれば承認の前に解消するか、順序を決めて記録する。
2. ユーザーが内容をレビューし、承認する。
承認の判断材料として影響候補を示し、候補ごとの扱い（disposition）は、承認の前後で記録する。
承認を依頼するときは、change.yaml そのものではなく、対象項目と変更の種類と要旨を読み物として示す。
あわせて、生成された変更提案のページ（`specs/markdown/_project/changes/`）と対象項目のページを案内し、要約だけで承認を求めない。
承認はユーザーだけが行い、status を approved にして、承認者（approved_by）と承認日（approved_at）を記録する。
却下された場合は、status を rejected にしてファイルは残す。
3. 承認後に、正本へ変更を反映する。
反映は tora-author の通常の改訂手順（版の更新、影響範囲の確認、終了チェック）で行う。
4. 反映が終わったら、提案の status を applied にする。
提案ファイルは削除せず、変更の履歴として _plans/ に残す。

## 緊急修正との関係

緊急修正は対象外とし、提案を事前に作らない。
事後に正本を追いつかせた記録として、status が applied の提案を残してもよい（任意）。
reason_kind で集計するときは、適用済み（applied）の提案を単位とし、緊急修正のように提案を経ない変更は集計に入らない。未分類の件数もあわせて見ること。

## ツールについて

提案ファイルは _plans/ に置き、`validate.py` は記入された `change.expires_at` と `change.waiver_closed_at` の日付形式を検証する。
生成（tora-build）は、提案がある場合に _project/changes.md へ変更提案の一覧を出す。
一覧は要約表（提案へのリンク・状態・作成日・変更対象の件数）だけとし、詳細は提案ごとに _project/changes/<提案名>.md へ分ける。
詳細には、状態と理由と、項目ごとの種類と変更前・変更後の要旨が並ぶ。
unchanged の構造化した要素は、変えない振る舞いの表として並ぶ。
impacts がある提案では、影響候補が方向・ホップ数・扱いの表として並ぶ。
下流の項目の再確認は、変更フローの影響範囲の確認で行うものであり、この一覧はその代替ではない。
差分の自動生成と自動反映のツールは用意しない。

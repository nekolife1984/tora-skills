# TORA

TORA は YAML で書いた要件や仕様を検証し、Markdown と HTML の仕様書を生成するスキルです。
変更単位ごとに影響範囲を調べ、レビュー、承認、実装、検証の進み具合を確認できます。
画面、データ、設計、運用の項目は必要に応じてパックで追加できます。
既存文書やコードからの取り込みはパックではなく常時有効で、原典対応表とREQ候補の粒度確認を経て下書き項目を作れます。

## 導入と起動

導入先のプロジェクトで、Python 3.10 以降の環境に PyYAML と jsonschema を用意します。
手元の作業ツリーから `tora` スキルを導入します。
以下のパスは手元の TORA の場所に置き換えてください。

```sh
python3 -m pip install PyYAML jsonschema
npx skills add /path/to/tora --skill tora
python3 -B .agents/skills/tora/scripts/tora.py init
```

GitHub 経由で取得できる環境では `npx skills add nekolife1984/tora-skills --skill tora` も使えます。
導入先の `specs/tora.yaml` に形式、項目定義、CLIの版と有効なパックを記録します。
プロジェクトの目的は `purpose` に書くか、`init --purpose "目的の文章"` で設定できます。題名は `title`、ドメイン名は `domains` に書くか、`init --title "題名" --domain COUNT=文字数` で設定できます。
目的はMarkdownとHTMLの仕様書に表示され、未設定の場合は「（未設定）」と表示されます。
目的が提示・承認時の値と異なる間は仕様リビジョンが変わり、提示と承認は失効します。元の値に戻すと同じ版として扱われます。
コマンドの使い方と出力の読み方はCLIの `help` で確認できます。
提示済みの変更を人の判断で中止する場合は `help withdraw` を、関数名の変更やファイル間の束縛の移動を記録する場合は `help check` を参照してください。

## 更新

スキルを更新する場合は、導入時と同じ `npx skills add` をもう一度実行します。
旧版（2.x）のスキル7本（`tora-author`、`tora-build`、`tora-implement`、`tora-project-init`、`tora-review`、`tora-router`、`tora-validate`）が導入先に残っている場合は、旧形式とは互換性がないため、導入先のスキル配置先から削除してください。
ローカルパスから導入した場合は、先に手元の作業ツリー自体を更新してから再実行してください。
GitHub経由の場合は、再実行で最新を取得できます。
ローカル導入では `npx skills update` の対象にならないため、更新は再実行で行います。
更新前に、現在の `.agents/skills/tora/` のコピーを残しておいてください。
更新後は `python3 -B .agents/skills/tora/scripts/tora.py validate` を実行します。
形式、項目定義、CLIのいずれかの版が合わない間は工程判定を進めません。
その場合は残しておいたコピーに戻すか、記録された版に対応するコミットを取得して導入し直してください。

## パックの設定と使い方

既定の `init` は核の要件、仕様、テスト、決定、方針と、用語集、パラメータを用意します。
初期化時に画面と設計を使う場合は `init --packs screen,design` を指定します。
初期化済みのプロジェクトで画面を追加する例です。

```sh
cli=.agents/skills/tora/scripts/tora.py
python3 -B "$cli" pack list
python3 -B "$cli" pack enable screen
python3 -B "$cli" validate
python3 -B "$cli" next
```

`screen`（画面）は `data`（データ）と `operations`（運用）も有効にします。
`data` は `operations` も有効にします。
`design`（設計）と `operations` は単独で追加できます。
`next` が案内するガイドと `specs/yaml/_templates/` の雛形を使い、項目を `specs/yaml/items/` に書きます。
`validate` で検証し、`build` で仕様書を生成します。
Markdownの目次とプロジェクト概要、HTMLのトップとプロジェクト概要に、題名・目的・要件・仕様・画面のつながりをまとめた概要図が出ます。核だけのプロジェクトでも生成できます。

## 制限

パックは追加のみで、無効化はできません。
任意の参照に必要なパックは明示的に追加してください。
未有効の項目や登録簿、解釈できない参照がある間は承認依頼と承認が止まります。
旧形式との互換性はありません。

## 画面イメージ

画面パックで配置や操作を確認するためのサンプルを提案し、採用した表示と操作をSCRの `elements` と `actions`、関連する要件・仕様のYAMLに書き戻します。
画面イメージは原則必須です。理由がある場合だけ省略し、理由をSCRの `screen_image_reason` に書きます。イメージと理由の両方、またはどちらもない場合は検証エラーになります。

画像を掲載する場合は `specs/yaml/assets/screens/selection.svg` にSVG（PNGも可）を置き、SCRに次の任意欄を追加します。

```yaml
screen_image: screens/selection.svg
```

パスは `specs/yaml/assets/` からの相対パスです。名前には文字、数字、下線、ハイフンを使い、拡張子は `.svg` か `.png` にします。
画像は8 MiB以下です。PNGは縦横各8192px以下、合計1600万画素以下、SVGはviewBoxかwidth・heightの縦横各8192以下です。画像の欠落、範囲外のパス、シンボリックリンク、形式の不備は検証エラーになります。
SVGのルート要素には `xmlns="http://www.w3.org/2000/svg"` が必要です。SVGではscript、foreignObject、image、a、animate、イベント属性（on〜）、外部参照、DOCTYPE、ENTITY、コメント、処理命令は使えず、参照は同一文書内の `#id` だけです。PNGで使用できるチャンクは `IHDR`、`IDAT`、`IEND`、`PLTE`、`tRNS`、`gAMA`、`pHYs`、`sRGB` です。Exifやテキストなどのメタデータを含むPNGは検証エラーになります。許可されていないチャンクを除去したPNGを再登録してください。
画像を差し替えると同じパスでも、その画面を対象または上流に含む進行中の変更の提示と承認が失効します。新しい版でレビュー、提示、承認をやり直します。
画面が下流の影響候補にある場合は、画像だけの差し替えでも現在の `impact_basis` で影響を判断し直します。

## サンプル

各サンプルには生成済みのMarkdownと閲覧HTMLが入っています。
そのまま読む場合は、各サンプルの `specs/spec.md`（生成目次）と `specs/spec.html`（閲覧HTML）を開いてください。

リポジトリのルートから次のコマンドを実行すると、文字数表示のサンプルを一時ディレクトリにコピーして仕様書を生成できます。

```sh
cli="$PWD/skills/tora/scripts/tora.py"
sample="$(mktemp -d)"
cp -R examples/sample/. "$sample/"
cd "$sample"
python3 -B "$cli" init
python3 -B "$cli" validate
python3 -B "$cli" build
```

`specs/spec.html` をブラウザで開くと、プロジェクト概要と種別ごとの項目一覧（カード／リスト切替）、検索、状態での絞り込み、確認ダイジェスト、変更提案、トレーサビリティ対応表、繋がり図を確認できます。
`specs/spec.md` は生成目次で、項目別Markdownは `specs/markdown/items/`、プロジェクト共通ページは `specs/markdown/_project/`、変更提案ごとのページは `specs/markdown/changes/` に出ます。
生成物には同じ仕様リビジョンを表示し、手で編集しません。
サンプルの変更単位は仕様レビュー待ちです。

図書予約の全パックのサンプルを試す場合は、コピー元を `examples/sample-packs/.` に替えます。
図書選択の画面イメージは `specs/markdown/items/SCR-BOOK-001.md` と閲覧HTMLの同じ項目で確認できます。Markdownは `specs/markdown/_project/assets/` の画像を参照します。HTMLと承認依頼の単一Markdownには画像を埋め込みます。
このサンプルの既存TESTは変更対象外なので、確認ダイジェストと対応表に「接続あり・承認未確認」と表示されます。
画面遷移図、状態遷移図、フロー図、構成図、ジョブ依存図、データ関係図、連携構成図、関係図を Markdown の Mermaid と HTML の SVG で確認できます。各図には読み方を1行添えます。

既存文書からの取り込みのサンプルを試す場合は、コピー元を `examples/sample-intake/.` に替えます。
`import count` で原典対応表とREQ候補、判断事項digestを確認できます。
このサンプルは粒度確認済みで未承認のため、通常のレビューと承認の工程に乗ります。

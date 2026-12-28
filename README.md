# TORA

**AIと仕様を固めてから、実装へ。**

TORAは、Claude CodeやCodexなどのAIエージェントに導入して使う、仕様駆動開発（SDD）のスキルです。
作りたいものを対話で整理し、仕様の作成・レビュー・承認を経て、実装と検証へ進みます。
決まったことと未決のことを残し、AIと人が同じ仕様を確認しながら開発できます。

TORAはTraceability-Oriented Requirements Architectureの略で、名前は「虎の巻」に由来します。
要件・仕様・設計・テストのつながりを追える仕様書を、開発の虎の巻として残すことを目指しています。

![TORAの概念図。人とAIが対話し、AIがYAML正本を更新、人は生成仕様書で確認・承認、ワークフローCLIが工程判定と案内を行う](assets/tora-concept.svg)

## こんなときに

- AIが想定と違う前提で実装を進めてしまう。
- 要件・仕様・テストのつながりを追えるようにしたい。
- 変更の影響を確認してから、実装に進みたい。
- 既存の文書やコードをもとに、仕様を整理し直したい。

## TORAでできること

### YAMLから、読むための仕様書を生成

仕様の正本はYAMLです。
Markdownと閲覧用HTMLの仕様書を機械生成し、内容を直すときはYAMLを更新して生成し直します。
生成したMarkdown・HTMLは手で編集しません。

仕様書には、プロジェクト全体のつながりを見渡せる1枚の概要図が出ます。
画面パックでは画面イメージも掲載でき、文章と見た目の両方で仕様を確認できます。
閲覧用HTMLでは、項目の一覧や検索から必要な情報を探せます。

### 次にやることが分かるワークフロー

```text
聞き取り → 作成 → レビュー → 承認 → 実装 → 検証 → 完了
```

CLIが記録から現在の工程を判定し、次にやることを案内します。
未決事項が残る場合は承認・完了への進行を止め、人の判断を待ちます。
承認は人が行い、提示された版に結び付きます。
承認した対象の内容が変わると承認は失効し、改めて確認・承認が必要になります。

### 小さく始めて、必要な仕様を追加

基本となる「核」は、要件・仕様・テスト・決定・方針です。
画面・データ・設計・運用は任意パックとして、必要に応じて追加できます。

| 構成 | 整理する内容 |
| --- | --- |
| 核 | 何を作るか、どう振る舞うか、どう確かめるか、決めたことと方針 |
| 画面パック | 画面の表示や操作 |
| データパック | 扱うデータとその関係 |
| 設計パック | 実現方法や構成 |
| 運用パック | 運用に必要な仕様 |

レビューの強度は、利用者範囲（個人／限定／公開）に応じて変わります。
作るものの規模だけでなく、誰が使うかに合わせて確認を進められます。

### 既存の資産と、変更の影響を見える形に

既存の文書やコードを取り込み、要件候補を整理して仕様の下書きにできます。
新規開発にも、すでにあるプロジェクトの仕様整理にも使えます。

変更時には、要件・仕様・テストなどのつながりから影響範囲を機械的に抽出します。
抽出された影響を確認し、対応が必要かどうかを判断するのは人です。

## 他のSDDとの違い

TORAの特徴は、YAMLを唯一の正本にすること、CLIによる工程判定、未決事項での停止、提示した版への承認を組み合わせていることです。
仕様を書く手順だけでなく、合意した仕様から実装へ進む工程の進行まで機械化して支えます。

編集する仕様（YAML）と閲覧する仕様書（Markdown・HTML）の役割を分けています。
影響範囲の抽出は機械に任せ、仕様の承認や影響への対応は人が判断します。

## 導入

前提は、Python 3.10以降、PyYAML、jsonschema、Node.js（`npx`用）です。
導入先のプロジェクトで、仮想環境（venv）を作り、必要なライブラリを入れます。
以下はmacOS・Linuxでの例です。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install PyYAML jsonschema
```

Windowsでは、`python3` を `py` に、`.venv/bin/python` を `.venv\Scripts\python` に読み替えてください。

TORAを追加します。

```sh
npx skills add nekolife1984/tora-skills --skill tora
```

ライブラリを入れた仮想環境と同じPythonで初期化します。
導入先が `.claude/skills` などの場合は、`.agents/skills` を実際の導入先に読み替えてください。

```sh
.venv/bin/python -B .agents/skills/tora/scripts/tora.py init
```

TORAを更新するときは、導入先のプロジェクトで次を実行します。

```sh
npx skills update tora -p
```

導入後は、AIエージェントに「TORAを使って、○○の仕様を固めたい」と伝えてください。
目的や利用者、実現したいことの聞き取りから始められます。
コマンドの詳細はCLIの `help` で確認できます。

## サンプル

各サンプルには生成済みのMarkdown・HTMLが入っているので、導入前に仕様書を確認できます。

| サンプル | 内容 | 仕様書 |
| --- | --- | --- |
| [examples/sample](examples/sample) | 核のみの最小構成（文字数表示） | [Markdown](examples/sample/specs/spec.md) · [HTML](examples/sample/specs/spec.html) |
| [examples/sample-packs](examples/sample-packs) | 全パックを使った図書予約 | [Markdown](examples/sample-packs/specs/spec.md) · [HTML](examples/sample-packs/specs/spec.html) |
| [examples/sample-intake](examples/sample-intake) | 既存文書の取り込み | [Markdown](examples/sample-intake/specs/spec.md) · [HTML](examples/sample-intake/specs/spec.html) |

HTMLはダウンロードしてブラウザで開いてください。

## 利用上の制限

- 旧形式（2.x）との互換性はありません。
- パックは追加のみで、無効化はできません。
- 承認は人が行います。

# build-spec

対象プロジェクトのYAML仕様書から、人間向けMarkdownを生成する。

手順の正本は tora-build スキルの SKILL.md であり、このプロンプトは要約である。要約と SKILL.md が異なる場合は、SKILL.md に従う。

## 引数

`[specsフォルダのパス]`

## 手順

プロジェクトの `specs/yaml/tools/build.py` に、プロジェクト直下の `specs/` を第1引数として渡す。プロジェクト側にツールが無い場合は、tora-build スキルの scripts を使う。
生成前の検証ゲートでエラーが出た場合は、生成されずに止まるため、エラーと警告の一覧を報告する。
生成Markdownを直接編集しない。
生成物検証は build.py が自動で行うため、結果の `POST-BUILD CHECK:` の行を報告へそのまま引用する。
閲覧用HTML（`specs/html/index.html`）も生成の成功時に自動で再生成されるため、生成したかスキップしたかを報告に含める。
報告には、検証ゲートの結果と、生成した項目数を含める。
完了時は、tora-router の `references/handback-guide.md` の型で、次のアクションを案内する。

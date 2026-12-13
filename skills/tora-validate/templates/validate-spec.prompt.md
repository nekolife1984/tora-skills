# validate-spec

対象プロジェクトのYAML仕様書を検証する。

手順の正本は tora-validate スキルの SKILL.md であり、このプロンプトは要約である。要約と SKILL.md が異なる場合は、SKILL.md に従う。

## 引数

`[specsフォルダのパス] [項目ID（任意）]`

## 手順

プロジェクトの `specs/yaml/tools/validate.py` に、プロジェクト直下の `specs/` を第1引数として渡す。プロジェクト側にツールが無い場合は、tora-validate スキルの scripts を使う。
正本は変更しない。
項目IDがある場合は `specs/yaml/tools/impact.py` で影響範囲も出す。
生成物の検証を求められた場合は、`specs/yaml/tools/check_generated.py` で検証し、`POST-BUILD CHECK:` の行を報告へ含める。
定期点検を求められた場合は `specs/yaml/tools/checkup.py` で点検レポートを作る。
報告には、項目総数と種類別件数とエラー件数と警告件数と、各内容を含める。
検証を通っていない場合は、その旨を明言する。
完了時は、tora-router の `references/handback-guide.md` の型で、次のアクションを案内する。

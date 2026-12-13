# コードへの仕様IDの残し方

## 原則

実装の根拠は、コードから仕様へ辿れる形で残す。
`impl_check.py` は、コード側に仕様IDの文字列があるかで照合するため、IDは省略せずにそのまま書く。

## 残し方

処理の入口（関数、ハンドラ、コンポーネント）のコメントへ、根拠の仕様IDと設計IDを書く。
テストには、対応するテスト仕様IDをテスト名かコメントへ入れる。
コミットする場合は、コミットメッセージへ対象の仕様IDを含める。

例は次に挙げる通りである。

```python
# Implements: SPEC-AUTH-002 / DES-AUTH-001 / DDES-AUTH-001
def login(...):
    ...

def test_login_lock_after_5_failures():
    # Verifies: TEST-AUTH-002
    ...
```

## 対象の範囲

参照が必須なのは、仕様（SPEC）と画面（SCR）とインターフェース（IF）とデータ（DATAとPDATA）と設計（DESとDDES）とテスト（TEST）である。
要件（REQ）と非機能（NFR）と決定（DEC）は文脈であり、参照は任意である。

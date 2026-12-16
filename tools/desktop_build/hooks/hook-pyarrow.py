"""地図の一括保存に使う pa.table に絞る。標準フックの全収集を置き換える。

共有ライブラリは pyarrow.lib から PyInstaller が依存をたどって集める。
"""

hiddenimports = ["pyarrow.lib"]

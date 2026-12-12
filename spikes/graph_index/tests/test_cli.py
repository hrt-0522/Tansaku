"""煙のテスト：コマンド 1 つで入口・流れ・届かない関数が出る。"""

from graph_index_spike.cli import main

from .conftest import FIXTURES


def test_cli_report(capsys):
    assert main([str(FIXTURES), "--trace", "sample_app.main.create_order"]) == 0
    out = capsys.readouterr().out
    assert "POST /orders" in out
    assert "OrderService.place" in out
    assert "unused_helper" in out

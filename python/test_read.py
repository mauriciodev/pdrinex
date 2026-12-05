from rinex_reader import read_rinex

def test_load():
    d = read_rinex("tests/data/test.obs")
    assert "header" in d
import pytest

from scraper.evaluation import select


def candidate(value="001", **changes):
    c = dict(whole=value, enlarged=value, unscaled=value, native=[value])
    c.update(changes)
    return c


def test_conservative_selection():
    assert select(candidate()) == ("001", "consistent")
    assert select(candidate("2,11.61", unscaled="2,11.61|")) == ("2,11.61", "native_border")


@pytest.mark.parametrize("changes", [
    dict(native=["001","001"]), dict(native=["01"]),
    dict(unscaled="001|", native=[]), dict(whole="(001)"),
    dict(whole="001-"), dict(unscaled="0.01"), dict(enlarged=""),
    dict(whole="75%", unscaled="7.5%", enlarged="7.9%", native=[]),
    dict(whole="211.61", enlarged="2,11.61", unscaled="2,11.61|", native=["2,11.61"]),
])
def test_abstain(changes):
    assert not select(candidate(**changes))[0]

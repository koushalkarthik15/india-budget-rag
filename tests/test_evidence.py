import pytest

from acquisition.evidence import STATES, SECTORS, departments, matrix, pilot_links, seeds
from acquisition.http import check_url


def test_requirements():
    baseline = [dict(state=s, fy=f"{y}-{y-1999}", sector=k, paths="")
                for s in [*STATES, "union"] for y in range(2021, 2027) for k in SECTORS]
    rows = list(matrix(baseline, []))
    assert len(rows) == len({r["id"] for r in rows}) == 540
    assert {r["status"] for r in rows} == {"unadjudicated"}


def test_department_not_fixed_number():
    html = '<a href="doc/eb/sbe24.pdf">24- Department of School Education and Literacy</a>'
    row, = departments("https://www.indiabudget.gov.in/", html, "2021-22")
    assert row["sector"] == "education"
    assert row["url"].endswith("sbe24.pdf")


def test_parliament_paths():
    for r in seeds():
        check_url(r["url"])
    with pytest.raises(ValueError):
        check_url("https://sansad.in/getFile/other.pdf")


def test_aggregate_not_state():
    row = next(r for r in seeds() if "AU1504" in r["url"])
    row.update(status="stored", sha256="1af55a7ee6188d9f3b910d24c1e3428d4bcf3e4f7bc86d7ae75fc8486565fad6")
    links = list(pilot_links([row]))
    assert len(links) == 4
    assert not any("kerala" in r["id"] for r in links)
    row["sha256"] = "0" * 64
    assert not list(pilot_links([row]))

import json

import pymupdf
import pytest
from PIL import Image

from scraper import recovery as r


@pytest.mark.parametrize("angle", [0,90,180,270])
def test_inverse_box(angle):
    im = Image.new("L",(80,120))
    box = (7,18,32,66)
    im.paste(255,box)
    assert r.original_box(r.rotate(im,angle).getbbox(),80,120,angle) == box


def test_pdf_direction():
    with pymupdf.open() as doc:
        page = doc.new_page()
        for x in range(50,250,40):
            page.insert_text((x,300),"Finance accounts",rotate=90)
        assert r.orientation(page,None,None)[0] == 90
        page.set_rotation(90)
        assert r.orientation(page,None,None)[0] == 0


def test_scope_and_sampling():
    def page(h,n,issue):
        return dict(key=f"{h}-{n}",scope="ap",family="budget_estimates",issue=issue)
    test = "a"*64
    dev = "b"*64
    fixtures = [dict(sha256=test,split="test",id=test+"-10",task="financial_check"),
                dict(sha256=dev,split="dev",id=dev+"-10",task="financial_check")]
    jobs = list(r.select([page(test,11,"encoding_review"),page(dev,10,"unflagged"),
                          page(dev,12,"encoding_review"),page(dev,15,"blank_candidate"),
                          page(dev,16,"blank_candidate")],fixtures))
    assert [j["reason"] for j in jobs] == [
        "held_out","financial_check","budget_detail","triage_sample","deferred"]
    assert sum(j["selected"] for j in jobs)==3


def test_number_conflict():
    assert r.compare("75%","7.5%") == "disagreement"
    assert r.compare("2,12.32","2,12.32)") == "unreadable_or_punctuation"
    assert r.compare("-5.3","5.3") == "disagreement"
    assert r.compare("7.5%","7.5%") == "agreement_unverified"
    word = dict(box=(0,0,20,15),text="75%")
    assert list(r.numeric_windows([word],100,100))[0][1] == (0,0,27,20)


def test_cache_rejects_drift(tmp_path):
    path = tmp_path/"sample.json"
    result = dict(key="sample",version=1,approved=False)
    item = dict(payload=result,checksum=r.checksum(result))
    path.write_text(json.dumps(item))
    assert r.read_result(path,1) == result
    with pytest.raises(ValueError):
        r.read_result(path,2)
    result["approved"] = True
    path.write_text(json.dumps(item))
    with pytest.raises(ValueError):
        r.read_result(path,1)


def test_native_geometry():
    with pymupdf.open() as doc:
        page = doc.new_page(width=200,height=300)
        page.insert_text((40,150),"2,12.32")
        s,x,y = next(r.native_numbers(page,200,300))
        page.set_rotation(90)
        assert s == "2,12.32"
        _,u,v = next(r.native_numbers(page,300,200))
        assert (u,v) == pytest.approx((300-y,x))

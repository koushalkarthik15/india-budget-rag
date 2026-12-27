import pytest
from PIL import Image, ImageDraw

from scraper.acceptance import select, validate


def test_border_requires_visual_and_numeric_support():
    image = Image.new("RGB",(80,80),"white")
    c = dict(whole="12.34)", unscaled="12.34|", enlarged="12.34",
             native=["12.34"],original_box=[15,25,65,55])
    assert not select(c,image)
    ImageDraw.Draw(image).line((59,0,59,79),fill="black")
    assert select(c,image)=="12.34"
    for change in (dict(whole="-12.34"),dict(unscaled="12.35"),dict(native=[]),
                   dict(whole="(12.34)"),dict(whole="12.34%"),dict(native=["12.35"])):
        assert not select(c | change,image)


def test_review_required():
    im = Image.new("RGB",(100,100))
    row = dict(boundaries="1 20 40 70 90",top="10",bottom="20",reviewer="R",
               row="total",unit="lakhs",periods="a;b;c;d",a="1",b="2",c="3",d="4")
    assert validate(row,im)[1:] == (10,20)
    for patch in (dict(reviewer=""),dict(periods="a"),dict(d=""),
                  dict(boundaries="1 20 40 40 90"),dict(bottom="120")):
        with pytest.raises(ValueError):
            validate(row | patch,im)

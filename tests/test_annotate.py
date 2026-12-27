import json
import tkinter as tk
from types import SimpleNamespace

import pytest
from PIL import Image

from scraper.annotate import App, Packet, move, original, p, rectangle
from scraper.suggestions import propose
from PIL import ImageDraw


def test_suggestions():
    image = Image.new("RGB",(1000,500),"white")
    for x in range(500,1000,100):
        ImageDraw.Draw(image).line((x,0,x,499),fill="black")
    text = "Rupees in Lakhs Accounts Budget Revised 2019-20 2020-21 2020-21 2021-22"
    words = [(240,50,"Total",16),(240,90,"511 Vehicles",16)]
    words += [(x,y,"1,20.00",16) for x in range(550,950,100) for y in (50,90)]
    blind = propose(image,words,text,14)
    assert blind["row"]=="511 Vehicles" and blind["boundaries"]=="500 600 700 800 900"
    assert blind["unit"].endswith("p14") and blind["periods"].endswith("BE 2021-22")
    assert not set("abcd").intersection(blind)
    assert propose(image,words,text,14,True)["d"]=="1,20.00"
    assert "row" not in propose(image,words[:-1],text,14)
    assert not propose(Image.new("L",(100,100),255),words,"",14)


def test_mode_isolation(packet):
    packet.rows[0]["row"]="prior draft"
    packet.save()
    assisted = Packet(packet.root,"assisted")
    assert not assisted.rows[0]["row"]
    for row in assisted.rows:
        row.update(row="511",unit="Lakhs",periods="a;b;c;d",reviewer="R",
                   top="20",bottom="60",boundaries="10 50 90 130 170",
                   a="1.00",b="2.00",c="3.00",d="4.00")
    assisted.done=set(range(12))
    assisted.save()
    assisted.export()
    result = p.read(assisted.csv)[0]
    assert result["assisted_a"]=="1.00" and "a" not in result
    assert not packet.csv.exists()
    assert Packet(packet.root).rows[0]["row"]=="prior draft"


@pytest.fixture
def packet(tmp_path):
    rows = []
    for i in range(12):
        path = tmp_path/f"{i}.png"
        Image.new("RGB",(1200,1500),"white").save(path)
        rows.append(dict(key=str(i),scope="test",sha=p.digest(path),row="",unit="",periods="",
                         boundaries="",top="",bottom="",a="",b="",c="",d="",reviewer=""))
    p.save(tmp_path/"template.csv",rows)
    (tmp_path/"manifest.json").write_text(json.dumps(dict(rows=rows)))
    return Packet(tmp_path)


def test_transform():
    assert original(150,250,(600,1000),(300,500)) == (300,500)
    assert original(-10,800,(600,1000),(300,500)) == (0,1000)
    box = rectangle((500,250),(100,200))
    assert box == [100,200,300,400,500,200,250]
    assert move(box,2,999,0,(600,1000))[2]==399
    assert move(box,5,0,999,(600,1000))[5]==249
    with pytest.raises(ValueError):
        rectangle((1,1),(1,2))


def test_export_guards(packet):
    with pytest.raises(ValueError):
        packet.export()
    assert not packet.csv.exists()
    (packet.root/"locked.json").write_text("[]")
    with pytest.raises(ValueError):
        packet.save()
    with pytest.raises(ValueError):
        Packet(packet.root)


def test_image_drift(packet):
    (packet.root/"0.png").write_bytes(b"bad")
    with pytest.raises(ValueError):
        packet.image(0)


def test_hidden_ui(packet, monkeypatch):
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(str(exc))
    root.withdraw()
    try:
        app = App(root,packet)
        app.canvas.configure(width=600,height=500)
        app.scale = .5
        app.zoom(1)
        app.canvas.xview_moveto(0)
        app.canvas.yview_moveto(0)
        app.press(SimpleNamespace(x=50,y=100))
        app.release(SimpleNamespace(x=250,y=125))
        assert app.box == [100,200,300,400,500,200,250]
        app.press(SimpleNamespace(x=150,y=112))
        app.release(SimpleNamespace(x=155,y=112))
        assert app.box[2]==310
        for k,v in dict(row="511, Vehicles",unit="Lakhs p14",periods="A;B;C;D",
                        reviewer="KR",a="0.29",b="0.71",c="0.71",d="1,20.00").items():
            app.fields[k].var.set(v)
        saved = Packet(packet.root)
        assert saved.rows[0]["d"]=="1,20.00"
        assert saved.rows[0]["boundaries"]=="100 200 310 400 500"
        app.confirm()
        assert packet.index==1 and packet.done=={0}
        app.go(-1)
        app.fields["a"].var.set("0.30")
        assert not packet.done
        for row in packet.rows[1:]:
            row.update({k:v for k,v in packet.rows[0].items() if k not in ("scope","key","sha")})
        packet.done = set(range(12))
        packet.export()
        assert p.read(packet.csv)==packet.rows
        app.scale = .5
        app.zoom(1)
        app.canvas.xview_moveto(0)
        app.canvas.yview_moveto(0)
        app.press(SimpleNamespace(x=40,y=200))
        app.release(SimpleNamespace(x=230,y=235))
        assert not app.row["a"] and not app.row["row"]
        monkeypatch.setattr("scraper.annotate.suggest",lambda key,im,assisted:
                            dict(row="511",top="100",bottom="150",boundaries="10 40 70 100 130",
                                 a="2.00" if assisted else ""))
        app.packet=Packet(packet.root,"assisted",automatic=True)
        app.load()
        assert app.fields["a"].get()=="2.00" and app.box[-1]==150
    finally:
        root.destroy()

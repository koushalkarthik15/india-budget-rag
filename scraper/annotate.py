"""Offline blind or assisted review of the frozen financial packet."""
import argparse
import csv
import json
import re
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

from .acceptance import OUT, p, r, require, validate
from .suggestions import suggest

FIELDS = ("row", "unit", "periods", "a", "b", "c", "d", "reviewer")
NUMBER = re.compile(r"(?:[-+−]?[0-9]+(?:,[0-9]+)*(?:\.[0-9]+)?|\([0-9]+(?:,[0-9]+)*(?:\.[0-9]+)?\))")


def rectangle(start, end):
    left, right = sorted((start[0], end[0]))
    top, bottom = sorted((start[1], end[1]))
    require(right-left >= 16 and bottom-top >= 4, "Drag around all four amounts.")
    return [round(left+i*(right-left)/4) for i in range(5)] + [top, bottom]


def move(box, index, x, y, size):
    result = box.copy()
    if index < 5:
        lo = box[index-1]+1 if index else 0
        hi = box[index+1]-1 if index < 4 else size[0]
        result[index] = max(lo, min(hi, x))
    elif index == 5:
        result[5] = max(0, min(box[6]-1, y))
    else:
        result[6] = min(size[1], max(box[5]+1, y))
    return result


def original(x, y, size, display):
    return tuple(max(0, min(n, round(v*n/d))) for v,n,d in zip((x,y),size,display))


def check(row, image):
    require(row["boundaries"] and row["top"] and row["bottom"], "Select the row first.")
    validate(row, image)
    require(all(NUMBER.fullmatch(row[k]) for k in "abcd"),
            "Enter four printed amounts without spaces. Do not substitute zero for missing values.")


class Packet:
    def __init__(self, root, mode="blind", automatic=False):
        require(mode in ("blind","assisted"), "Unknown mode")
        self.mode, self.automatic = mode, automatic
        self.assisted = mode=="assisted"
        self.root = root
        self.unlocked()
        self.base = json.loads((root/"manifest.json").read_text())["rows"]
        require(len(self.base)==12 and self.base == p.read(root/"template.csv"), "Packet mismatch")
        self.draft = root/("assisted-annotations.json" if self.assisted else "annotations.json")
        self.csv = root/("assisted.csv" if self.assisted else "reviewed.csv")
        self.index = 0
        self.done = set()
        if self.draft.exists():
            state = json.loads(self.draft.read_text(encoding="utf8"))
            self.rows = state["rows"]
            self.index = state["index"]
            self.done = set(state["done"])
        else:
            self.rows = p.read(self.csv) if self.csv.exists() and not self.assisted else [dict(j) for j in self.base]
        require(0 <= self.index < 12 and self.done <= set(range(12)), "Invalid progress")
        for i, (ref, row) in enumerate(zip(self.base,self.rows,strict=True)):
            require(set(ref)==set(row) and all(ref[k]==row[k] for k in ("key","scope","sha")),
                    "Review does not match packet")
            if i in self.done:
                with self.image(i) as im:
                    check(row, im)

    def unlocked(self):
        require(not (self.root/"locked.json").exists(), "Challenge already locked. Editing is disabled.")

    def image(self, i):
        row = self.base[i]
        path = self.root/(row["key"]+".png")
        require(p.digest(path)==row["sha"], "Source image changed")
        with Image.open(path) as im:
            return im.convert("RGB")

    def save(self):
        self.unlocked()
        tmp = self.draft.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(rows=self.rows, index=self.index, done=sorted(self.done)),
                                  ensure_ascii=False), encoding="utf8")
        tmp.replace(self.draft)

    def export(self):
        self.unlocked()
        require(self.done==set(range(12)), "Confirm all 12 pages before export.")
        for i, row in enumerate(self.rows):
            with self.image(i) as im:
                check(row, im)
        tmp = self.csv.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8-sig", newline="") as stream:
            fields = list(self.base[0])
            if self.assisted:
                fields = ["assisted_"+k if k in ("a","b","c","d") else k for k in fields]
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            exported = [dict(zip(fields,(row[k] for k in self.base[0]))) for row in self.rows]
            writer.writerows(exported)
        require(p.read(tmp)==exported, "CSV round-trip failed")
        self.unlocked()
        tmp.replace(self.csv)


class App:
    def __init__(self, window, packet):
        self.win, self.packet = window, packet
        self.loading = True
        self.drag = None
        self.box = []
        window.title(f"Budget evidence | {packet.mode.title()} review")
        window.geometry(f"{min(1400,window.winfo_screenwidth()-60)}x{min(880,window.winfo_screenheight()-100)}")
        window.protocol("WM_DELETE_WINDOW", self.close)
        style = ttk.Style()
        style.configure("Title.TLabel",font=("Segoe UI",12,"bold"),foreground="#105954")
        bar = ttk.Frame(window,padding=8)
        bar.pack(fill="x")
        self.title = ttk.Label(bar,style="Title.TLabel")
        self.title.pack(side="left")
        for text,command in [("Previous",lambda:self.go(-1)),("Next",lambda:self.go(1)),
                             ("Fit width",lambda:self.zoom(0)),("-",lambda:self.zoom(.8)),
                             ("+",lambda:self.zoom(1.25)),("New row",self.clear)]:
            ttk.Button(bar,text=text,width=max(3,len(text)+2),command=command).pack(side="left",padx=2)
        self.status = ttk.Label(window,padding=6)
        self.status.pack(side="bottom",fill="x")
        panel = tk.Canvas(window,highlightthickness=0)
        rail = ttk.Scrollbar(window,orient="vertical",command=panel.yview)
        rail.pack(side="right",fill="y")
        panel.configure(yscrollcommand=rail.set)
        panel.pack(side="right",fill="y")
        side = ttk.Frame(panel,padding=10)
        panel.create_window(0,0,window=side,anchor="nw")
        side.bind("<Configure>",lambda e:panel.configure(
            width=e.width,scrollregion=panel.bbox("all")))
        ttk.Label(side,text=packet.mode.upper()+"   /   Verify suggestions",style="Title.TLabel").pack(anchor="w")
        ttk.Button(side,text="Suggest row and metadata",command=self.propose).pack(fill="x")
        self.hint = ttk.Label(side,wraplength=330,foreground="#89411e")
        self.hint.pack(anchor="w")
        ttk.Label(side,wraplength=335,text="Drag around the four amounts only. Adjust any teal line. "
                  "Check each crop below against the original.").pack(anchor="w")
        self.source = ttk.Label(side)
        self.source.pack(anchor="w",pady=4)
        self.previews = []
        self.fields = {}
        for k, label in [("row","Row code and name"),("unit","Unit and page citation"),
                         ("periods","Periods left to right (separate with ;)"),
                         ("reviewer","Reviewer initials")]:
            ttk.Label(side,text=label).pack(anchor="w")
            entry = ttk.Entry(side,width=42)
            entry.pack(fill="x",pady=(0,3))
            self.fields[k] = entry
        ttk.Label(side,text="2   Transcribe exactly",style="Title.TLabel").pack(anchor="w")
        for k in "abcd":
            line = ttk.Frame(side)
            line.pack(fill="x",pady=2)
            ttk.Label(line,text=k.upper()).pack(side="left")
            preview = tk.Label(line,bg="white")
            preview.pack(side="left",padx=4)
            self.previews.append(preview)
            entry = ttk.Entry(line,width=14)
            entry.pack(side="right",fill="x",expand=True)
            self.fields[k] = entry
        for key,entry in self.fields.items():
            var = tk.StringVar()
            entry.configure(textvariable=var)
            entry.var = var
            var.trace_add("write", self.edit)
        ttk.Button(side,text="Confirm and continue",command=self.confirm).pack(fill="x",pady=5)
        ttk.Button(side,text="Export "+packet.csv.name,command=self.export).pack(fill="x")
        pane = ttk.Frame(window)
        pane.pack(fill="both",expand=True)
        self.canvas = c = tk.Canvas(pane,bg="#27383e",highlightthickness=0)
        for orient, method, pos in [("vertical",c.yview,"right"),("horizontal",c.xview,"bottom")]:
            scroll = ttk.Scrollbar(pane,orient=orient,command=method)
            scroll.pack(side=pos,fill="y" if pos=="right" else "x")
            c.configure(**{("yscrollcommand" if pos=="right" else "xscrollcommand"):scroll.set})
        c.pack(fill="both",expand=True)
        c.bind("<MouseWheel>",lambda e:c.yview_scroll(-int(e.delta/120),"units"))
        c.bind("<Button-1>",self.press)
        c.bind("<B1-Motion>",self.motion)
        c.bind("<ButtonRelease-1>",self.release)
        window.update_idletasks()
        self.load()

    def load(self):
        self.loading = True
        i = self.packet.index
        self.im = self.packet.image(i)
        self.row = self.packet.rows[i]
        self.hint.configure(text="Review all entries against the printed page.")
        if self.packet.automatic and not any(self.row[k] for k in (*FIELDS[:-1],"boundaries")):
            self.apply_suggestion()
        self.populate()

    def apply_suggestion(self):
        try:
            data = suggest(self.row["key"],self.im,self.packet.assisted)
        except (ValueError,OSError,RuntimeError,KeyError) as exc:
            self.hint.configure(text=f"Manual review needed: {exc}")
            return
        if "boundaries" in data:
            for k in "abcd":
                self.row[k] = ""
            self.hint.configure(text="Verify the first eligible row, printed units and years.")
        else:
            self.hint.configure(text="No complete row detected. Inspect manually; skip if none qualifies.")
        self.row.update(data)
        self.packet.done.discard(self.packet.index)

    def propose(self):
        if not messagebox.askyesno("Refresh suggestions","Replace proposed fields and reset amounts if a row is found?"):
            return
        self.loading = True
        self.apply_suggestion()
        self.populate()

    def populate(self):
        i = self.packet.index
        self.source.configure(text=self.row["key"][:10]+"  /  physical page 14")
        for k,entry in self.fields.items():
            entry.var.set(self.row[k])
        self.box = ([*map(int,self.row["boundaries"].split()),int(self.row["top"]),int(self.row["bottom"])]
                    if self.row["boundaries"] else [])
        self.loading = False
        self.zoom(0)
        self.canvas.yview_moveto(max(0,self.box[5]/self.im.height-.2) if self.box else 0)
        self.save()

    def save(self):
        self.packet.save()
        i = self.packet.index
        self.title.configure(text=f'{i+1}/12   {self.row["scope"].replace("_"," ").title()}   ')
        state = "Confirmed" if i in self.packet.done else "Draft"
        self.status.configure(text=f"{state} saved   |   {len(self.packet.done)}/12 confirmed   |   "
                              f"X: {self.row['boundaries']}   Y: {self.row['top']} - {self.row['bottom']}")

    def edit(self,*_):
        if self.loading:
            return
        self.packet.done.discard(self.packet.index)
        self.row.update({k:e.var.get() for k,e in self.fields.items()})
        self.row.update(boundaries=" ".join(map(str,self.box[:5])),
                        top=str(self.box[5]) if self.box else "", bottom=str(self.box[6]) if self.box else "")
        self.save()

    def zoom(self,factor):
        c = self.canvas
        focus = [(a+b)/2 for a,b in (c.xview(),c.yview())]
        self.scale = (max(.15,min(2,self.scale*factor)) if factor else
                      max(100,c.winfo_width()-2)/self.im.width)
        self.display = tuple(max(1,round(n*self.scale)) for n in self.im.size)
        self.photo = ImageTk.PhotoImage(self.im.resize(self.display,Image.Resampling.LANCZOS))
        c.delete("all")
        c.create_image(0,0,image=self.photo,anchor="nw")
        c.configure(scrollregion=(0,0,*self.display))
        c.xview_moveto(focus[0]-c.winfo_width()/2/self.display[0] if factor else 0)
        c.yview_moveto(focus[1]-c.winfo_height()/2/self.display[1])
        self.draw()

    def draw(self):
        self.canvas.delete("grid")
        for i, widget in enumerate(self.previews):
            tile = Image.new("RGB",(158,34),"white")
            if self.box:
                crop = self.im.crop((self.box[i],self.box[5],self.box[i+1],self.box[6]))
                crop.thumbnail(tile.size)
                tile.paste(crop,((158-crop.width)//2,(34-crop.height)//2))
            widget.photo = ImageTk.PhotoImage(tile)
            widget.configure(image=widget.photo)
        if self.box:
            x = [v*self.display[0]/self.im.width for v in self.box[:5]]
            t,b = [v*self.display[1]/self.im.height for v in self.box[5:]]
            for coords in [(v,t-12,v,b+12) for v in x]+[(x[0],v,x[-1],v) for v in (t,b)]:
                self.canvas.create_line(*coords,fill="#009d91",width=2,tags="grid")

    def point(self,e):
        return original(self.canvas.canvasx(e.x),self.canvas.canvasy(e.y),self.im.size,self.display)

    def press(self,e):
        self.start = x,y = self.point(e)
        self.drag = -1
        if self.box:
            distances = [abs(x-v) if self.box[5]-30<=y<=self.box[6]+30 else float("inf")
                         for v in self.box[:5]]
            distances += [abs(y-v) if self.box[0]<=x<=self.box[4] else float("inf")
                          for v in self.box[5:]]
            if min(distances)*self.scale<=8:
                self.drag = distances.index(min(distances))

    def motion(self,e):
        if self.drag is None:
            return
        point = self.point(e)
        if self.drag == -1:
            try:
                self.box = rectangle(self.start,point)
            except ValueError:
                return
        else:
            self.box = move(self.box,self.drag,*point,self.im.size)
        self.draw()

    def release(self,e):
        if self.drag is not None:
            previous = self.row["boundaries"], self.row["top"], self.row["bottom"]
            self.motion(e)
            redraw = self.drag == -1
            self.drag = None
            if self.box and previous != (" ".join(map(str,self.box[:5])),str(self.box[5]),str(self.box[6])):
                if redraw and previous[0]:
                    self.loading = True
                    for k in ("row","a","b","c","d"):
                        self.fields[k].var.set("")
                    self.loading = False
                self.edit()

    def clear(self):
        self.box = []
        self.loading = True
        for k in ("row","a","b","c","d"):
            self.fields[k].var.set("")
        self.loading = False
        self.draw()
        self.edit()

    def go(self,offset):
        self.packet.index = max(0,min(11,self.packet.index+offset))
        self.load()

    def confirm(self):
        try:
            check(self.row,self.im)
        except ValueError as exc:
            messagebox.showwarning("Incomplete row",str(exc))
            return
        self.packet.done.add(self.packet.index)
        self.save()
        for step in range(1,13):
            i = (self.packet.index+step)%12
            if i not in self.packet.done:
                self.packet.index = i
                self.load()
                return
        messagebox.showinfo("Review complete","All 12 confirmed. Export reviewed.csv when ready.")

    def export(self):
        if self.packet.csv.exists() and not messagebox.askyesno("Replace CSV",f"Replace existing {self.packet.csv.name}?"):
            return
        try:
            self.packet.export()
        except (ValueError,OSError) as exc:
            messagebox.showerror("Export blocked",str(exc))
            return
        messagebox.showinfo("Export complete",str(self.packet.csv.resolve()))

    def close(self):
        self.save()
        self.win.destroy()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode",choices=("blind","assisted"),default="blind")
    args = parser.parse_args()
    window = tk.Tk()
    window.withdraw()
    window.report_callback_exception = lambda kind, exc, tb: messagebox.showerror(
        "Review error", f"{exc}\nCheck the last saved draft before continuing.", parent=window)
    try:
        with r.FileLock(str(p.ROOT/"writer.lock"), timeout=0):
            packet = Packet(OUT,args.mode,automatic=True)
            if packet.assisted and not messagebox.askyesno("Assisted review",
                    "This reveals native amounts. Do not use these pages for a blind review by the same person. Continue?",
                    parent=window):
                window.destroy()
                return
            window.deiconify()
            app = App(window,packet)
            window.mainloop()
    except (OSError,ValueError,TimeoutError) as exc:
        messagebox.showerror("Review unavailable",str(exc),parent=window)
        window.destroy()


if __name__ == "__main__":
    main()

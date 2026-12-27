"""Reconcile archive review outputs offline. No reprocessing or evidence promotion."""
import json
from collections import Counter, defaultdict

from .readiness import DIR, OUT, POLICY, read, save, signals, single_writer

ACTIONS = {
    "ocr_review": "Check visual content; OCR relevant pages and validate table headers",
    "legacy_text_review": "Read-only DOC conversion; compare tables to original",
    "legacy_formula_review": "Inspect XLS formulas and cached values before numeric use",
    "uncached": "Check shared formula references and blank string results",
    "macro_review": "Static review only; keep VBA disabled",
    "image_review": "Transcribe letter date and provenance; not outcome evidence",
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def reconcile():
    rows = read(DIR / "full.csv")
    registry = read(DIR / "registry.csv")
    receipts = {r["url"]: r for r in read(OUT / "receipts.csv")}
    check(len(receipts) == 51 and set(receipts) == {r["url"] for r in rows}, "Source mismatch")
    fields = list(registry[0])
    def inventory(records):
        return Counter(tuple(r[k] for k in fields) for r in records)
    check(inventory(rows) == inventory(registry), "Registry mismatch")
    counts = Counter(r["sha256"] for r in rows)
    groups = defaultdict(list)
    reviews = {}
    leads = []
    for r in rows:
        h = r["sha256"]
        src = receipts[r["url"]]
        check(src["status"] == "stored" and src["sha256"] == r["root"]
              and src["scope"] == r["scope"] and counts[h] == int(r["copies"]), h)
        groups[r["scope"]].append(r)
        if r["status"] == "excluded":
            check(r["member"].split("/")[-1].startswith("~$") and int(r["size"]) < 512, h)
            continue
        cached = json.loads((DIR / POLICY / (h + r["ext"] + ".json")).read_text())
        sample = cached.pop("sample")
        reason = cached["flags"]
        check(cached == json.loads(r["details"]) and signals(sample) == r["text_signals"]
              and r["status"] == ("review" if reason else "screened"), h)
        if reason:
            item = reviews.setdefault(h, dict(scope=r["scope"], sha256=h, reason=reason,
                pages=cached.get("pages", ""), action=ACTIONS[reason], member=r["member"], sources=[]))
            item["sources"].append(r["url"])
        if "deliverable" in r["member"].lower():
            leads.append(r)
    for item in reviews.values():
        item["sources"] = " | ".join(item["sources"])
    summary = []
    for scope, group in groups.items():
        active = [r for r in group if r["status"] != "excluded"]
        summary.append(dict(scope=scope, sources=len({r["url"] for r in group}),
            candidates=len(active), distinct=len({r["sha256"] for r in active}),
            **{k: sum(r["status"] == k for r in group) for k in ("screened","review","excluded")},
            **{k: sum(k in r["text_signals"] for r in active)
               for k in ("health","finance","target","performance")},
            both=sum(all(k in r["text_signals"] for k in ("target","performance")) for r in active),
            no_signal=sum(not r["text_signals"] for r in active)))
    save(DIR / "state-summary.csv", summary)
    save(DIR / "review-queue.csv", list(reviews.values()))
    save(DIR / "deliverables.csv", leads)
    print(len(rows), len(counts), len(reviews), len(leads))
    print(sum(i["pages"] or 0 for i in reviews.values()), "pages in review PDFs")
    for r in summary:
        print(r["scope"], r["both"], r["no_signal"])


if __name__ == "__main__":
    with single_writer():
        reconcile()

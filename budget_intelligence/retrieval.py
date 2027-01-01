"""English lexical candidates for review, never authority for amounts or delivery."""
import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from rank_bm25 import BM25Okapi

CORPUS = Path("data/phase5/corpus-v1")
CONTRACT = Path("docs/narrative-corpus")
STOP = set("a an the to of on in at and was were did does do what where when who why "
           "which how for is it its about by from with as ap ts telangana andhra pradesh fy".split())


def verified_text(path, digest):
    data = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Frozen input mismatch: {path}")
    return data.decode("utf-8-sig")


def normalize(text):
    return unicodedata.normalize("NFKC", text).casefold().replace("bhima", "bima")


def lookup_text(question):
    """Normalize request framing and supported units, preserving unknown qualifiers."""
    text = normalize(question).strip().replace("\u2019", "'")
    text = re.sub(r"^(?:i(?:'m| am) (?:after|looking for|seeking)|i'd like) (?:the )?", "", text)
    text = re.sub(r"\b(andhra pradesh|ap|telangana|ts|tg)'s\b", r"\1", text)
    text = re.sub(r"\bhealth and family welfare\b", "health", text)
    text = re.sub(r"\b(revised|budget) (health|education|agriculture) estimates?\b",
                  r"\2 \1 estimate", text)
    # Yield is stored in kg/ha. Leave other units visible to scope validation.
    text = re.sub(r"\b(?:kg|kilograms?) of rice per hectare\b", "rice yield", text)
    return re.sub(r"\brice(?: yield)? per hectare\b", "rice yield", text)


def policy_text(text):
    """Distinguish assistance with tuition from a question about its cost."""
    return re.sub(r"\b(?:help|support|assistance) (?:with|for) tuition (?:costs?|fees?)\b",
                  "fee support", text)


def asks_for_delivery(question):
    """Distinguish a request for evidence of delivery from stated intent."""
    text = normalize(question)
    if re.search(r"\b(actually|already|received|delivered|implemented|distributed|opened)\b", text):
        return True
    return bool(re.search(r"\b(did|does|do)\b[^?!.]*?\b(provide|receive|deliver|distribute|"
                          r"implement|open|introduce|supply|build|launch)\b", text)
                and not re.search(r"\b(plan|propose|intend|aim|want|promise|describe|suggest)\b", text))


def tokens(text):
    words = re.findall(r"[a-z]+|\d+", normalize(text))
    # Collapse regular English plurals without stripping acronyms like TIMS.
    return [t[:-1] if len(t) >= 5 and t.endswith("s") and not t.endswith(("ss", "us", "is", "ies"))
            else t for t in words if t not in STOP]


@dataclass(frozen=True)
class Plan:
    route: str
    state: str = ""
    sector: str = ""
    year: str = ""
    kind: str = ""
    basis: str = "fy"


STATES = {"AP": r"ap|andhra pradesh", "TS": r"ts|tg|telangana"}
SECTORS = {
    "education": r"education|schools?|students?|dropout|pm[ -](?:shri|poshan)",
    "health": r"health|hospitals?|medical|imr|infant mortality|nhm|tims|maternal",
    "agriculture": r"agriculture|agri|farm\w*|seeds?|e-crop|rythu|rice yield",
}


def entity(text, patterns):
    hits = [key for key, pattern in patterns.items() if re.search(rf"\b(?:{pattern})\b", text)]
    return hits[0] if len(hits) == 1 else ""


PUBLICATION = re.compile(r"\b(?:socio[ -]economic )?(outlook|survey)\b")


DESCRIPTION_SECTORS = {
    "education": SECTORS["education"] + r"|scholarships?|vocational|icds|dropouts?",
    "health": SECTORS["health"] + r"|newborn|midwifery|kcr kit|amma vodi|laqshya|child death",
    "agriculture": SECTORS["agriculture"] + r"|crop|irrigation|fertilisers?|mechanisation",
}


def description_sector(text):
    return entity(text, DESCRIPTION_SECTORS)


def temporal_request(text):
    """A subordinate 'when' with a participle can describe a process, not a date."""
    if (re.match(r"^(?:what|which|how)\b", text)
            and not re.search(r"\b(start\w*|began|ended|launch\w*|date\w*|occur\w*)\b", text)):
        text = re.sub(r"\bwhen (?=[a-z]+ing\b)", "while ", text)
    return bool(re.search(r"\bwhen\b", text))


def discovery_allowed(text):
    """Shared exclusions for local and model-assisted cross-edition search."""
    text = policy_text(text)
    return not (PUBLICATION.search(text) or asks_for_delivery(text) or temporal_request(text) or re.search(
        r"\d|[₹%]|\b(did|why|actuals?|budget|spend\w*|spent|cost\w*|amount|"
        r"how much|how many|impact|effective\w*|caus\w*|achiev\w*|"
        r"introduced|launched|latest|current\w*|now|today|targets?|districts?|"
        r"fiscal|fy|years?|audit|listing|expenditure|allocat\w*|funding|"
        r"proved|worked|working|results?|outcomes?|success\w*|reduced|improved|"
        r"last|previous|past|recent\w*|earlier|since|before|after|yesterday|monthly|"
        r"quarter\w*|period|paid|payouts?|price|earnings?|revenue|how often|how high|"
        r"how low|total|percentage|statistics|number of|trend\w*|compare)\b", text))


def discovery_plan(question):
    """Only undated requests for descriptions may search across sources."""
    text = policy_text(normalize(question))
    if not discovery_allowed(text):
        return None
    if not re.search(r"\b(initiatives?|programmes?|schemes?|policies|measures?|"
                     r"addressing|doing|describ\w*|tell me about|objectives?|"
                     r"review(?:ing)?|purpose|intends?|propos(?:e|es|ing)|approach|"
                     r"which (?:department|agency)|responsible for|fee support)\b", text):
        return None
    state = entity(text, STATES)
    sector = entity(text, {
        **DESCRIPTION_SECTORS,
        "education": DESCRIPTION_SECTORS["education"] + r"|dropping out|fee support",
        "health": DESCRIPTION_SECTORS["health"] + r"|clinic|pregnan\w*|childbirth|maternity|"
                  r"delivery rooms?|child fatalities|deaths? among children",
        "agriculture": DESCRIPTION_SECTORS["agriculture"] + r"|crops|agricultural|growers?",
    })
    if state and sector:
        return Plan("retrieve", state, sector, kind="description", basis="discovery")
    return None


def publication_plan(question):
    text = normalize(question)
    families = PUBLICATION.findall(text)
    if not families:
        return None
    years = re.findall(r"\b20\d\d(?:[-\u2013/]\d{2,4})?\b", text)
    if (len(families) != 1 or len(years) != 1 or asks_for_delivery(text) or re.search(
            r"\b(fy|fiscal|financial year|budget|actuals?|spend|spending|spent|cost|expenditure|"
            r"how much|how many|amount|crore|lakh|rupees|paid|"
            r"allocation|achiev\w*|caus\w*|impact|targets?|delivered|implemented|opened)\b", text)):
        return Plan("abstain")
    family = families[0]
    title = PUBLICATION.search(text)
    if not (text[:title.start()].rstrip().endswith(years[0])
            or text[title.end():].lstrip().startswith(years[0])):
        return Plan("abstain")
    year = years[0].replace("\u2013", "-").replace("/", "-")
    state = entity(text, STATES)
    allowed = {"outlook": ("TS", {"2022", "2023"}),
               "survey": ("AP", {"2021-22", "2022-23", "2023-24"})}
    if state != allowed[family][0] or year not in allowed[family][1]:
        return Plan("abstain")
    sector = description_sector(text)
    return Plan("retrieve", state, sector, year, "description", family) if sector else Plan("abstain")


def plan(question):
    publication = publication_plan(question) or discovery_plan(question)
    if publication:
        return publication
    text = lookup_text(question)
    if re.search(r"\b(caus\w*|achiev\w*|targets?|opened|delivered|implemented|impact)\b", text):
        return Plan("abstain")
    state, sector = entity(text, STATES), entity(text, SECTORS)
    years = re.findall(r"\b20\d\d(?:[-–/]\d{2,4})?\b", text)
    if not state or not sector or len(years) != 1:
        return Plan("abstain")
    year = years[0].replace("–", "-").replace("/", "-")
    if year not in {"2021-22", "2022-23", "2023-24"}:
        if year in {"2021", "2022", "2023"} and re.search(r"\b(imr|infant mortality)\b", text):
            return Plan("indicator", state, sector, year)
        return Plan("abstain")
    money = r"\b(spend|spent|expenditure|allocation|amount|actuals?|crore|how much(?! rice yield)|budget estimate|revised estimate)\b"
    if re.search(money, text) or re.search(r"\b(BE|RE)\b", question) or re.search(r"\b(be|re) in (fy )?20\d\d", text):
        if re.search(r"\b(rythu|scheme|programme|pm|tims|nhm|kit|labs|subhead|grant)\b", text):
            return Plan("abstain")
        return Plan("sql", state, sector, year)
    if re.search(r"\b(dropout|rice yield)\b", text):
        return Plan("indicator", state, sector, year)
    if re.search(r"\b(list\w*|subhead|demand)\b", text):
        kind = "listing"
    elif re.search(r"\b(audit|surrender|ddo|unspent|decrease|saving|provision)\b", text):
        kind = "audit"
    else:
        kind = "description"
    return Plan("retrieve", state, sector, year, kind)


def eligible(row, scope):
    if scope.route != "retrieve":
        return False
    if (row["state"], row["sector"]) != (scope.state, scope.sector):
        return False
    if scope.basis == "discovery":
        return (not scope.year and scope.kind == "description" and not row["listing_only"]
                and row["role"] in {"policy", "programme"})
    if scope.basis == "fy":
        if row.get("edition") or row["document_fy"] != scope.year:
            return False
    elif (scope.basis not in {"survey", "outlook"} or row.get("family") != scope.basis
          or row.get("edition") != scope.year):
        return False
    if row["listing_only"]:
        return scope.kind == "listing"
    if row["role"] == "audit":
        return scope.kind == "audit"
    return scope.kind == "description" and row["role"] in {"policy", "programme"}


class LexicalIndex:
    @classmethod
    def frozen(cls, lock):
        def rows(name, key):
            text = verified_text(CORPUS / name, lock[key])
            return [json.loads(line) for line in text.splitlines()]

        return cls(rows("retrieval.jsonl", "retrieval_sha256"), rows("passages.jsonl", "sha256"))

    def __init__(self, entries, passages):
        self.rows = {r["alias"]: r for r in passages}
        self.keys = [e["alias"] for e in entries]
        self.texts = tuple(e["text"] for e in entries)
        aliases = [a for e in entries for a in e["citations"]]
        if (len(self.rows) != len(passages) or sorted(aliases) != sorted(self.rows)
                or len(set(self.keys)) != len(entries)):
            raise ValueError("Invalid citation coverage")
        for entry in entries:
            if entry["alias"] not in entry["citations"]:
                raise ValueError("Missing representative")
            for alias in entry["citations"]:
                row = self.rows[alias]
                if (row["canonical_alias"] != entry["alias"] or row["numeric_use"] is not False
                        or row["achievement_use"] is not False or not row["url"] or row["physical_page"] < 1):
                    raise ValueError(f"Invalid narrative citation: {alias}")
        self.model = BM25Okapi([tokens(text) for text in self.texts], k1=1.2, b=0.75)

    def scores(self, question):
        return dict(zip(self.keys, self.model.get_scores(tokens(question)), strict=True))

    def candidates(self, scope, scores=None):
        """Resolve exact passage records. Omit scores for the metadata control."""
        matches = [r for r in self.rows.values() if eligible(r, scope)]
        if scores is None:
            return sorted(matches, key=lambda r: r["alias"])
        return sorted((r for r in matches if scores[r["canonical_alias"]] > 0),
                      key=lambda r: (-scores[r["canonical_alias"]], r["alias"]))

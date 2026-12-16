#!/usr/bin/env python3
"""Earnings reader for trader-analyst. Standard library only.

Pulls a company's reported numbers from SEC's XBRL "company facts" API and
lays out what changed, quarter by quarter: revenue, gross, operating and net
margins, net income, diluted EPS, and growth against the same quarter a year
earlier. It also finds the latest earnings press release (the EX-99 exhibit
of the newest 8-K with item 2.02) and the latest 10-Q or 10-K.

    python3 facts.py AAPL
    python3 facts.py AAPL KO --quarters 8
    python3 facts.py AAPL --json
    python3 facts.py AAPL AXP GOOGL KO BAC --metrics trader/metrics.json

Sources (SEC; a User-Agent with your name and email is required, from
--user-agent, SEC_USER_AGENT or sec_user_agent in trader/config.json):
  https://www.sec.gov/files/company_tickers.json            ticker -> CIK
  https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json
  https://data.sec.gov/submissions/CIK##########.json        filings list
  https://www.sec.gov/Archives/edgar/data/<cik>/<accession>/index.json

How the quarters are built:
  - A quarter is a reported value covering about three months (80 to 100
    days). When a period was reported more than once (a later filing repeats
    it as a comparison), the latest filing wins, so restatements are used.
  - Companies do not file a fourth-quarter 10-Q. The fourth quarter is the
    full year (10-K) minus the three quarters inside it, and it is marked
    "derived". Derived EPS is approximate: share counts change during a year.
  - Revenue is read from the first concept a company uses of:
    RevenueFromContractWithCustomerExcludingAssessedTax, Revenues,
    RevenuesNetOfInterestExpense, SalesRevenueNet and a few more. Banks and
    insurers report revenue differently; margins for them can be blank.

--metrics FILE merges one row per ticker into a JSON file (for notes or a sheet)
(TTM revenue and EPS, margins, growth). Offline: --offline DIR reads
company_tickers.json, companyfacts-CIK##########.json,
submissions-CIK##########.json and <accession>/index.json from DIR.

Numbers only: this tool never says whether a stock is a buy.

India: --market IN reads the NSE's quarterly results list and each quarter's Ind AS XBRL
(offline: nse-results-<SYMBOL>.json and the XBRL files), in rupees crore.
"""

import argparse
import datetime as _dt
import gzip
import http.cookiejar
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK%s.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK%s.json"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/%d/%s/"
PLACEHOLDER = "you@example.com"
UA_HELP = ("SEC requires a User-Agent with your name and email. Set \"sec_user_agent\": "
           "\"Your Name you@example.com\" in trader/config.json (your real name and email), "
           "or export SEC_USER_AGENT, or pass --user-agent.")

CONCEPTS = {
    "revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues",
                "RevenuesNetOfInterestExpense", "RevenueFromContractWithCustomerIncludingAssessedTax",
                "SalesRevenueNet", "SalesRevenueGoodsNet", "SalesRevenueServicesNet"],
    "cost_of_revenue": ["CostOfGoodsAndServicesSold", "CostOfRevenue", "CostOfGoodsSold"],
    "gross_profit": ["GrossProfit"],
    "operating_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss", "ProfitLoss", "NetIncomeLossAvailableToCommonStockholdersBasic"],
    "eps_diluted": ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted"],
}
FLOWS = ("revenue", "cost_of_revenue", "gross_profit", "operating_income", "net_income")


class FactsError(Exception):
    pass


def user_agent(cli=None, config="trader/config.json"):
    ua = (cli or os.environ.get("SEC_USER_AGENT") or "").strip()
    if not ua and config and os.path.isfile(config):
        try:
            with open(config, encoding="utf-8") as fh:
                ua = str(json.load(fh).get("sec_user_agent") or "").strip()
        except (OSError, ValueError):
            ua = ""
    if not ua or "@" not in ua or PLACEHOLDER in ua:
        return None
    return ua


class Fetcher(object):
    def __init__(self, ua=None, offline=None, pause=0.15):
        self.ua, self.offline, self.pause, self._last = ua, offline, pause, 0.0

    def json(self, url, name):
        if self.offline:
            path = os.path.join(self.offline, name)
            if not os.path.isfile(path):
                raise FactsError("offline: no file %s" % path)
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        if not self.ua:
            raise FactsError(UA_HELP)
        gap = time.time() - self._last
        if gap < self.pause:
            time.sleep(self.pause - gap)
        self._last = time.time()
        req = urllib.request.Request(url, headers={"User-Agent": self.ua,
                                                   "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    data = gzip.decompress(data)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise FactsError("SEC has no data at %s (no XBRL filings for this CIK?)" % url)
            raise FactsError("HTTP %s for %s" % (exc.code, url))
        except urllib.error.URLError as exc:
            raise FactsError("could not reach %s: %s" % (url, exc.reason))
        return json.loads(data.decode("utf-8"))


# ---------------------------------------------------------------- facts

def _date(s):
    return _dt.date.fromisoformat(s)


def facts_for(companyfacts, concept, unit_hint=None):
    """Raw facts for one us-gaap concept (USD, or USD/shares for EPS)."""
    node = companyfacts.get("facts", {}).get("us-gaap", {}).get(concept)
    if not node:
        return []
    units = node.get("units", {})
    unit = unit_hint if unit_hint in units else next(iter(units), None)
    return units.get(unit, []) if unit else []


def periods(facts):
    """{(start, end): fact} for duration facts from 10-Q/10-K.

    The value comes from the latest filing (restatements win). The fiscal
    label (fy, fp) comes from the first filing that reported the period: a
    later 10-Q that repeats it as a comparison carries its own fy and fp."""
    latest, first = {}, {}
    for f in facts:
        if "start" not in f or f.get("form", "").split("/")[0] not in ("10-Q", "10-K", "20-F", "40-F"):
            continue
        key = (f["start"], f["end"])
        stamp = (f.get("filed", ""), f.get("accn", ""))
        if key not in latest or stamp > (latest[key].get("filed", ""), latest[key].get("accn", "")):
            latest[key] = f
        if key not in first or stamp < (first[key].get("filed", ""), first[key].get("accn", "")):
            first[key] = f
    out = {}
    for key, f in latest.items():
        g = dict(f)
        g["fy"], g["fp"] = first[key].get("fy"), first[key].get("fp")
        g["first_filed"] = first[key].get("filed")
        out[key] = g
    return out


def quarterly(facts, derive_q4=True):
    """{end: {"value", "start", "end", "derived", "fy", "fp", "form"}} three-month values."""
    per = periods(facts)
    q = {}
    years = []
    for (start, end), f in per.items():
        days = (_date(end) - _date(start)).days
        if 80 <= days <= 100:
            q[end] = {"value": f["val"], "start": start, "end": end, "derived": False,
                      "fy": f.get("fy"), "fp": f.get("fp"), "form": f.get("form"),
                      "filed": f.get("filed")}
        elif 350 <= days <= 380:
            years.append((start, end, f))
    if derive_q4:
        for start, end, f in years:
            if end in q:
                continue
            inside = [v for v in q.values() if v["start"] >= start and v["end"] < end]
            inside.sort(key=lambda v: v["end"])
            if len(inside) != 3:
                continue
            last_q_start = _date(inside[-1]["end"]) + _dt.timedelta(days=1)
            q[end] = {"value": f["val"] - sum(v["value"] for v in inside),
                      "start": last_q_start.isoformat(), "end": end, "derived": True,
                      "fy": f.get("fy"), "fp": "Q4", "form": f.get("form"),
                      "filed": f.get("filed")}
    return q


def series(companyfacts, key, derive_q4=True):
    """Quarterly series for a metric, trying its concepts in order and filling gaps."""
    unit = "USD/shares" if key == "eps_diluted" else "USD"
    merged, used = {}, []
    for concept in CONCEPTS[key]:
        q = quarterly(facts_for(companyfacts, concept, unit), derive_q4)
        if not q:
            continue
        added = False
        for end, v in q.items():
            if end not in merged:
                merged[end] = dict(v, concept=concept)
                added = True
        if added:
            used.append(concept)
    return merged, used


def _yoy_match(series_, end, days=365, slack=10):
    target = _date(end) - _dt.timedelta(days=days)
    best = None
    for e in series_:
        gap = abs((_date(e) - target).days)
        if gap <= slack and (best is None or gap < best[0]):
            best = (gap, e)
    return series_[best[1]] if best else None


def pct(a, b):
    if a is None or b in (None, 0):
        return None
    return round(100.0 * (a - b) / abs(b), 1)


def margin(part, whole):
    if part is None or not whole:
        return None
    return round(100.0 * part / whole, 1)


def analyse(companyfacts, quarters=6, name=None):
    """Every number in the report, as a dict."""
    s = {}
    concepts = {}
    for key in CONCEPTS:
        s[key], concepts[key] = series(companyfacts, key, derive_q4=True)
    rev = s["revenue"]
    if not rev and not s["net_income"]:
        raise FactsError("no quarterly revenue or net income in the XBRL facts")
    ends = sorted(set(rev) | set(s["net_income"]), reverse=True)[:quarters]
    rows = []
    for end in ends:
        r = rev.get(end, {}).get("value")
        gp = s["gross_profit"].get(end, {}).get("value")
        if gp is None and r is not None and end in s["cost_of_revenue"]:
            gp = r - s["cost_of_revenue"][end]["value"]
        oi = s["operating_income"].get(end, {}).get("value")
        ni = s["net_income"].get(end, {}).get("value")
        eps = s["eps_diluted"].get(end, {}).get("value")
        prior = {k: _yoy_match(s[k], end) for k in ("revenue", "net_income", "eps_diluted")}
        base = rev.get(end) or s["net_income"].get(end) or {}
        rows.append({
            "end": end, "start": base.get("start"),
            "fiscal": "%s %s" % (base.get("fp") or "", base.get("fy") or ""),
            "derived": any(s[k].get(end, {}).get("derived") for k in ("revenue", "net_income")),
            "revenue": r, "gross_profit": gp, "operating_income": oi, "net_income": ni,
            "eps_diluted": round(eps, 2) if eps is not None else None,
            "gross_margin": margin(gp, r), "operating_margin": margin(oi, r),
            "net_margin": margin(ni, r),
            "revenue_yoy": pct(r, (prior["revenue"] or {}).get("value")),
            "net_income_yoy": pct(ni, (prior["net_income"] or {}).get("value")),
            "eps_yoy": pct(eps, (prior["eps_diluted"] or {}).get("value")),
            "filed": base.get("filed"), "form": base.get("form"),
        })
    ttm = {}
    for key in ("revenue", "net_income", "eps_diluted"):
        last4 = sorted(s[key])[-4:]
        if len(last4) == 4 and (_date(last4[-1]) - _date(last4[0])).days < 300:
            ttm[key] = sum(s[key][e]["value"] for e in last4)
    if "eps_diluted" in ttm:
        ttm["eps_diluted"] = round(ttm["eps_diluted"], 2)
    return {"entity": name or companyfacts.get("entityName"),
            "cik": str(companyfacts.get("cik", "")).zfill(10),
            "rows": rows, "ttm": ttm, "concepts": concepts}


def stale_note(result, filings):
    """A note when SEC's facts lag a report that is already filed."""
    rep = (filings or {}).get("report")
    if not rep or not result["rows"] or not rep.get("period"):
        return None
    latest = result["rows"][0]["end"]
    if rep["period"] > latest and (_date(rep["period"]) - _date(latest)).days > 20:
        return ("SEC's XBRL facts stop at %s, but a %s for the period ending %s was filed %s. "
                "Read it directly: %s" % (latest, rep["form"], rep["period"], rep["filed"],
                                         rep["url"]))
    return None


def changes(result):
    """Plain sentences: what changed in the latest quarter."""
    rows = result["rows"]
    if not rows:
        return []
    cur = rows[0]
    prev = rows[1] if len(rows) > 1 else None
    out = []

    def money(v):
        return "n/a" if v is None else "$%.2fB" % (v / 1e9) if abs(v) >= 1e9 else "$%.1fM" % (v / 1e6)

    label = "Quarter ending %s%s" % (cur["end"], " (derived from the 10-K)" if cur["derived"] else "")
    line = "%s: revenue %s" % (label, money(cur["revenue"]))
    if cur["revenue_yoy"] is not None:
        line += " (%+.1f%% vs a year earlier)" % cur["revenue_yoy"]
    line += ", net income %s" % money(cur["net_income"])
    if cur["net_income_yoy"] is not None:
        line += " (%+.1f%%)" % cur["net_income_yoy"]
    if cur["eps_diluted"] is not None:
        line += ", diluted EPS $%.2f" % cur["eps_diluted"]
        if cur["eps_yoy"] is not None:
            line += " (%+.1f%%)" % cur["eps_yoy"]
    out.append(line + ".")
    for key, name in (("gross_margin", "Gross margin"), ("operating_margin", "Operating margin"),
                      ("net_margin", "Net margin")):
        if cur[key] is None:
            continue
        s = "%s %.1f%%" % (name, cur[key])
        if prev and prev[key] is not None:
            s += " (%+.1f points vs the quarter before)" % (cur[key] - prev[key])
        out.append(s + ".")
    if cur["net_income"] is not None and cur["operating_income"] is not None \
            and cur["net_income"] > cur["operating_income"]:
        out.append("Net income is above operating income: it includes gains outside the "
                   "business (investments, tax items). Check the 10-Q before reading it as growth.")
    if prev and cur["revenue"] is not None and prev["revenue"]:
        out.append("Revenue %+.1f%% vs the quarter before (many businesses are seasonal: "
                   "compare with a year earlier first)." % pct(cur["revenue"], prev["revenue"]))
    return out


# ---------------------------------------------------------------- filings

EXHIBIT_RANK = [r"ex(?:hibit)?[-_]?99[-_.]?0?1(?!\d)", r"ex(?:hibit)?[-_]?99",
                r"earnings|release|press", r"ex(?:hibit)?[-_]?\d"]


def exhibit_name(names, primary=None):
    """The press release among a filing's files (EX-99.1 by its usual names)."""
    docs = [n for n in names if n.lower().endswith((".htm", ".html", ".txt", ".pdf"))
            and n != primary and not re.match(r"^(R\d+\.htm|\d{10}-\d{2}-\d{6})", n)]
    for rx in EXHIBIT_RANK:
        hits = sorted(n for n in docs if re.search(rx, n, re.I))
        if hits:
            return hits[0]
    return None


def latest_filings(submissions, cik, fetcher=None):
    """Newest 10-Q/10-K and newest earnings 8-K (item 2.02) with its EX-99 exhibit."""
    rec = submissions.get("filings", {}).get("recent", {})
    out = {"report": None, "earnings_8k": None}
    base_cik = int(cik)
    for i, form in enumerate(rec.get("form", [])):
        acc = rec["accessionNumber"][i]
        folder = ARCHIVE_URL % (base_cik, acc.replace("-", ""))
        if out["report"] is None and form in ("10-Q", "10-K", "20-F", "40-F"):
            out["report"] = {"form": form, "filed": rec["filingDate"][i],
                             "period": rec["reportDate"][i], "accession": acc,
                             "url": folder + rec["primaryDocument"][i]}
        if out["earnings_8k"] is None and form == "8-K" and "2.02" in (rec.get("items", [""] * (i + 1))[i] or ""):
            e = {"form": form, "filed": rec["filingDate"][i], "accession": acc,
                 "url": folder + rec["primaryDocument"][i], "exhibit": None,
                 "index": folder + "%s-index.htm" % acc}
            if fetcher is not None:
                try:
                    idx = fetcher.json(folder + "index.json", os.path.join(acc.replace("-", ""), "index.json"))
                    names = [it["name"] for it in idx.get("directory", {}).get("item", [])]
                    pick = exhibit_name(names, rec["primaryDocument"][i])
                    if pick:
                        e["exhibit"] = folder + pick
                except FactsError:
                    pass
            out["earnings_8k"] = e
        if out["report"] and out["earnings_8k"]:
            break
    return out


# ---------------------------------------------------------------- output

def _m(v):
    if v is None:
        return "-"
    return "{:,.0f}".format(v / 1e6)


def _p(v):
    return "-" if v is None else "%+.1f%%" % v if v < 0 or v > 0 else "0.0%"


def _pm(v):
    return "-" if v is None else "%.1f%%" % v


def render(ticker, result, filings):
    out = ["%s (%s), CIK %s. US$ millions except EPS. Source: SEC XBRL company facts." % (
        result["entity"], ticker, result["cik"]), ""]
    out.append("%-11s %-9s %10s %8s %7s %7s %7s %10s %8s %7s" % (
        "quarter end", "fiscal", "revenue", "rev yoy", "gross", "oper", "net",
        "net inc", "EPS dil", "EPS yoy"))
    for r in result["rows"]:
        out.append("%-11s %-9s %10s %8s %7s %7s %7s %10s %8s %7s%s" % (
            r["end"], r["fiscal"].strip()[:9], _m(r["revenue"]), _p(r["revenue_yoy"]),
            _pm(r["gross_margin"]), _pm(r["operating_margin"]), _pm(r["net_margin"]),
            _m(r["net_income"]), "-" if r["eps_diluted"] is None else "%.2f" % r["eps_diluted"],
            _p(r["eps_yoy"]), "  derived" if r["derived"] else ""))
    t = result["ttm"]
    if t:
        out.append("")
        out.append("Last 4 quarters: revenue %s, net income %s, diluted EPS %s." % (
            "$" + _m(t.get("revenue")) + "M" if t.get("revenue") is not None else "-",
            "$" + _m(t.get("net_income")) + "M" if t.get("net_income") is not None else "-",
            "$%.2f" % t["eps_diluted"] if t.get("eps_diluted") is not None else "-"))
    out.append("")
    out.append("What changed:")
    for line in changes(result):
        out.append("  - " + line)
    if filings:
        out.append("")
        rep, e8 = filings.get("report"), filings.get("earnings_8k")
        if rep:
            out.append("Latest %s: period %s, filed %s  %s" % (rep["form"], rep["period"],
                                                              rep["filed"], rep["url"]))
        if e8:
            out.append("Latest earnings 8-K (item 2.02): filed %s  %s" % (
                e8["filed"], e8["exhibit"] or e8["index"]))
    note = stale_note(result, filings)
    if note:
        out.append("")
        out.append("NOTE: " + note)
    if any(r["derived"] for r in result["rows"]):
        out.append("")
        out.append("Derived quarters are the 10-K year minus the three 10-Qs; derived EPS is "
                   "approximate.")
    return "\n".join(out) + "\n"


def metrics_row(ticker, result):
    rows = result["rows"]
    cur = rows[0] if rows else {}
    t = result["ttm"]
    return {"ticker": ticker, "name": result["entity"], "cik": result["cik"],
            "period_end": cur.get("end"), "revenue_ttm": t.get("revenue"),
            "net_income_ttm": t.get("net_income"), "eps_ttm": t.get("eps_diluted"),
            "revenue_growth_yoy": cur.get("revenue_yoy"), "eps_growth_yoy": cur.get("eps_yoy"),
            "net_income_growth_yoy": cur.get("net_income_yoy"),
            "gross_margin": cur.get("gross_margin"), "operating_margin": cur.get("operating_margin"),
            "net_margin": cur.get("net_margin"), "source": "SEC XBRL company facts"}


def clean_title(title):
    return re.sub(r"\s*/[A-Z]{2,5}/?\s*$", "", title or "").strip() or None


def ticker_ciks(fetcher):
    """ticker -> (10-digit CIK, company name) from company_tickers.json."""
    data = fetcher.json(TICKERS_URL, "company_tickers.json")
    out = {}
    for v in data.values():
        out.setdefault(v["ticker"].upper().replace("-", "."),
                       (str(v["cik_str"]).zfill(10), clean_title(v.get("title"))))
    return out


# ---------------------------------------------------------------- India: NSE results and their XBRL
# With "market": "IN" (trader/config.json, TRADER_MARKET or --market IN) the numbers come
# from the NSE instead: its list of financial-results filings for the symbol, then each
# quarter's XBRL file (Ind AS, the in-bse-fin taxonomy). Rupees in crores (1 crore = 10 million).

NSE_HOME = "https://www.nseindia.in/companies-listing/corporate-filings-financial-results"
NSE_RESULTS = "https://www.nseindia.in/api/corporates-financial-results?index=equities&symbol=%s&period=Quarterly"
XBRL_PICK = {   # first element name the filing uses wins
    "revenue": ("RevenueFromOperations", "InterestEarned", "Income"),
    "total_income": ("Income",),
    "net_income": ("ProfitOrLossAttributableToOwnersOfParent", "ProfitLossForPeriod",
                   "ProfitLossForThePeriod", "NetProfitLossForThePeriod"),
    "eps_diluted": ("DilutedEarningsLossPerShareFromContinuingAndDiscontinuedOperations",
                    "DilutedEarningsLossPerShareFromContinuingOperations",
                    "DilutedEarningsPerShareAfterExtraordinaryItems"),
    "eps_basic": ("BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations",
                  "BasicEarningsLossPerShareFromContinuingOperations",
                  "BasicEarningsPerShareAfterExtraordinaryItems"),
}


class NseFetcher(object):
    """The NSE API answers only with the cookies its own pages hand out: one page
    visit first, then the API calls on the same cookie jar. Archive files (the XBRL)
    need no cookies."""

    def __init__(self, offline=None, pause=0.6):
        self.offline = offline
        self.pause = pause
        self._opener = None

    def get(self, url, name):
        if self.offline:
            path = os.path.join(self.offline, name)
            if not os.path.isfile(path):
                raise FactsError("offline: no file %s" % path)
            with open(path, "rb") as fh:
                return fh.read()
        if self._opener is None:
            self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            self._opener.addheaders = [
                ("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                               "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"),
                ("Accept", "*/*"), ("Accept-Language", "en-US,en;q=0.5"), ("Referer", NSE_HOME)]
            try:
                self._opener.open(NSE_HOME, timeout=30).read()
            except (urllib.error.URLError, OSError) as exc:
                raise FactsError("could not reach the NSE website: %s" % getattr(exc, "reason", exc))
        time.sleep(self.pause)
        try:
            with self._opener.open(url, timeout=60) as resp:
                data = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    data = gzip.decompress(data)
                return data
        except urllib.error.HTTPError as exc:
            raise FactsError("HTTP %s from %s (the NSE limits scripts; wait a minute)" % (exc.code, url.split("/")[2]))
        except (urllib.error.URLError, OSError) as exc:
            raise FactsError("could not reach %s: %s" % (url.split("/")[2], getattr(exc, "reason", exc)))


def _nse_date(s):
    try:
        return _dt.datetime.strptime(str(s).strip(), "%d-%b-%Y").date()
    except ValueError:
        return None


def pick_filings(rows, quarters=6, consolidated=True):
    """NSE results list -> one filing per quarter end, newest first. Consolidated
    results when the company files them (else standalone); the latest filing wins."""
    best = {}
    for r in rows if isinstance(rows, list) else []:
        end = _nse_date(r.get("toDate"))
        start = _nse_date(r.get("fromDate"))
        if not end or not start or not r.get("xbrl") or not 80 <= (end - start).days <= 100:
            continue
        cons = str(r.get("consolidated") or "").lower().startswith("consolidated")
        rank = (cons == consolidated, _nse_stamp(str(r.get("broadCastDate") or r.get("filingDate") or "")))
        if end not in best or rank > best[end][0]:
            best[end] = (rank, r)
    return [best[e][1] for e in sorted(best, reverse=True)][:quarters]


def _nse_stamp(s):
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M"):
        try:
            return _dt.datetime.strptime(s.strip(), fmt)
        except ValueError:
            continue
    return _dt.datetime(1900, 1, 1)


def parse_xbrl(data, end=None):
    """One Ind AS XBRL instance -> {revenue, net_income, eps_diluted, ...} for its quarter.
    It reads the facts whose context covers about three months (80 to 100 days, ending
    at `end` when given) and has no segment or axis member (the whole company)."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise FactsError("the XBRL file is not valid XML: %s" % exc)

    def local(tag):
        return tag.rsplit("}", 1)[-1]

    quarter_ctx = {}
    for ctx in root:
        if local(ctx.tag) != "context":
            continue
        if any(local(e.tag) in ("explicitMember", "typedMember", "segment") for e in ctx.iter()):
            continue
        dates = {local(e.tag): (e.text or "").strip() for e in ctx.iter()
                 if local(e.tag) in ("startDate", "endDate")}
        try:
            a = _dt.date.fromisoformat(dates.get("startDate", ""))
            b = _dt.date.fromisoformat(dates.get("endDate", ""))
        except ValueError:
            continue
        if 80 <= (b - a).days <= 100 and (end is None or b == end):
            quarter_ctx[ctx.get("id")] = b
    values = {}
    for el in root:
        ref = el.get("contextRef")
        if ref not in quarter_ctx:
            continue
        try:
            values.setdefault(local(el.tag), float((el.text or "").strip()))
        except ValueError:
            continue
    out = {"end": (sorted(quarter_ctx.values())[-1].isoformat() if quarter_ctx else None)}
    for key, names in XBRL_PICK.items():
        out[key] = next((values[n] for n in names if n in values), None)
        out[key + "_concept"] = next((n for n in names if n in values), None)
    return out


def analyse_in(filings, xbrls):
    """filings (newest first) + their parsed XBRL -> rows with margins and growth."""
    rows = []
    by_end = {}
    for f, x in zip(filings, xbrls):
        end = _nse_date(f.get("toDate"))
        row = {"end": end.isoformat() if end else x.get("end"), "fiscal": str(f.get("relatingTo") or ""),
               "basis": "consolidated" if str(f.get("consolidated") or "").lower().startswith("consolidated")
               else "standalone", "audited": f.get("audited"), "filed": f.get("broadCastDate"),
               "revenue": x.get("revenue"), "net_income": x.get("net_income"),
               "eps_diluted": x.get("eps_diluted"), "xbrl": f.get("xbrl")}
        row["net_margin"] = margin(row["net_income"], row["revenue"])
        rows.append(row)
        if end:
            by_end[end] = row
    for row in rows:
        end = _dt.date.fromisoformat(row["end"]) if row["end"] else None
        prev = None
        if end:
            for e, r in by_end.items():
                if abs((end - e).days - 365) <= 10:
                    prev = r
        for k in ("revenue", "net_income", "eps_diluted"):
            row[k + "_yoy"] = pct(row[k], prev[k]) if prev else None
    ttm = {}
    if len(rows) >= 4:
        for k in ("revenue", "net_income", "eps_diluted"):
            vals = [r[k] for r in rows[:4]]
            ttm[k] = sum(vals) if all(v is not None for v in vals) else None
    return {"rows": rows, "ttm": ttm}


def _cr(v):
    return "-" if v is None else "{:,.0f}".format(v / 1e7)


def render_in(ticker, name, res):
    rows = res["rows"]
    basis = rows[0]["basis"] if rows else ""
    out = ["%s (%s, NSE). Rs crore except EPS, %s results. Source: NSE filings (XBRL)." % (
        name or ticker, ticker, basis), ""]
    out.append("%-11s %-15s %12s %8s %7s %12s %8s %8s" % (
        "quarter end", "period", "revenue", "rev yoy", "net", "net profit", "EPS dil", "EPS yoy"))
    for r in rows:
        out.append("%-11s %-15s %12s %8s %7s %12s %8s %8s" % (
            r["end"], r["fiscal"][:15], _cr(r["revenue"]), _p(r["revenue_yoy"]), _pm(r["net_margin"]),
            _cr(r["net_income"]), "-" if r["eps_diluted"] is None else "%.2f" % r["eps_diluted"],
            _p(r["eps_diluted_yoy"])))
    t = res["ttm"]
    if t:
        out.append("")
        out.append("Last 4 quarters: revenue Rs %s crore, net profit Rs %s crore, diluted EPS %s." % (
            _cr(t.get("revenue")), _cr(t.get("net_income")),
            "Rs %.2f" % t["eps_diluted"] if t.get("eps_diluted") is not None else "-"))
    if rows:
        cur = rows[0]
        out.append("")
        out.append("What changed:")
        if cur["revenue_yoy"] is not None:
            out.append("  - Revenue %s against the same quarter a year earlier." % _p(cur["revenue_yoy"]))
        if cur["net_income_yoy"] is not None:
            out.append("  - Net profit %s against a year earlier." % _p(cur["net_income_yoy"]))
        if cur["net_margin"] is not None and len(rows) > 1 and rows[1]["net_margin"] is not None:
            out.append("  - Net margin %s, from %s the quarter before." % (_pm(cur["net_margin"]),
                                                                          _pm(rows[1]["net_margin"])))
        if cur["revenue_yoy"] is None and cur["net_income_yoy"] is None:
            out.append("  - No quarter a year earlier in the data: use --quarters 5 or more for growth.")
        out.append("Latest filing: %s, filed %s  %s" % (cur["fiscal"], cur["filed"], cur["xbrl"]))
    out.append("Banks and insurers file a different layout: some numbers can be blank for them.")
    return "\n".join(out) + "\n"


def main_in(args):
    """India: python3 facts.py RELIANCE TCS --market IN."""
    nse = NseFetcher(offline=args.offline)
    results, rows_out, failed = [], [], 0
    for t in args.tickers:
        sym = t.strip().upper()
        sym = sym[:-3] if sym.endswith((".NS", ".BO")) else sym
        try:
            listing = json.loads(nse.get(NSE_RESULTS % urllib.parse.quote(sym, safe=""),
                                         "nse-results-%s.json" % sym).decode("utf-8"))
            if isinstance(listing, dict):
                listing = listing.get("data") or []
            filings = pick_filings(listing, args.quarters, not args.standalone)
            if not filings:
                raise FactsError("no quarterly results with XBRL on the NSE for %s" % sym)
            xb = []
            for f in filings:
                name = f["xbrl"].rsplit("/", 1)[-1]
                xb.append(parse_xbrl(nse.get(f["xbrl"], name), _nse_date(f.get("toDate"))))
            res = analyse_in(filings, xb)
        except (FactsError, ValueError) as exc:
            print("facts: %s: %s" % (sym, exc), file=sys.stderr)
            failed += 1
            continue
        company = filings[0].get("companyName")
        results.append({"ticker": sym, "name": company, "market": "IN", "result": res})
        cur, t4 = res["rows"][0], res["ttm"]
        rows_out.append({"ticker": sym, "name": company, "period_end": cur["end"], "currency": "INR",
                         "revenue_ttm": t4.get("revenue"), "net_income_ttm": t4.get("net_income"),
                         "eps_ttm": t4.get("eps_diluted"), "revenue_growth_yoy": cur["revenue_yoy"],
                         "eps_growth_yoy": cur["eps_diluted_yoy"], "net_income_growth_yoy": cur["net_income_yoy"],
                         "net_margin": cur["net_margin"], "source": "NSE financial results (XBRL)"})
        if not args.json:
            sys.stdout.write(render_in(sym, company, res))
            sys.stdout.write("\n")
    if args.json:
        print(json.dumps(results, indent=2))
    return results, rows_out, failed


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("tickers", nargs="*", help="tickers, e.g. AAPL KO")
    ap.add_argument("--cik", help="use this CIK instead of a ticker lookup (one company)")
    ap.add_argument("--quarters", type=int, default=6)
    ap.add_argument("--no-filings", action="store_true", help="skip the 8-K and 10-Q links")
    ap.add_argument("--metrics", metavar="FILE", help="merge a row per ticker into this JSON")
    ap.add_argument("--user-agent")
    ap.add_argument("--config", default="trader/config.json")
    ap.add_argument("--offline", metavar="DIR")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--market", help="US or IN (default: \"market\" in the config, TRADER_MARKET, or US)")
    ap.add_argument("--standalone", action="store_true", help="India: standalone results, not consolidated")
    args = ap.parse_args(argv)
    if not args.tickers and not args.cik:
        ap.print_help()
        return 2
    market = (args.market or os.environ.get("TRADER_MARKET") or "").strip().upper()
    if not market and os.path.isfile(args.config):
        try:
            with open(args.config, encoding="utf-8") as fh:
                market = str(json.load(fh).get("market") or "").upper()
        except (OSError, ValueError, AttributeError):
            market = ""
    if market in ("IN", "INDIA", "NSE", "BSE"):
        if args.cik:
            print("facts: --cik is for SEC filers; give NSE symbols", file=sys.stderr)
            return 2
        results, rows, failed = main_in(args)
        if args.metrics and rows:
            existing = {}
            if os.path.isfile(args.metrics):
                with open(args.metrics, encoding="utf-8") as fh:
                    existing = {r["ticker"]: r for r in json.load(fh).get("companies", [])}
            for r in rows:
                existing[r["ticker"]] = r
            folder = os.path.dirname(args.metrics)
            if folder:
                os.makedirs(folder, exist_ok=True)
            with open(args.metrics, "w", encoding="utf-8") as fh:
                json.dump({"as_of": _dt.date.today().isoformat(),
                           "companies": sorted(existing.values(), key=lambda r: r["ticker"])}, fh, indent=2)
                fh.write("\n")
        return 0 if results and not failed else (1 if results else 2)
    ua = user_agent(args.user_agent, args.config)
    if not ua and not args.offline:
        print("facts: " + UA_HELP, file=sys.stderr)
        return 2
    fetcher = Fetcher(ua, offline=args.offline)
    results, rows, failed = [], [], 0
    try:
        ciks = {} if args.cik else ticker_ciks(fetcher)
    except FactsError as exc:
        print("facts: %s" % exc, file=sys.stderr)
        return 2
    wanted = args.tickers or [args.cik]
    for t in wanted:
        tick = t.upper()
        if args.cik:
            cik, name = str(args.cik).zfill(10), None
        else:
            cik, name = ciks.get(tick.replace("-", "."), (None, None))
        if not cik:
            print("facts: no SEC CIK for %s (is it a US filer? ETFs and foreign filers "
                  "may not have XBRL facts)" % tick, file=sys.stderr)
            failed += 1
            continue
        try:
            cf = fetcher.json(FACTS_URL % cik, "companyfacts-CIK%s.json" % cik)
            result = analyse(cf, quarters=args.quarters, name=name)
            filings = None
            if not args.no_filings:
                sub = fetcher.json(SUBMISSIONS_URL % cik, "submissions-CIK%s.json" % cik)
                filings = latest_filings(sub, cik, fetcher)
        except FactsError as exc:
            print("facts: %s: %s" % (tick, exc), file=sys.stderr)
            failed += 1
            continue
        results.append({"ticker": tick, "result": result, "filings": filings,
                        "changes": changes(result), "note": stale_note(result, filings)})
        rows.append(metrics_row(tick, result))
        if not args.json:
            sys.stdout.write(render(tick, result, filings))
            sys.stdout.write("\n")
    if args.json:
        print(json.dumps(results, indent=2))
    if args.metrics and rows:
        existing = {}
        if os.path.isfile(args.metrics):
            with open(args.metrics, encoding="utf-8") as fh:
                existing = {r["ticker"]: r for r in json.load(fh).get("companies", [])}
        for r in rows:
            existing[r["ticker"]] = r
        folder = os.path.dirname(args.metrics)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(args.metrics, "w", encoding="utf-8") as fh:
            json.dump({"as_of": _dt.date.today().isoformat(),
                       "companies": sorted(existing.values(), key=lambda r: r["ticker"])},
                      fh, indent=2)
            fh.write("\n")
        if not args.json:
            print("wrote %s (%d companies)" % (args.metrics, len(existing)))
    return 0 if results and not failed else (1 if results else 2)


if __name__ == "__main__":
    sys.exit(main())

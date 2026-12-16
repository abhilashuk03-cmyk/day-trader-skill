"""India mode (market IN): NSE hours and holidays, .NS tickers, rupees, NSE tick sizes,
intraday charges, Kite tickets, NSE filings and results. The price data in
fixtures/india is synthetic (a seeded random walk on the NSE grid, see make_chart.py),
not real prices; the NSE files are small hand-made samples in the NSE's own field names."""

import contextlib
import datetime
import io
import json
import os
import shutil
import tempfile
import unittest

from _load import FIX, load

IN = os.path.join(FIX, "india")
CHARTS = os.path.join(IN, "charts")
CHART_GZ = os.path.join(IN, "RELIANCE-60d5m.json.gz")
CFG = os.path.join(IN, "config.json")
PLAN = os.path.join(IN, "plan.json")
ORDERS = os.path.join(IN, "orders.json")
DT = datetime.datetime

scan = load("trader-scanner", "scan")
entry = load("trader-entry", "entry")
exit_ = load("trader-exit", "exit")
tm = load("trader-timemachine", "timemachine")
size = load("trader-budget", "size")
check = load("trader-risk", "check")
ticket = load("trader-broker", "ticket")
alerts = load("trader-alerts", "alerts")
news = load("trader-news", "news")
facts = load("trader-analyst", "facts")
ALL = (scan, entry, exit_, size, check, ticket, alerts, news)


def run(mod, argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = mod.main(argv)
    return code, out.getvalue()


class IndiaCase(unittest.TestCase):
    def setUp(self):
        for m in ALL:
            m.set_market("IN")
        tm.use_market("IN")
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        for m in ALL:
            m.set_market("US")
        tm.use_market("US")
        shutil.rmtree(self.tmp, ignore_errors=True)


class Clock(IndiaCase):
    def test_ist_is_utc_plus_five_thirty_all_year(self):
        for m in (scan, entry, exit_, check, alerts, size, ticket):
            self.assertEqual(m.to_local(DT(2026, 12, 15, 3, 45)), DT(2026, 12, 15, 9, 15))
            self.assertEqual(m.to_local(DT(2026, 6, 15, 3, 45)), DT(2026, 6, 15, 9, 15))   # no daylight time
            self.assertEqual(m.local_to_utc(DT(2026, 12, 15, 15, 30)), DT(2026, 12, 15, 10, 0))
        self.assertEqual(news.to_local(DT(2026, 12, 15, 3, 45)), DT(2026, 12, 15, 9, 15))

    def test_session_holidays_and_the_budget_sunday(self):
        self.assertEqual(scan.session(datetime.date(2026, 12, 15)), (datetime.time(9, 15), datetime.time(15, 30)))
        ok, why = scan.trading_day(datetime.date(2026, 11, 10))
        self.assertFalse(ok)
        self.assertEqual(why, "NSE holiday: Diwali-Balipratipada")
        self.assertIsNone(entry.session(datetime.date(2026, 1, 15)))       # Maharashtra municipal elections
        self.assertTrue(scan.trading_day(datetime.date(2026, 2, 1))[0])   # Union Budget, a Sunday session
        self.assertEqual(scan.trading_day(datetime.date(2026, 11, 28)), (False, "weekend"))

    def test_the_market_switch_and_its_precedence(self):
        p = os.path.join(self.tmp, "config.json")
        with open(p, "w") as fh:
            json.dump({"market": "IN"}, fh)
        self.assertEqual(scan.market_of(None, p), "IN")
        self.assertEqual(scan.market_of("US", p), "US")
        old = os.environ.get("TRADER_MARKET")
        os.environ["TRADER_MARKET"] = "US"
        try:
            self.assertEqual(scan.market_of(None, p), "US")
        finally:
            if old is None:
                del os.environ["TRADER_MARKET"]
            else:
                os.environ["TRADER_MARKET"] = old
        self.assertEqual(scan.set_market("nse"), "IN")
        with self.assertRaises(ValueError):
            scan.set_market("LSE")

    def test_alerts_clock(self):
        st = alerts.market_status(DT(2026, 12, 15, 4, 7))
        self.assertTrue(st["open"])
        self.assertEqual((st["opens"], st["closes"], st["now_local"]), ("09:15", "15:30", "2026-12-15 09:37"))
        self.assertNotIn("now_new_york", st)
        st = alerts.market_status(DT(2026, 12, 25, 4, 30))
        self.assertFalse(st["open"])
        self.assertEqual(st["next_open"], "2026-12-28 09:15")


class Tickers(IndiaCase):
    def test_nse_by_default_bse_on_request_and_url_safe(self):
        self.assertEqual(scan.to_yahoo("reliance"), "RELIANCE.NS")
        self.assertEqual(scan.to_yahoo("RELIANCE.BO"), "RELIANCE.BO")
        self.assertEqual(scan.from_yahoo("BAJAJ-AUTO.NS"), "BAJAJ-AUTO")
        self.assertIn("M%26M.NS", scan.spark_path(["M&M", "TCS"], "1d", "5m"))
        self.assertIn("/v8/finance/chart/M%26M.NS?", entry.chart_path("M&M", "1d", "5m"))
        self.assertIn("/M%26M.NS?", tm.chart_url("M&M"))
        self.assertIn("RELIANCE.NS", alerts.yahoo_url("RELIANCE"))
        self.assertEqual(news.yahoo_symbol("M&M"), "M%26M.NS")
        self.assertEqual(ticket.kite_symbol("RELIANCE.BO"), ("BSE", "RELIANCE"))
        self.assertEqual(ticket.kite_symbol("tcs"), ("NSE", "TCS"))

    def test_us_tickers_are_unchanged(self):
        scan.set_market("US")
        self.assertEqual(scan.to_yahoo("BRK.B"), "BRK-B")
        self.assertEqual(scan.from_yahoo("BRK-B"), "BRK.B")


class Universe(IndiaCase):
    def test_equity_list_keeps_the_eq_series(self):
        out = os.path.join(self.tmp, "universe.txt")
        code, text = run(scan, ["universe", "--market", "IN", "--offline", os.path.join(IN, "universe"),
                                "--out", out])
        self.assertEqual(code, 0)
        self.assertIn("Dropped: 1 series BE.", text)
        with open(out) as fh:
            self.assertEqual([ln.split("|")[0] for ln in fh.read().splitlines()],
                             ["BAJAJ-AUTO", "M&M", "RELIANCE"])

    def test_index_must_be_known(self):
        code, _ = run(scan, ["universe", "--market", "IN", "--index", "sensex", "--offline", IN])
        self.assertEqual(code, 1)


class Pipeline(IndiaCase):
    """The README's walk-through, on the synthetic RELIANCE session of Tue 2026-12-15."""

    def test_scanner_orb_in_ist(self):
        code, text = run(scan, ["orb", "--market", "IN", "--offline", CHARTS, "--now", "2026-12-15 10:15",
                                "--no-write", "--json"])
        self.assertEqual(code, 0)
        doc = json.loads(text)
        self.assertEqual(doc["as_of"], "2026-12-15 10:15 IST")
        hit = doc["hits"][0]
        self.assertEqual((hit["symbol"], hit["at"], hit["or_high"], hit["price"]),
                         ("RELIANCE", "9:35 AM", 1302.3, 1303.32))

    def test_scanner_says_rupees_and_the_nse_open(self):
        code, text = run(scan, ["orb", "--market", "IN", "--offline", CHARTS, "--now", "2026-12-15 10:15",
                                "--no-write"])
        self.assertIn("15-minute range (9:15 to 9:30 AM)", text)
        self.assertIn("RELIANCE Rs 1,303.32", text)

    def test_entry_triggers_on_the_first_close_above_the_range(self):
        code, text = run(entry, ["check", "RELIANCE", "--market", "IN", "--offline", CHARTS,
                                 "--now", "2026-12-15 09:36", "--config", CFG])
        self.assertEqual(code, 0)
        self.assertIn("RELIANCE  Tue 2026-12-15 09:36 IST", text)
        self.assertIn("TRIGGERED 9:35 AM at Rs 1303.32", text)

    def test_entry_before_the_open_and_on_a_holiday(self):
        ch = entry.get_chart("RELIANCE", "5m", offline=CHARTS)
        res = entry.evaluate(ch, DT(2026, 12, 15, 3, 30))
        self.assertEqual(res["phase"], "pre-open")
        self.assertIn("the NSE opens at 9:15", res["reason"])
        res = entry.evaluate(ch, DT(2026, 12, 25, 5, 0))
        self.assertEqual(res["status"], "no-data")
        self.assertEqual(res["next_open"], "2026-12-28 09:15")

    def test_timemachine_uses_75_bar_sessions(self):
        with open(PLAN) as fh:
            plan = tm.normalize_plan(json.load(fh))
        import gzip
        with gzip.open(CHART_GZ, "rt") as fh:
            text = fh.read()
        doc = tm.time_machine(text, plan, DT(2026, 12, 15, 4, 6), replays=500, until="15:10")
        self.assertEqual(tm.SESSION_BARS, 75)
        self.assertEqual(doc["mc"]["until"], "15:10")
        self.assertEqual(doc["mc"]["pool_sessions"], 44)
        self.assertTrue(doc["data"]["last_bar"].endswith("IST"))
        self.assertGreater(doc["history"]["triggered"], 0)
        self.assertEqual(doc["history"]["trades"][0]["time"][-2:], "AM")


class Ticks(IndiaCase):
    def test_nse_tick_table(self):
        D = exit_.Decimal
        for price, tick in ((120, "0.01"), (249.99, "0.01"), (250, "0.05"), (1000, "0.05"), (1000.05, "0.10"),
                            (5000, "0.10"), (7500, "0.50"), (15000, "1.00"), (30000, "5.00")):
            self.assertEqual(exit_.tick_for(price), D(tick), price)
            self.assertAlmostEqual(ticket.nse_tick(price), float(tick))
            self.assertAlmostEqual(tm.nse_tick(price), float(tick))

    def test_stop_rounds_down_and_a_1r_target_rounds_up(self):
        c = exit_.compute(1303.32, "or_mid", None, "r", exit_.Decimal("1"), 1302.30, 1297.73)
        self.assertEqual(str(c["stop"]), "1300.00")      # 1300.015 down to the 0.10 tick
        self.assertEqual(str(c["target"]), "1306.70")    # 1306.64 up, so the target stays at least 1R
        self.assertGreaterEqual(c["reward_risk"], 1)
        self.assertIn("0.10 tick", c["stop_detail"])

    def test_the_us_keeps_cents(self):
        exit_.set_market("US")
        c = exit_.compute(364.18, "or_mid", None, "r", exit_.Decimal("1"), 362.18, 354.47)
        self.assertEqual((str(c["stop"]), str(c["target"])), ("358.32", "370.04"))


class Charges(IndiaCase):
    def test_round_trip_charges(self):
        # buy 57 at 1303.32, sell at the stop 1300: brokerage 20 + 20, STT 18.53, exchange 4.56,
        # SEBI 0.15, stamp 2.23, GST 18 % of (40 + 4.56 + 0.15)
        self.assertEqual(size.round_trip_charges(57, 1303.32, 1300.0), 73.5)
        self.assertEqual(check.round_trip_charges(57, 1303.32, 1300.0), 73.5)
        self.assertEqual(size.round_trip_charges(57, 1303.32, 1300.0, {"include_charges": False}), 0.0)
        cheap = {"charges": {"brokerage_max": 0}}
        self.assertEqual(size.round_trip_charges(57, 1303.32, 1300.0, cheap), 26.3)
        size.set_market("US")
        self.assertEqual(size.round_trip_charges(57, 1303.32, 1300.0), 0.0)

    def test_sizing_counts_charges_in_the_max_loss(self):
        with open(PLAN) as fh:
            plan = json.load(fh)
        cfg = size.load_config(CFG)
        self.assertEqual(cfg["max_loss_per_trade_usd"], 500)   # from max_loss_per_trade_inr
        s = size.size_trade(plan, dict(cfg, max_position_pct=100, max_order_usd=1000000), budget=1000000,
                            today="2026-12-15")
        # 500 / 3.32 = 150 shares before charges; with ~Rs 100 of charges it is fewer
        self.assertEqual(s["bound_by"], "max loss")
        self.assertLess(s["qty"], 150)
        self.assertLessEqual(s["max_loss"], 500)
        self.assertGreater(s["charges_at_stop"], 0)

    def test_budget_cli_in_rupees(self):
        code, text = run(size, ["--plan", PLAN, "--config", CFG, "--portfolio", os.path.join(self.tmp, "none"),
                                "--now", "2026-12-15 09:36"])
        self.assertEqual(code, 0)
        self.assertIn("57 x 3.32 + Rs 73.50 charges = Rs 262.74", text)
        self.assertIn("Kite MIS entry plus a stop-loss order", text)
        self.assertIn("Flat by 15:10 IST", text)


class Risk(IndiaCase):
    def setUp(self):
        IndiaCase.setUp(self)
        with open(ORDERS) as fh:
            self.orders = json.load(fh)["orders"]
        with open(CFG) as fh:
            self.cfg = json.load(fh)

    def test_passes_with_charges_in_the_max_loss(self):
        res = check.check(self.orders, self.cfg, today="2026-12-15", now=DT(2026, 12, 15, 4, 7))
        r = res["results"][0]
        self.assertEqual(r["verdict"], "PASS", r)
        self.assertIn("max loss Rs 262.74 (limit Rs 500)", " ".join(r["info"]))

    def test_window_in_ist(self):
        res = check.check(self.orders, self.cfg, today="2026-12-15", now=DT(2026, 12, 15, 9, 20))   # 14:50 IST
        self.assertIn("window: no new entries after 14:45 IST (it is 14:50)", res["results"][0]["reasons"])
        res = check.check(self.orders, self.cfg, today="2026-12-25", now=DT(2026, 12, 25, 4, 30))
        self.assertTrue(any("NSE holiday: Christmas" in x for x in res["results"][0]["reasons"]))

    def test_nse_symbols_are_stocks_and_the_us_rules_are_off(self):
        o = dict(self.orders[0], symbol="M&M")
        res = check.check([o], dict(self.cfg, pdt_guard=True), today="2026-12-15", now=DT(2026, 12, 15, 4, 7))
        self.assertFalse(any(x.startswith("asset") for x in res["results"][0]["reasons"]))
        self.assertTrue(any("pdt_guard is a US rule" in w for w in res["warnings"]))

    def test_a_tight_rupee_limit_blocks(self):
        res = check.check(self.orders, dict(self.cfg, max_loss_per_trade_inr=250), today="2026-12-15",
                          now=DT(2026, 12, 15, 4, 7))
        self.assertTrue(any(x.startswith("loss: 57 shares x 3.32 risk a share + Rs 73.50 charges")
                            for x in res["results"][0]["reasons"]))


class Broker(IndiaCase):
    def test_kite_calls_entry_then_stop_loss(self):
        calls = ticket.kite_calls(json.load(open(ORDERS))["orders"][0])
        self.assertEqual([w for w, _ in calls], ["now", "after the entry fills"])
        first, stop = calls[0][1], calls[1][1]
        self.assertEqual((first["exchange"], first["tradingsymbol"], first["transaction_type"], first["quantity"],
                          first["product"], first["order_type"]), ("NSE", "RELIANCE", "BUY", 57, "MIS", "MARKET"))
        self.assertEqual((stop["transaction_type"], stop["order_type"], stop["trigger_price"], stop["price"]),
                         ("SELL", "SL", 1300.0, 1293.5))
        self.assertNotIn("take_profit", json.dumps(calls))          # never two resting sells

    def test_limit_entry_and_a_plain_sell(self):
        o = {"symbol": "TCS", "side": "buy", "qty": "3", "type": "limit", "limit_price": "3402.10",
             "time_in_force": "day"}
        self.assertEqual(ticket.kite_calls(o)[0][1]["price"], 3402.1)
        sell = ticket.kite_calls({"symbol": "TCS", "side": "sell", "qty": "3", "type": "market"})
        self.assertEqual(len(sell), 1)
        with self.assertRaises(ticket.TicketError):
            ticket.kite_calls({"symbol": "TCS", "side": "buy", "notional": "5000", "type": "market"})

    def test_paper_is_simulated_and_alpaca_is_refused(self):
        self.assertIn("PAPER: Kite has no paper account", "\n".join(ticket.kite_lines({}, {}, True)))
        with self.assertRaises(ticket.TicketError):
            ticket.broker_of({"broker": "alpaca"})
        self.assertEqual(ticket.broker_of({}), "kite")
        ticket.set_market("US")
        with self.assertRaises(ticket.TicketError):
            ticket.broker_of({"broker": "kite"})

    def test_show_live_ticket(self):
        cfg = os.path.join(self.tmp, "config.json")
        with open(CFG) as fh:
            c = json.load(fh)
        c["paper"] = False
        with open(cfg, "w") as fh:
            json.dump(c, fh)
        none = os.path.join(self.tmp, "none.json")
        code, text = run(ticket, ["show", "--orders", ORDERS, "--config", cfg, "--risk", none, "--state", none,
                                  "--now", "2026-12-15 09:37"])
        self.assertIn("LIVE ACCOUNT, REAL MONEY, Zerodha Kite", text)
        self.assertIn("Claude will call Kite's place_order twice", text)
        self.assertIn("NOT READY", text)                             # no risk check on file
        self.assertEqual(ticket.ny_iso(DT(2026, 12, 15, 4, 7)), "2026-12-15T09:37:00+05:30")


class Filings(IndiaCase):
    def test_nse_announcements(self):
        with open(os.path.join(IN, "news", "nse-ann-RELIANCE.json"), "rb") as fh:
            items = news.parse_nse_announcements(fh.read(), "RELIANCE")
        self.assertEqual(len(items), 2)
        top = items[0]
        self.assertEqual(top["title"], "Reliance Industries Limited: Outcome of Board Meeting")
        self.assertTrue(top["important"])
        self.assertEqual(top["time"], datetime.datetime(2026, 12, 15, 2, 35, 10, tzinfo=datetime.timezone.utc))
        self.assertFalse(items[1]["important"])

    def test_news_cli_offline(self):
        code, text = run(news, ["--market", "IN", "--tickers", "RELIANCE", "--offline", os.path.join(IN, "news"),
                                "--now", "2026-12-15T05:00:00Z", "--no-moves", "--dry-run",
                                "--state", os.path.join(self.tmp, "s.json")])
        self.assertEqual(code, 0)
        self.assertIn("! 2026-12-15 08:05 IST  RELIANCE    NSE filing", text)

    def test_results_pick_consolidated_and_read_the_quarter(self):
        folder = os.path.join(IN, "results")
        with open(os.path.join(folder, "nse-results-RELIANCE.json")) as fh:
            rows = json.load(fh)
        picked = facts.pick_filings(rows, quarters=5)
        self.assertEqual([p["toDate"] for p in picked][:2], ["30-Sep-2026", "30-Jun-2026"])
        self.assertTrue(all(p["consolidated"] == "Consolidated" for p in picked))
        with open(os.path.join(folder, "INDAS_4.xml"), "rb") as fh:
            x = facts.parse_xbrl(fh.read(), datetime.date(2026, 9, 30))
        # the segment fact (1) and the year-to-date fact (999) are skipped
        self.assertEqual((x["revenue"], x["net_income"], x["eps_diluted"]), (2.7e12, 2.2e11, 16.3))

    def test_results_cli(self):
        code, text = run(facts, ["RELIANCE", "--market", "IN", "--offline", os.path.join(IN, "results"),
                                 "--quarters", "5", "--config", os.path.join(self.tmp, "none.json")])
        self.assertEqual(code, 0)
        self.assertIn("Rs crore except EPS, consolidated results", text)
        self.assertIn("2026-09-30  Quarter              270,000   +12.5%", text)


if __name__ == "__main__":
    unittest.main()

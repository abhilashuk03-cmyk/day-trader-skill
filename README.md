# The Day Trader skill

11 Claude skills for day trading: scan thousands of charts, track breaking news, time every entry and exit, and replay every outcome before you risk a dollar.

> **This is a fork** of [Jakeschincariol/day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill)
> that adds **Indian stocks (NSE / BSE)**: IST hours and NSE holidays, the NSE
> stock list and Nifty indexes, NSE tick sizes, Indian intraday charges in
> every max loss, NSE filings and results, and Zerodha Kite order tickets.
> The US mode works exactly as upstream. See [Indian stocks](#indian-stocks-nse--bse).

Free, MIT, no signup, no API key. The tools are plain Python that read free
public data: Yahoo Finance charts, Nasdaq Trader's symbol lists, SEC EDGAR
and the House Clerk in the US; the NSE's stock lists, announcements and
results filings in India.

## What it does

It is a study and discipline kit, not a prediction machine. Each skill is a
short instruction file plus a small Python tool, and each one saves its result
in a `trader/` folder for the next:

```
scanner -> news -> entry -> exit -> timemachine -> budget -> risk -> broker   (one trade)
alerts: stop, target, out by your flat-by time                               (while it is open)
news / analyst / pelosi                                                       (on a schedule)
```

1. The **scanner** reads the whole stock list and lists the charts that match a
   setup (opening-range breakouts, 20-day highs, bull flags, oversold bounces).
2. **News** shows the latest headlines and company filings for them.
3. The **entry timer** watches a setup bar by bar and says the moment it triggers.
4. The **exit planner** sets the stop, the target and the time to be out, before you buy.
5. The **Time Machine** replays the rest of the day 10,000 times from the stock's
   own recent bars, plus every past day the rule fired, and gives the honest odds.
6. The **budget manager** picks the shares so a stop-out loses no more than your
   limit (charges included in India).
7. The **risk manager** checks the order against all your rules: PASS or BLOCK.
8. The **order executor** shows a plain ticket, records your yes and gives the
   exact broker call. Paper trading is the default.
9. **Alerts** ring at the stop, the target and the close; the **earnings analyst**
   sums up a company's quarters; the **Pelosi tracker** reads US Congress trades.

And no trade goes through until you say yes. Nothing in this pack can place
an order on its own. Paper trading is the default.

> **Looking for the original Trader skill?** Copy an investor's 13F, the
> stock screener, tax lots and rebalancing live in
> [github.com/Jakeschincariol/trader-skill](https://github.com/Jakeschincariol/trader-skill).
> This repo is its day-trading sequel: the Trader skill v2.

## Install

Paste this into Claude:

```
https://github.com/abhilashuk03-cmyk/day-trader-skill

install skill
```

Or as a plugin, in Claude Code:

```
/plugin marketplace add abhilashuk03-cmyk/day-trader-skill
/plugin install day-trader-skill@day-trader-skill
```

Claude Code namespaces plugin skills, so installed as a plugin they show up as
`/day-trader-skill:trader-scanner` and so on. Copy the folders instead if you want
plain `/trader-scanner`:

```bash
git clone https://github.com/abhilashuk03-cmyk/day-trader-skill.git
cp -r day-trader-skill/trader-* ~/.claude/skills/
```

Project-local instead of global: copy the same folders into your repo's
`.claude/skills/`. No Claude Code at all? Paste any single `SKILL.md` at the
top of a chat and it runs as a mode. You lose the Python tools, but the method
works.

The tools need Python 3.8 or newer. Nothing to pip install. Check the install
with `python3 -m unittest discover -s tests` (it runs offline). In the US the
SEC tools (news filings, the analyst) ask you to identify yourself: put your
name and email in `trader/config.json` (`"sec_user_agent": "Your Name
you@example.com"`) or in the `SEC_USER_AGENT` environment variable. India
needs no key.

## The eleven

| command | job | what it does |
| --- | --- | --- |
| `/trader-scanner` | Chart Scanner | Scans thousands of charts for setups: opening-range breakouts, flags, oversold bounces. |
| `/trader-news` | News Monitor | Tracks breaking news on every stock you watch and flags what moves it. |
| `/trader-entry` | Entry Timer | Watches a setup bar by bar and tells you the moment to get in. |
| `/trader-exit` | Exit Planner | Sets your stop and your target before you enter, so you know when to get out. |
| `/trader-timemachine` | Time Machine | Replays every possible outcome of a trade before you risk a dollar: 10,000 simulated sessions plus every past time the setup fired. |
| `/trader-risk` | Risk Manager | Checks every trade against your limits and stops anything over them. |
| `/trader-budget` | Budget Manager | Sizes every position to your budget and your max loss per trade. |
| `/trader-broker` | Order Executor | Sends approved orders to your broker, paper trading by default, never without your yes. |
| `/trader-alerts` | Price Alerts | Rings when a price, a stop or the opening bell hits. |
| `/trader-analyst` | Earnings Analyst | Reads earnings reports and sums up what changed. |
| `/trader-pelosi` | Pelosi Tracker | Reads Congress's stock-trade disclosures the minute they are filed. |

## How to use it

Everything lands in a `trader/` folder in your project, and each skill reads
what the last one wrote:

```
scanner -> news -> entry -> exit -> timemachine -> budget -> risk -> broker   (one trade)
alerts: stop, target, flat by the close                                       (while it is open)
news / analyst / pelosi                                                        (on a schedule)
```

An example, the trade in the reel: Tesla, Monday October 19 2026, real data.

1. **`/trader-scanner`** at 10:15 AM ET: of the 231 charts in the reel's
   scan, 42 had closed above their 15-minute opening range. TSLA is one: range 354.47 to 362.18,
   the 10:10 candle closed at 364.18, 0.55 % over the top.
2. **`/trader-news`**: the morning's TSLA headlines, in New York time
   ("Tesla-SpaceX Merger Mania Strikes Wall Street Ahead of Earnings", 8:04,
   tagged earnings and deal). Tesla reports this week: a day trade is out
   before the close, so it is not exposed to the report.
3. **`/trader-entry`** watched TSLA bar by bar. At 10:12 it said waiting (the
   10:10 bar was still forming). At 10:15 it said triggered: the first
   5-minute close above the range, 364.18.
4. **`/trader-exit`** set the plan before the entry: stop at the range's
   midpoint, 358.32, so 5.86 a share at risk; target one times that risk,
   370.04; flat by 3:55 PM either way.
5. **`/trader-timemachine`** replayed the rest of the day 10,000 times, each
   5-minute candle drawn from TSLA's own candles at that time of day over the
   previous 59 sessions (seed 19, so anyone can repeat it): target first
   29.4 %, stop first 25.5 %, still open at the close 45.1 %. It also re-ran
   the same rule on those 59 real sessions: it fired 33 times, 13 hit the
   target, 15 the stop, 5 neither. Its verdict: close to a coin flip. That is
   the point of looking before you risk a dollar.
6. **`/trader-budget`** with a $5,000 account and a $50 max loss per trade:
   50 / 5.86 = 8 shares ($2,913.44). If the stop fills at 358.32, the loss is
   $46.88. It writes one bracket order: buy 8 TSLA, stop-loss 358.32,
   take-profit 370.04.
7. **`/trader-risk`** checks it against your limits: the max loss, the daily
   loss limit, trades per day, reward to risk, the entry window, position
   size and cash. PASS or BLOCK, with the reason.
8. **`/trader-broker`** shows you the ticket in plain words. You type yes for
   that exact order. Claude calls your brokerage connector (Alpaca's MCP
   server, paper account by default), and Claude's own "Allow once / Deny"
   card asks you one more time.
9. **`/trader-alerts`** rings on the stop, the target and at 3:55 PM to
   flatten whatever is still open.

## The tools

All standard-library Python. The data tools read public endpoints and are
polite about it.

```bash
python3 trader-scanner/scan.py universe                                # ~5,900 US stocks, Nasdaq Trader
python3 trader-scanner/scan.py daily                                   # pre-market setups, whole universe
python3 trader-scanner/scan.py orb --at 10:15                          # opening-range breakouts so far
python3 trader-news/news.py --tickers TSLA --hours 12                  # headlines, 8-Ks, today's move
python3 trader-entry/entry.py check TSLA --setup orb                   # waiting / triggered / expired
python3 trader-entry/entry.py watch TSLA --every 30                    # bar by bar until it triggers
python3 trader-exit/exit.py plan --stop or-mid --target 1R --write     # -> trader/plan.json
python3 trader-timemachine/timemachine.py run --write                  # 10,000 replays + the history
python3 trader-budget/size.py --write                                  # -> trader/orders.json
python3 trader-risk/check.py                                           # PASS / BLOCK per order
python3 trader-broker/ticket.py show                                   # the tickets, READY or not
python3 trader-alerts/alerts.py add --from-plan                        # stop, target, flat by close
python3 trader-alerts/alerts.py check                                  # rings what hit, once
python3 trader-analyst/facts.py TSLA                                   # quarters, growth, EPS
python3 trader-pelosi/ptr.py index --member pelosi                     # her PTRs this year
```

```bash
python3 -m unittest discover -s tests -v
```

The tests run offline, on fixtures cut from real data: TSLA's 5-minute bars
for the 60 days to October 19 2026, the 10:15 AM opening-range scan, Yahoo's
TSLA headlines that morning, the House Clerk's 2026 index, real PTR text and
real XBRL facts. They reproduce every number in the example above.

## Indian stocks (NSE / BSE)

Every skill also works on Indian stocks. US stays the default; switch with
`"market": "IN"` in `trader/config.json`, `--market IN` on any tool, or
`TRADER_MARKET=IN`.

### Quick start

1. Make a working folder and give it the India config. The tools read and
   write `trader/` in the folder you run them from.

   ```bash
   mkdir -p ~/trading/trader && cd ~/trading
   cp /path/to/day-trader-skill/trader-budget/config.example.in.json trader/config.json
   ```

2. Edit `trader/config.json`: your `budget` and `max_loss_per_trade_inr`, in
   rupees. Keep `"paper": true`.
3. Build the stock list once a week, and check the clock:

   ```bash
   S=/path/to/day-trader-skill
   python3 $S/trader-scanner/scan.py universe --index nifty500
   python3 $S/trader-alerts/alerts.py clock          # NSE OPEN or closed, in IST
   ```

   If the NSE refuses the download, save `ind_nifty500list.csv` (or
   `EQUITY_L.csv`) from nseindia.com in a browser and run
   `universe --index nifty500 --offline FOLDER`.
4. Trade on paper for a few weeks. In Claude, just ask: "scan NSE for
   opening-range breakouts", "plan an entry on RELIANCE", "replay it", "size it".
5. Only then, if you want, connect Zerodha (below) and set `"paper": false`.

### What changes

| | US (default) | India (`"market": "IN"`) |
| --- | --- | --- |
| Stock list | Nasdaq Trader's directories | NSE's EQUITY_L.csv (EQ series), or `--index nifty500` and the other Nifty lists |
| Tickers | TSLA, BRK.B | RELIANCE, M&M, BAJAJ-AUTO (Yahoo: RELIANCE.NS; give RELIANCE.BO for the BSE) |
| Session | 9:30 to 4:00 PM ET, 78 bars | 9:15 to 3:30 PM IST, 75 bars, one clock all year |
| Holidays | NYSE 2026 and 2027 | NSE 2026 (check nseindia.com for 2027) |
| Default window | entries 09:45 to 15:30, flat by 15:55 | entries 09:30 to 14:45, flat by 15:10 (brokers square off MIS from about 3:12 to 3:25 PM) |
| Prices | cents | NSE tick sizes: 0.01 under Rs 250, then 0.05, 0.10, 0.50, 1.00, 5.00 |
| Costs in the max loss | none | brokerage, STT, exchange, SEBI, stamp duty, GST (your broker's rates in `"charges"`) |
| News | Yahoo headlines + SEC 8-Ks | Yahoo headlines + NSE corporate announcements |
| Earnings | SEC XBRL company facts | NSE quarterly results (Ind AS XBRL), rupees crore |
| Broker | Alpaca (paper) or IBKR | Zerodha Kite MCP: an MIS entry, then a stop-loss order; the target is an alert |
| Pelosi Tracker | yes | US only |

### The walk-through

The same walk-through for an Indian stock (the tests replay it offline on
`tests/fixtures/india`, a synthetic RELIANCE session, not real prices):

```bash
python3 trader-scanner/scan.py universe --market IN --index nifty500
python3 trader-scanner/scan.py orb --market IN --at 10:15
python3 trader-entry/entry.py check RELIANCE --market IN --write
python3 trader-exit/exit.py plan --market IN --target 1R --write        # stop on the NSE tick, flat by 15:10
python3 trader-timemachine/timemachine.py run --market IN --until 15:10
python3 trader-budget/size.py --market IN --write                       # charges counted in the max loss
python3 trader-risk/check.py --market IN
python3 trader-broker/ticket.py show --market IN                        # Kite place_order calls
```

### Zerodha Kite

Add Zerodha's official MCP server to Claude Desktop and set its order tools
(place_order, modify_order, cancel_order) to "Needs approval":

```json
{"mcpServers": {"kite": {"command": "npx", "args": ["mcp-remote", "https://mcp.kite.trade/mcp"]}}}
```

Two things differ at the broker. Kite has no paper account, so with
`"paper": true` nothing goes to Zerodha and you record simulated fills. And
Kite has no bracket order for stocks, so the stop-loss order goes in after the
entry fills and the target is an alert: when it rings, cancel the stop-loss,
then flatten. Never leave two sells resting for the same shares.

## Fine print

**Not financial advice.** This is software that reads public data and does
arithmetic. It does not know your situation and it cannot see the future.
Most people who day trade lose money. You can lose money. Decide for
yourself, and talk to a licensed professional if you need advice.

**No trade goes through until you say yes.** Only `/trader-broker` can lead to
an order, and only after `/trader-risk` passes that exact order and you type
yes for it in the chat. Set your brokerage tool to "Needs approval" in Claude
(Customize, Connectors, tool permissions), never "Always allow", so Claude's
own "Allow once / Deny" card is a second check. No options, margin, short
selling or leverage unless you turn them on.

**Paper first.** `"paper": true` is the default in `config.example.json`, and
Alpaca's MCP server defaults to its paper account. Keys live in environment
variables, never in the chat.

**The Time Machine is a simulation, not a prediction.** It is built from the
stock's own last 60 days of 5-minute bars. The future can do things those 60
days never did: an earnings report, a halt, a headline. Treat its odds as a
reality check, never as a promise.

**A stop is a plan, not a guarantee.** In a fast market or across a gap, a
stop order can fill well past its price. The max loss shown is the loss at
the stop price.

**The data is free and unofficial.** Yahoo Finance's chart endpoint is not an
official API: it can lag, change or rate-limit you. The scanner and the entry
timer read 1-minute or 5-minute bars, not every tick. Check anything that
matters against your broker before you act on it.

**Day-trading rules.** FINRA removed the $25,000 pattern-day-trader minimum
on June 4, 2026 (Regulatory Notice 26-10), and brokers may phase the change
in until October 20, 2027, so yours may still apply the old rule. If it does,
set `"pdt_guard": true` and `/trader-risk` counts your day trades.

**India.** A SEBI study of FY 2022-23 found that 7 in 10 individual intraday
traders in the equity cash segment lost money, before counting their time.
Charges are a real part of that: on a small move they can take a large share
of the gain, which is why the sizer shows them. SEBI also has rules for retail
algorithmic trading through broker APIs; check what your broker allows before
you let any tool send orders. The NSE website limits scripts and its data
terms apply to what you download.

**Congress's trades are public, not inside information.** Members must disclose
trades over $1,000 within 45 days (the STOCK Act). The Pelosi skill reads those
public filings the minute they post.

**Taxes.** Day-trading gains are short-term gains, and frequent trading makes
wash sales likely. Nothing here is tax advice.

## Files

```
trader-scanner/     SKILL.md, scan.py
trader-news/        SKILL.md, news.py
trader-entry/       SKILL.md, entry.py
trader-exit/        SKILL.md, exit.py
trader-timemachine/ SKILL.md, timemachine.py
trader-risk/        SKILL.md, check.py
trader-budget/      SKILL.md, size.py, config.example.json, config.example.in.json,
                    targets.example.json
trader-broker/      SKILL.md, ticket.py, claude_desktop_config.example.json
trader-alerts/      SKILL.md, alerts.py, alerts.example.json
trader-analyst/     SKILL.md, facts.py, metrics.example.json
trader-pelosi/      SKILL.md, ptr.py
tests/              unittest suite + offline fixtures (tests/fixtures/india: synthetic NSE data)
```

MIT. Made by [Jake Schincariol](https://opusjake.ai).

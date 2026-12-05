# PayfoxXGamer Bot

`PayfoxXGamer Bot` is a Windows-friendly local tool for read-only SportyBet slip
screening and fixture browsing. It provides advice only and never logs in to SportyBet
or places bets.

## Safety

- Default mode is Paper Mode.
- No SportyBet username, password, or payment data is requested or stored.
- The optional football-data.org API token is stored locally in `.env`; it is not a
  SportyBet login credential and must not be shared or committed.
- Only public SportyBet pages are used; private APIs and login flows are not reversed
  or bypassed.
- The site never places bets. Stake calculations are paper-mode estimates only; 30
  resolved win/loss records are shown as a review checkpoint, not permission to bet.
- A 100/100 score means the configured mathematical and safety rules passed. It is not
  a guarantee.

## Folder structure

```text
PayfoxXGamer Bot/
  main.py
  requirements.txt
  .env.example
  README.md
  assets/
    payfoxxgamer-logo.png
  src/
    __init__.py
    chat_assistant.py
    cli.py
    config.py
    db.py
    football_data.py
    llm.py
    math_models.py
    scraper.py
    slip_fixer.py
    twitter_monitor.py
  tests/
    test_math_models.py
    test_slip_fixer.py
    test_chat_parser.py
    test_db.py
    test_football_data.py
  screenshots/
```

## Setup on Windows

Use Python 3.13 or a compatible 3.x version:

```powershell
cd "C:\Users\abdul\OneDrive\Documents\PayfoxXGamer Bot"
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
py -m playwright install chromium
Copy-Item .env.example .env
py main.py --help
```

To enable the free football-data.org fixture feed, register for an API token at
<https://www.football-data.org/client/register> and add it to `.env`:

```text
FOOTBALL_DATA_API_KEY=your_token_here
```

Restart the app after editing `.env`. Never paste the token into chat or commit `.env`.
The free tier covers 12 listed competitions and provides delayed scores/fixtures;
it does not include bookmaker odds or advanced match statistics. See the provider's
[coverage](https://www.football-data.org/coverage) and [pricing](https://www.football-data.org/pricing)
before relying on it; plans and coverage can change.

## Commands

```powershell
py main.py --chat
py main.py --code G5Z38T
py main.py --pick-today
py main.py --pick-tomorrow
py main.py --pick-hours 6
py main.py --live-watch
py main.py --record-result
py main.py --performance
```

The historical `--pick-*` command names now display fixture listings from the free
feed; they do not generate betting recommendations. Use a verified-data CSV if you
want the existing model-based candidate screening.

## Local website

Start the local web interface:

```powershell
py -m pip install -r requirements.txt
py app.py
```

Open <http://127.0.0.1:5000>. This is local-only; it is not publicly hosted.

The browser UI includes Slip Checker, Chat Assistant, Match Finder, and Live Scanner.
You can paste booking codes in Slip Checker or Chat Assistant. A model-estimated
whole-slip probability is shown only when complete, verified statistics are available
for every selection's exact market; otherwise the probability is unavailable. Odds
are displayed separately and are not used as win probabilities. Combined model
probability assumes selections are independent and is not a guarantee. A YES means
the configured screening checks passed; a NO means a check failed or required data
is missing, not that a selection is certain to lose.
The web Chat Assistant works without paid AI API keys. It accepts uploaded or pasted
screenshots through the compact composer and reads them locally; image previews remain
visible in the conversation. A visible booking code triggers a public SportyBet scan.
Google links for OCR'd matches open manual searches and are not results fetched
or verified by this app. The assistant labels unavailable statistics instead of
inventing them. AI-provider-backed research is not enabled in the chat interface.

The CLI chat menu supports:

1. Fix My Slip & Re-Scan
2. Custom Game Finder
3. Stake & Bankroll Advisor
4. AI Match Feedback & Scouting
5. Live Match Scanner (score-only free feed)
6. Record result
7. Performance
8. Quit

Natural-language requests are also accepted, including "scan live games right now and
show me 5 matches", "games today", and "how much should I stake on this game".
The free football-data.org feed lists fixtures and delayed live scores only; it does
not generate betting picks.

## Data entry fallbacks

Match Finder and Live Scanner accept an optional CSV export when the automatic
football-data.org feed is unavailable. Finder CSVs need:

```text
match,market,pick,odds,status,probability,data_complete,kickoff
```

Live CSVs need:

```text
match,market,pick,odds,status,probability,data_complete,minute,score
```

Probabilities are decimals from 0 to 1, odds are decimal odds, `data_complete` must
reflect your verified source data, and kickoff timestamps without a timezone are
treated as Nigeria time (UTC+1). The app computes the edge from the supplied model
probability and odds; it does not verify claims in an imported CSV. Live selections
only qualify when the selected home/away side is actually ahead and the remaining
minute, odds, and edge rules pass.

The free fixture feed powers upcoming fixture and delayed live-score listings for its
supported European competitions. Those listings are not betting picks. The API's
free plan does not supply SportyBet odds or the advanced statistics needed for
independent yes/no slip recommendations. Booking-code scans can also retrieve public
ESPN men's NCAA basketball schedules, recent full-game scoring form, and game-period
and final scores when the matchup is found. This integration is basketball-only and
does not cover the other sports shown in the UI, lineups, injuries, or every market.
The retrieved scores are factual context, not a calibrated prediction, so NCAA
basketball scans still show model probability as unavailable and do not recommend YES.
The source is ESPN's publicly accessible NCAA men's basketball site API:
<https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball>.
Screenshot OCR runs locally and can list possible booking codes and visible selections
for manual checking. You can check a candidate code against its public slip; an
independent model probability appears only when complete, verified statistics exist
for every selection's exact market. OCR cannot verify
current markets or generate a SportyBet booking code. Recreate a verified slip on
SportyBet yourself and use its share-slip option to obtain a code.

On Windows, install Tesseract for screenshot OCR with:

```powershell
winget install --id UB-Mannheim.TesseractOCR --exact --source winget
```

Restart the app after installation. The app checks the standard Tesseract install
locations if the executable is not on `PATH`.

Public-post codes can be checked by pasting text manually. Automatic Twitter/X
monitoring is not enabled. Optional AI keys are used only by the legacy feedback
endpoint and CLI feedback feature; they are not called by the web Chat Assistant.

No picks are invented when verified odds and match statistics are unavailable.

## Coverage of the sports shown in the SportyBet screenshots

The sport names in the SportyBet menu are categories, not a fixture list. The
screenshots do not identify specific matches, competition IDs, dates, or betting
markets, so they cannot be used to retrieve a complete set of game statistics.

| Category | Public data that can be identified | Current bot coverage |
| --- | --- | --- |
| Football | [football-data.org](https://www.football-data.org/coverage) lists selected competitions; its free tier is fixtures and delayed scores, while its statistics add-on is paid. | Connected for limited fixture/score listings only. |
| Basketball | ESPN's public NCAA men's basketball site API exposes schedules, scores, and game summaries. | Connected for NCAA men's basketball scoring context; no calibrated prediction. |
| Baseball | [MLB Stats API](https://statsapi.mlb.com/api/v1/sports) exposes MLB and some listed affiliated/international competitions. | Connected for MLB schedules, scores, and recent run form when teams match; coverage is not every baseball league and no calibrated prediction is available. |
| Ice Hockey | NHL's public [score feed](https://api-web.nhle.com/v1/score/now) and [schedule feed](https://api-web.nhle.com/v1/schedule/now) cover NHL games. | Connected for NHL schedules, scores, and recent goal form when teams match; coverage is not every hockey league and no calibrated prediction is available. |
| Tennis | [ATP](https://www.atptour.com/en/stats), [WTA](https://www.wtatennis.com/stats), and [ITF](https://www.itftennis.com/en/itf-tours/) publish selected tour results/statistics; ATP access was blocked during this check and no universal free public API for all tours was verified. | Not connected. |
| Cricket | [Cricsheet](https://cricsheet.org/downloads/) offers downloadable historical ball-by-ball data for covered competitions; it is not a universal live fixture API and documents withheld matches. | Not connected. |
| MMA | [UFCStats](http://ufcstats.com/statistics/events/completed) publishes historical UFC fight statistics. | Not connected; does not cover all MMA promotions. |
| Dota 2 | [OpenDota](https://docs.opendota.com/) provides a public community API based on available Dota data; it is not Valve's official API. | Not connected. |
| League of Legends | Riot's [official developer API](https://developer.riotgames.com/docs/portal) requires a developer account/key and compliance with Riot policies. | Not connected; no key is stored or requested in chat. |
| Table Tennis | [ITTF](https://www.ittf.com/) publishes competition information; no universal public match-stat API was verified. | Not connected. |
| Handball | [IHF](https://www.ihf.info/competitions) publishes selected competition schedules/results; no universal public match-stat API was verified. | Not connected. |
| Volleyball | [FIVB](https://www.fivb.com/) publishes selected competition information; no universal public match-stat API was verified. | Not connected. |
| American Football | [NFL stats](https://www.nfl.com/stats/team-stats/) expose season/team statistics on the web; coverage does not include every national and college competition, and no universal open API was verified. | Not connected. |
| Darts | [PDC](https://www.pdc.tv/) publishes selected tournament information; no universal public statistics API was verified. | Not connected. |
| Boxing | [World Boxing](https://worldboxing.org/) and individual sanctioning bodies publish selected competition records; no single public source covers all professional bouts and promotions. | Not connected. |
| Badminton | [BWF](https://bwfbadminton.com/) publishes selected tournament information; no universal public statistics API was verified. | Not connected. |
| Beach Volleyball | [FIVB](https://www.fivb.com/) publishes selected competition information; no universal public match-stat API was verified. | Not connected. |
| Futsal | [FIFA](https://www.fifa.com/tournaments/mens/futsalworldcup) publishes selected tournament results; no universal public match-stat API was verified. | Not connected. |
| Rugby | [World Rugby](https://www.world.rugby/tournaments/fixtures-results) publishes selected competition fixtures/results; no universal public statistics API was verified. | Not connected. |
| Snooker | [World Snooker Tour](https://www.wst.tv/tournaments/) publishes selected tournament information; no universal public statistics API was verified. | Not connected. |
| Basketball 3x3 | [FIBA 3x3](https://about.fiba.basketball/en/our-sport/3x3-basketball) covers official 3x3 competitions; no universal public statistics API was verified. | Not connected. |
| Counter-Strike | Valve's [Steam Web API](https://developer.valvesoftware.com/wiki/Steam_Web_API) is not a comprehensive professional-tournament statistics feed; third-party tournament data has separate coverage/terms. | Not connected. |
| vFootball, eFootball, eBasketball, eIce Hockey | These are operator/game-provider simulations; event generation and records are provider-specific rather than independently verifiable real-world sports data. | No independent verified source connected. |

Public schedules, scores, and short recent-form samples are evidence, not a
validated probability model. The bot must not convert them or bookmaker odds into a
model win chance, and it must not return YES merely because a feed responded. Each
provider needs competition/market coverage checks and an independently evaluated,
out-of-sample model before it can support a probability recommendation.


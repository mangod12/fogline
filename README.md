# Fogline

Which departure window keeps you out of the fog.

Every December and January, north India loses its mornings. A driver leaves at
the usual hour and meets 60 metres of visibility somewhere past the city, and
the pile-ups follow. The forecast already knows roughly when and where the fog
will sit. Fogline turns that into a departure time: it samples the driving route
every 15 km, pulls the hourly visibility for each sample, and works out what you
would actually drive through at each hour you could leave.

Real output for Delhi to Agra on 23 December 2026, from the command line:

```
Delhi, National Capital Territory of Delhi  ->  Agra, Uttar Pradesh   2026-12-23
204.1 km, about 154 min at 79.5 km/h, 15 points sampled

  03:00        60 m  dense fog   ###################
  04:00        60 m  dense fog   ###################
  05:00        60 m  dense fog   ###################
  06:00        60 m  dense fog   ###################
  07:00        60 m  dense fog   ###################
  08:00        60 m  dense fog   ###################
  09:00        80 m  dense fog   ##################
  10:00       120 m  dense fog   #################
  11:00       140 m  dense fog   ################
  12:00      1020 m  haze        #########
  13:00      1460 m  haze        #######

RECOMMENDATION
  Leave at 10:30, or later if you can: no departure between 04:00 and 11:00 misses the fog, but 10:30 meets the least of it, 15 km of the route under 1 km, the worst patch near km 22 at 660 m around 10:47. The corridor clears from about 12:00, so leaving after that is better still.
```

## Run it

```bash
python3 -m fogline.cli --from Delhi --to Agra --date 2026-12-23
python3 -m fogline.cli --from Delhi --to Agra --date 2026-12-23 --json
python3 -m fogline.server            # http://127.0.0.1:8781/  the same page the Lambda serves
python3 -m unittest discover -s tests -t .    # 30 tests, all offline
```

Python 3.10+, standard library only. No API keys, no accounts, no dependencies.

## How it works

- `fogline/geo.py` turns place names into coordinates (Open-Meteo geocoding).
- `fogline/route.py` fetches the driving route (OSRM) and resamples it into a
  point every 15 km, so a 200 km drive is 15 questions about fog rather than one.
- `fogline/weather.py` asks Open-Meteo for hourly visibility, temperature, dew
  point, wind and precipitation at every sample, in batches of ten points.
- `fogline/risk.py` turns one hour at one point into a band and a score. The
  band comes from the visibility itself, in the categories forecasters use:
  dense fog under 200 m, fog under 500 m, shallow fog under 1 km, haze under
  4 km. The score adds dew point spread, wind and rain, and exists only to rank
  hours against each other.
- `fogline/planner.py` walks the route for each candidate departure from 04:00
  to 11:00 in half-hour steps, reads the forecast for the hour you would reach
  each stretch, and totals how many kilometres of the drive would be under
  200 m and under 1 km. The best departure is the one with the least of both.
- `fogline/metar.py` reads the METAR observation from airports near each end of
  the route, which is the closest thing to a roadside visibility reading that is
  free and public.
- `fogline/web.py` renders the page as HTML with no JavaScript.
- `fogline/cache.py` caches a corridor's forecast for 30 minutes, so a popular
  link does not become a load test on somebody else's free server.

## On AWS

Two ways, both free tier at demo traffic:

```bash
python3 deploy/deploy.py --dry-run            # what it would create
python3 deploy/deploy.py --region ap-south-1  # table, role, function, public URL
```

or `sam build && sam deploy --guided` with `template.yaml`.

The shape: one Lambda behind a Function URL (no API Gateway to pay for), a
DynamoDB table with 5 RCU / 5 WCU for the cache, and nothing else. No NAT
gateway, no always-on database, nothing that bills while idle.

**Status: not deployed.** No AWS account exists for this project yet, so what is
tested is the code and the template, and `--dry-run` walks the whole path
without creating anything. When an account exists, the deploy is one command.

## Limits, stated plainly

- Visibility is model output from Open-Meteo, not a road sensor. It is good at
  "the whole corridor is fogged in until 11" and bad at "this 3 km stretch is
  worse than the one before it".
- The route is sampled every 15 km. Fog between two samples is invisible to this
  tool, and the worst patches are often exactly there.
- Speed is the route's own estimate, held constant. Real drives slow down in
  fog, which means you meet the next stretch later than the plan says. The
  half-hour departure grid is coarse on purpose: this picks a window, not a
  minute.
- Airport observations are a runway's view, not a highway's. They are context.
- No traffic, no diversions, no live road closures, no chain-control advisories.
- The score is a transparent heuristic, not a calibrated probability. Nothing
  here has been validated against measured fog-related crash data, and it is
  advice, not a guarantee.

## Data

Open-Meteo forecast and geocoding, OSRM routing, and aviationweather.gov METARs.
All free and keyless, so the repo runs for anyone who clones it. Please be kind
to them; the cache exists for that reason.

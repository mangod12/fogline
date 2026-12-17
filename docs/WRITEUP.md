# Fogline: which departure window keeps you out of the fog

Winter Hacks 2026 submission. Repo: https://github.com/mangod12/fogline

## The problem

North India loses December and January to fog. On the Delhi-Agra run alone,
drivers leave at their usual hour and meet 60 metres of visibility somewhere
past Mathura, and the pile-ups follow. The information to avoid that mostly
exists already: visibility is forecast hours ahead, in hourly steps, for
anywhere you can name a coordinate. What nobody does is turn it into the one
thing a driver needs, which is a departure time.

Weather apps answer "what is the weather at my destination". That is the wrong
question. A driver does not experience the destination's weather; they
experience the worst stretch they cross, at the hour they cross it. Fogline
answers that question.

## What it does

You give it two places and a date. It fetches the driving route, samples it
every 15 km, pulls hourly visibility, dew point, temperature, wind and rain for
every sample, then walks the drive for each departure from 04:00 to 11:00 in
half-hour steps, reading the forecast for the hour you would reach each stretch.
For each candidate it totals how many kilometres of the drive would be under
200 m and under 1 km, and it recommends the departure with the least of both.

On Delhi to Agra for 23 December 2026, a real run against live data:

```
Leave at 10:30, or later if you can: no departure between 04:00 and 11:00 misses the fog, but 10:30 meets the least of it, 15 km of the route under 1 km, the worst patch near km 22 at 660 m around 10:47. The corridor clears from about 12:00, so leaving after that is better still.
```

The 04:00 departure on the same day drives 204 km of a 204 km route under 200 m
of visibility. The 10:30 departure drives none of it under 200 m. That gap is
the whole product.

The page shows the corridor hour by hour, every departure side by side, and the
METAR observation from the airports at each end, so the advice can be checked
against what a runway is reporting right now.

## Why it is built the way it is

The unit of analysis is a stretch of road at an hour, not a place at a time.
That is why the route is resampled into points and why the departure time is the
variable being solved for.

- The band words come from the visibility itself, in the categories forecasters
  use (dense fog under 200 m, fog under 500 m, shallow fog under 1 km, haze
  under 4 km). The score next to it adds dew point spread, wind and rain, and
  exists only to rank hours against each other. A label never disagrees with the
  number beside it.
- Forecast calls are batched ten points at a time, because Open-Meteo takes
  comma-separated coordinates. A 200 km corridor costs two requests, not fifteen.
- A corridor plan is cached for 30 minutes in DynamoDB. The data sources are
  free and keyless, which means they are somebody else's server; a shared link
  should not become a load test.
- METAR observations are never cached. "Right now" has to mean right now.

## On AWS

One Lambda behind a Function URL, one DynamoDB table for the cache, nothing
else. No API Gateway, no NAT gateway, no always-on database: at demo traffic
this sits entirely inside the free tier and does not bill while idle.

`deploy/deploy.py` deploys with boto3 alone (table, IAM role, function, public
URL, idempotent, with a `--dry-run`), and `template.yaml` does the same through
SAM for anyone who prefers it.

Status, plainly: it is not deployed, because there is no AWS account behind this
project yet. The code and the template are tested, the dry run walks the entire
path without creating anything, and the deploy is one command once an account
exists. I would rather say that than show a screenshot of something that does
not exist. The handler serves the same HTML the local server
does, so there is one rendering path, not two.

## What is not there

- Visibility is model output, not a road sensor. It is good at "the whole
  corridor is fogged in until 11" and bad at "this 3 km stretch is worse".
- The route is sampled every 15 km. Fog between two samples is invisible, and
  the worst patches are often exactly there.
- Speed is the route's estimate held constant. Real drives slow in fog, so you
  meet the next stretch later than the plan says. The half-hour grid is coarse
  on purpose: this picks a window, not a minute.
- No traffic, no diversions, no chain-control advisories.
- The score is a transparent heuristic, not a calibrated probability, and
  nothing here is validated against crash data. It is advice.

## Run it

```bash
python3 -m fogline.cli --from Delhi --to Agra --date 2026-12-23
python3 -m fogline.server
python3 -m unittest discover -s tests -t .
```

30 tests, all offline against recorded fixtures. Standard library only.

# Winter Hacks submission, ready to paste

Everything the form is likely to ask for, written out so the entry takes a
minute on the morning of 20 December.

**Team:** Fogline (code RKA83N)

**Project name:** Fogline

**Tagline (60 chars):** Which departure window keeps you out of the fog.

**Short description (~150 words):**

North India loses its mornings to fog. Drivers leave at the usual hour and meet
sixty metres of visibility somewhere past the city, and the pile-ups follow.
Fogline answers the question a weather app cannot: not what the destination's
weather is, but what the worst stretch of your drive will look like at the hour
you reach it. Give it two places and a date. It fetches the driving route,
samples it every 15 km, pulls hourly visibility, dew point, wind and rain for
every sample, and walks the drive for each departure from 04:00 to 11:00,
reading the forecast for the hour you would reach each stretch. It then names
the departure that puts the least of the route under fog, and the live airport
METARs let you check the advice against what a runway is reporting right now.

**Built with:** Python 3 standard library, Open-Meteo forecast and geocoding,
OSRM routing, aviationweather.gov METARs, AWS Lambda, DynamoDB, Function URL.

**Links:**

- Repo: https://github.com/mangod12/fogline
- Writeup: https://github.com/mangod12/fogline/blob/master/docs/WRITEUP.md
- Deploy in five minutes: https://github.com/mangod12/fogline/blob/master/docs/DEPLOY-5-MINUTES.md
- Demo video: attached / linked on submission (86 seconds)

**AWS status, stated honestly:** the Lambda, DynamoDB cache table, IAM role and
public Function URL are written, tested and deployable with one command
(`python3 deploy/deploy.py`), and `--dry-run` walks the whole path without
creating anything. It is not deployed yet, so the video shows it running
locally with the deploy shown as a dry run. Everything runs inside the free
tier at demo traffic.

**What is real and what is not:**

- Real: the route, the forecast, the fog scoring, the departure search, the
  METAR observations, the page, the tests (34, all offline against recorded
  fixtures).
- Not real: it has never been deployed to an AWS account, and the visibility is
  model output rather than a road sensor. Fog between two samples is invisible
  to it.

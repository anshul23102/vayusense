# Refreshing the data

The data is rebuilt from the public OpenAQ archive with one command:

```bash
python -m vayudata.build
```

It downloads only files it does not already have (into `data/raw/`, not committed), then
rebuilds `data/processed/` from scratch. A change in what the feed publishes (an unknown unit,
or many sensors changing scale at once) stops the build before anything is written.

After a rebuild:

```bash
pip install -r requirements.txt -r ml/requirements-ml.txt   # on Linux: -r ml/requirements-ml.lock
python -m ml.train_transformer   # retrain the Transformer
python -m vayucast.weather        # past and upcoming weather forecasts, CAMS (into data/external/)
python -m ml.bench               # regenerate the forecasts and their scores
python -m vayuanalysis.run       # changes, bad spells, early warnings
python -m ml.freshness           # exits 1 if anything is stale
```

`vayucast.weather` uses Open-Meteo's free tier, which limits calls per day; the first run takes
hours, later runs only refetch the current half year. Without its files `ml.bench` still runs and
leaves the weather-aware model out.

To check the weather-aware model over a whole year again:

```bash
python -m vayucast.fires
python -m vayucast.run select
python -m vayucast.run test
```

To search for new stations first: `python -m vayudata.stations`.

## The daily refresh

`.github/workflows/refresh.yml` runs these steps every night at 02:00 India time (GitHub often starts it hours late), again at 08:00 in case the
first run failed, or by hand from
the Actions tab (with "force" it publishes even without a newer day). When the archive has newer days, it publishes them without a review, but only if:

- no city and no more than 1% of the rows went missing (`vayudata.refresh_check`),
- the forecasts are complete and reach 7 days past the data (`vayudata.published check`),
- every city works on every route with the new files (`vayudata.smoke`).

The test suite is not used here: some tests expect particular days, so a good refresh could be refused
because a ranking moved. It runs on every change to the code instead.

If anything fails, nothing is published, the live site keeps its last good data, and GitHub emails
the owner. The archive runs about four days late, so a few failed nights in a row leave the site
without a forecast for tomorrow; the app says so when that happens.

The files are about 10 MB, too much to add to `main` every day. They go to the `data` branch as a
single commit that replaces the last one, and `main` gets a small commit that pins it in
`data/published.json`, which makes Render deploy. The image downloads the pinned files and checks
them against their checksums. To publish different data by hand, delete `data/published.json` and
commit the new files to `main`.

`.github/workflows/site-check.yml` asks the public site for its data, a live reading and a chat
answer once a day (`vayudata.watch`) and fails, which emails the owner, when one is missing. It also
re-enables both schedules, because GitHub turns them off after 60 days without a commit.

It does not retrain the Transformer. Run `python -m ml.train_transformer` by hand when the run's
summary says the model is stale.

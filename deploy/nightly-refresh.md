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
pip install -r requirements.txt -r ml/requirements-ml.txt
python -m ml.train_transformer   # retrain the Transformer
python -m vayucast.weather        # past and upcoming weather forecasts, CAMS (into data/external/)
python -m ml.bench               # regenerate the forecasts and their scores
python -c "from vayucast import weather; weather.fetch_observed()"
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

## The old Cloud Run job

A nightly Cloud Run Job used to run an incremental refresh script. That script and the cloud
trial that ran it are gone, so nothing refreshes by itself at present. Scheduling the build
again belongs with hosting.

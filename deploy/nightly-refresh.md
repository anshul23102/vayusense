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

## The weekly refresh

`.github/workflows/refresh.yml` runs these steps every Monday at 02:00 India time, or by hand
from the Actions tab. When the archive has newer days and the tests pass, it puts the new tables
on the `data-refresh` branch and opens a pull request (or an issue with a link, if the
repository does not let Actions open pull requests). Nothing is published until it is merged.

It does not retrain the Transformer. Run `python -m ml.train_transformer` by hand when the run's
summary says the model is stale.

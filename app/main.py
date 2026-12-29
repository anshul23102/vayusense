"""VayuSense web app — FastAPI dashboard + ADK agent chat."""
from __future__ import annotations

import io
import asyncio
import json
import logging
import os
import threading
import time
import uuid
from collections import OrderedDict, defaultdict, deque
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from functools import lru_cache
from html import escape
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Show this app's own info messages in the host's log, and only warnings from its libraries.
logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("vayusense").setLevel(logging.INFO)

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.runners import InMemoryRunner
from google.genai import types
from pydantic import BaseModel, Field

from agents.alerts import get_active_alerts, too_old
from agents import checker
from agents.agent import root_agent
from agents.model import BUSY, key_refused
from agents import more_tools, personal_advice, situation
from agents import tools as data_tools
from agents.aqi import (concentration_for, ARCHIVE_UNITS, category as aqi_category, overall_aqi,
                        pollutant_label as aqi_pollutant_label)
from agents.health_guidance import (CONDITIONS, CONDITION_LABELS, GUIDANCE, advice_level, forecast_advice,
                                    citation as health_citation)
from app import chat, cpcb_feed, live, weather

log = logging.getLogger("vayusense.main")
ROOT = Path(__file__).resolve().parent.parent
# No third-party consumes this API -- it's called only by this app's own
# frontend -- so the interactive docs/schema (/docs, /redoc, /openapi.json)
# have no legitimate audience and only hand a would-be attacker a free map
# of every endpoint, parameter, and internal model shape.
def _warm_up() -> None:
    """Do the slow first-time work before a visitor asks for it: the host sleeps when idle, and
    the feed's first download and the archive's index are what the first page waits for."""
    for step in (cpcb_feed.get_city, lambda _c: data_tools._daily_index(), lambda _c: get_active_alerts()):
        try:
            step("Delhi")
        except Exception as e:
            log.warning("warm-up step failed (%s)", type(e).__name__)


@asynccontextmanager
async def _lifespan(_app):
    threading.Thread(target=_warm_up, daemon=True).start()
    yield


app = FastAPI(title="VayuSense", lifespan=_lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=ROOT / "app" / "static"), name="static")

runner = InMemoryRunner(agent=root_agent, app_name="vayusense")


@app.middleware("http")
async def static_cache_control(request: Request, call_next):
    # StaticFiles already sends ETag/Last-Modified, but with no Cache-Control
    # header some browsers apply their own heuristic caching and skip
    # revalidation entirely -- serving a stale benchmark.png (or any other
    # regenerated asset) straight from disk cache after a redeploy, as
    # happened live during this session. must-revalidate forces a cheap
    # conditional GET (304 if unchanged) instead of trusting a stale copy.
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "public, max-age=300, must-revalidate"
    return response


# Every third-party origin this app's HTML actually loads from, enumerated by
# grepping app/templates/*.html rather than guessed -- cdn.plot.ly (charts) and
# fonts.googleapis.com/fonts.gstatic.com (webfont).
# Templates use inline <script>/style= throughout, so
# 'unsafe-inline' is required for script-src/style-src -- a stricter,
# nonce-based CSP isn't a realistic option without rewriting every template's
# inline JS, which is out of scope here; this still meaningfully restricts
# object embedding, framing, and where else content can load from.
_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' https://cdn.plot.ly; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'"
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = _CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    # Nothing in this app uses the camera, geolocation, or payment APIs --
    # explicitly deny them rather than leaving the browser's own (often
    # permissive) default in effect. Only the city pages have the chat's Speak
    # button, so only they may ask for the microphone.
    mic = "(self)" if request.url.path.startswith("/city/") else "()"
    response.headers["Permissions-Policy"] = (
        f"camera=(), microphone={mic}, geolocation=(), payment=(), usb=(), "
        "accelerometer=(), gyroscope=(), magnetometer=()"
    )
    # HTML carries the app's markup, CSS and JS inline, so a stale copy pins a
    # visitor to an old build. With no cache directive at all, browsers fall
    # back to heuristic caching and can serve that stale copy for a long time
    # (Safari is especially sticky about it). "no-cache" still lets the browser
    # keep the response, it just has to revalidate before reusing it, so this
    # costs a 304 rather than a full refetch. /static keeps its own policy.
    if response.headers.get("content-type", "").startswith("text/html"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response


class AskBody(BaseModel):
    question: str
    session_id: str | None = Field(default=None, max_length=64)
    city: str | None = Field(default=None, max_length=60)        # the page the question was asked on
    profile: str | None = Field(default=None, max_length=20)     # a key of chat.PROFILES


# Conversations live in memory, so forget the least recently used ones, and start a
# long one afresh: each turn sends the whole conversation to the model again.
MAX_SESSIONS, MAX_TURNS = 200, 20
_turns: OrderedDict[str, int] = OrderedDict()


async def _open_session(session_id: str | None):
    service = runner.session_service
    who = {"app_name": "vayusense", "user_id": "web"}
    session = await service.get_session(**who, session_id=session_id) if session_id else None
    if session is None or _turns.get(session.id, 0) >= MAX_TURNS:
        session = await service.create_session(**who, session_id=str(uuid.uuid4()))
    _turns[session.id] = _turns.pop(session.id, 0) + 1
    while len(_turns) > MAX_SESSIONS:
        oldest, _ = _turns.popitem(last=False)
        await service.delete_session(**who, session_id=oldest)
    return session


# In-process sliding-window rate limit for endpoints that trigger a real,
# billed Gemini call -- guards against a cost-bomb from unrestricted use.
# Per-process only (fine for a single instance; not a distributed limiter).
ASK_RATE_LIMIT = 8          # max requests
ASK_RATE_WINDOW = 60        # per this many seconds, per client IP
_ask_hits: dict[str, deque] = defaultdict(deque)

# Number of trusted reverse proxies in front of the app, off Render. A proxy APPENDS the connecting client's
# address to X-Forwarded-For. Everything to the left of that entry is whatever
# the client chose to send, so it must never be used as an identity: a caller
# could rotate a fake value per request and never hit the rate limit on the
# billed Gemini endpoints. Behind an extra load balancer, set this to 2.
TRUSTED_PROXY_HOPS = int(os.environ.get("VAYUSENSE_TRUSTED_PROXY_HOPS", "1"))


class AdviceBody(BaseModel):
    """In the body and not the address, so nobody's health ends up in a server log."""
    city: str = Field(max_length=60)
    who: list[str] = Field(default_factory=list, max_length=20)
    doing: str | None = Field(default=None, max_length=20)
    day: str = Field(default="now", max_length=10)
    text: str = Field(default="", max_length=situation.MAX_TEXT)


ADVICE_RATE_LIMIT = 60       # changing a button asks again, and no model is involved
_advice_hits: dict[str, deque] = defaultdict(deque)


def _client_id(request: Request) -> str:
    """Identify the caller for rate-limiting. Behind a proxy request.client.host
    is the proxy, so every caller would share one bucket. The address a TRUSTED
    proxy appended is the one to use: the TRUSTED_PROXY_HOPS-th entry counted
    from the right of X-Forwarded-For, never the left-most (client-controlled)."""
    # Render sits behind Cloudflare, which sets this header itself and discards a caller's
    # own. Render adds more proxies to X-Forwarded-For, so its last entry is not the visitor.
    if os.environ.get("RENDER") and request.headers.get("cf-connecting-ip"):
        return request.headers["cf-connecting-ip"].strip()
    parts = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    if parts:
        return parts[-TRUSTED_PROXY_HOPS] if len(parts) >= TRUSTED_PROXY_HOPS else parts[0]
    return request.client.host if request.client else "unknown"


def _rate_limited(client_id: str, hits_by_client: dict[str, deque] = None,
                   limit: int = ASK_RATE_LIMIT, window: int = ASK_RATE_WINDOW) -> bool:
    if hits_by_client is None:
        hits_by_client = _ask_hits
    now = time.time()
    # Drop buckets that have fully aged out, so a stream of one-shot IPs
    # can't grow this map without bound.
    if len(hits_by_client) > 4096:
        for k in [k for k, v in hits_by_client.items() if not v or now - v[-1] > window]:
            del hits_by_client[k]
    hits = hits_by_client[client_id]
    while hits and now - hits[0] > window:
        hits.popleft()
    if len(hits) >= limit:
        return True
    hits.append(now)
    return False


@app.api_route("/healthz", methods=["GET", "HEAD"])
def healthz():
    """For the host's health check: the app is up and its data can be read."""
    return {"ok": True, "data_until": str(data_tools._daily()["date"].max().date())}


@app.get("/robots.txt", response_class=PlainTextResponse)
def robots():
    return "User-agent: *\nDisallow: /api/\n"


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(ROOT / "app" / "static" / "logo-mark.png")


def _city_not_found(slug: str) -> HTMLResponse:
    return HTMLResponse(
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1"><title>City not found | VayuSense</title>'
        '<body style="background:#0b0f1f;color:#e8ecf8;font:17px/1.6 system-ui,sans-serif;padding:15vh 24px;max-width:560px;margin:auto">'
        f'<h1 style="font-size:28px">No data for {escape(slug[:60])}</h1>'
        '<p>VayuSense covers 36 Indian cities, and this is not one of them.</p>'
        '<p><a style="color:#8fb4ff" href="/dashboard">See all the cities</a></p></body></html>', status_code=404)


@app.api_route("/", methods=["GET", "HEAD"], response_class=HTMLResponse)
def landing():
    return (ROOT / "app" / "templates" / "landing.html").read_text()


@app.api_route("/dashboard", methods=["GET", "HEAD"], response_class=HTMLResponse)
def dashboard():
    return (ROOT / "app" / "templates" / "summary.html").read_text()


@app.api_route("/city/{slug}", methods=["GET", "HEAD"], response_class=HTMLResponse)
def city_page(slug: str):
    cities = json.loads(data_tools.list_cities())
    match = next((c for c in cities if c.lower() == slug.lower()), None)
    if match is None:
        if known := data_tools.city_name(slug.replace("-", " ")):
            return RedirectResponse(f"/city/{known.lower()}")
        return _city_not_found(slug)
    html = (ROOT / "app" / "templates" / "index.html").read_text()
    html = html.replace("let CITY='Delhi';", f"let CITY='{match}';")
    html = html.replace(
        "<title>VayuSense: Live Dashboard</title>",
        f"<title>VayuSense: {match} Air Quality</title>",
    )
    row = _city_aqi(match, allow_fetch=False)
    if row is not None:
        title = f"{match} air quality: {row['aqi']} AQI ({row['category']['label']}) | VayuSense"
        desc = (f"{match}'s AQI is {row['aqi']} ({row['category']['label']}), driven by "
                f"{aqi_pollutant_label(row['dominant'])}. Data: CPCB's hourly feed and the OpenAQ archive.")
        meta = (
            f'<meta property="og:title" content="{title}">'
            f'<meta property="og:description" content="{desc}">'
            f'<meta property="og:type" content="website">'
            f'<meta name="twitter:card" content="summary">'
            f'<meta name="twitter:title" content="{title}">'
            f'<meta name="twitter:description" content="{desc}">'
        )
        html = html.replace("</head>", meta + "</head>")
    return html


def _tool_response(raw: str):
    """agents/tools.py reports failure as {"error": ...}, which is the right
    contract for an LLM tool call. Over HTTP it is not: a 200 with an error body
    makes a missing city look like a success to every client, proxy and
    monitor. Keep the body identical (the frontend only reads .error) and set a
    real status: 404 when the thing asked for does not exist, 422 when it does
    but cannot be answered (not enough history)."""
    payload = json.loads(raw)
    if isinstance(payload, dict) and "error" in payload:
        status = 404 if str(payload["error"]).startswith("no ") else 422
        return JSONResponse(payload, status_code=status)
    return payload


@app.get("/api/cities")
def cities():
    return json.loads(data_tools.list_cities())


@app.get("/api/snapshot")
def snapshot(city: str = "Delhi"):
    snap = json.loads(data_tools.get_city_snapshot(city))
    if "error" in snap:
        return JSONResponse(snap, status_code=404)
    snap.pop("live", None)  # this endpoint overlays live values itself, below
    snap.pop("live_index", None)
    # Overlay live concentrations where available, same live-preferred/
    # archive-fallback discipline as _city_aqi(), so this KPI strip never
    # shows a stale winter-archive reading next to a live hero AQI for the
    # same city.
    # Only when the headline index rests on them too: one or two live readings
    # must not replace daily means under an archive figure
    city = snap.get("city", city)
    head = _city_aqi(city, allow_fetch=True) or {}
    lv = live.get_live_city(city) if head.get("provider") == "openaq" else None
    if "pollutants" in snap:
        for entry in snap["pollutants"].values():
            entry["source"] = "archive"
        if lv:
            for param, m in lv["concs"].items():
                if param not in snap["pollutants"]:
                    continue
                entry = snap["pollutants"][param]
                value = round(float(m["value"]), 1)
                who = data_tools.WHO_24H.get(param)
                entry["daily_mean"] = value
                entry["times_who_limit"] = round(value / who, 1) if who else None
                entry["source"] = "live"
                # the grade describes the archive value this one replaces
                for key in ("trust", "stations", "stations_available"):
                    entry.pop(key, None)
        # Recompute the overall AQI from the (possibly live-overlaid)
        # concentrations too, so it can never disagree with the per-
        # pollutant values sitting right next to it in this same response.
        concs = {p: v["daily_mean"] for p, v in snap["pollutants"].items()}
        units = {p: (lv["concs"][p]["unit"] if lv and p in lv["concs"] else ARCHIVE_UNITS.get(p))
                 for p in concs}
        try:
            aqi_val, dominant, _subs = overall_aqi(concs, units)
            snap["aqi"] = aqi_val
            snap["aqi_category"] = aqi_category(aqi_val)["label"]
            snap["aqi_dominant"] = dominant
            snap["aqi_basis"] = ("live measurements where available, archive fallback otherwise"
                                  if lv else "CPCB National AQI method applied to daily averages")
        except ValueError:
            pass
    return snap


@app.get("/api/weather")
def weather_api(city: str = "Delhi"):
    w = weather.get_weather(data_tools.city_name(city) or city)
    if w is None:
        return JSONResponse({"error": f"no weather data for city '{city}'"}, status_code=404)
    return w


@app.get("/api/weather/forecast")
def weather_forecast_api(city: str = "Delhi"):
    w = weather.get_forecast(data_tools.city_name(city) or city)
    if w is None:
        return JSONResponse({"error": f"no weather forecast for city '{city}' at the moment"}, status_code=404)
    return w


@app.get("/api/trend")
def trend(city: str = "Delhi", parameter: str = "pm25", days: int = 60):
    return _tool_response(data_tools.get_trend(city, parameter, days))


@app.get("/api/stations")
def stations(city: str = "Delhi"):
    return _tool_response(data_tools.get_worst_stations(city))


@app.get("/api/trust")
def trust(city: str = "Delhi", parameter: str = "pm25"):
    """How far each number can be trusted: the age and station backing of every
    level, and what the forecast's range and past error are."""
    city, parameter = data_tools.city_name(city) or city, data_tools.pollutant_code(parameter)
    if parameter not in ARCHIVE_UNITS:
        return JSONResponse({"error": "unknown pollutant; use pm25, pm10, no2, o3, so2 or co"}, status_code=404)
    snap = json.loads(data_tools.get_city_snapshot(city))
    if "error" in snap:
        return JSONResponse(snap, status_code=404)
    today = data_tools._today()
    levels = [{"parameter": p, "value": v["daily_mean"], "date": v["latest_date"],
               "age_days": (today - date.fromisoformat(v["latest_date"])).days,
               "trust": v.get("trust"), "stations": v.get("stations"),
               "stations_available": v.get("stations_available")}
              for p, v in snap["pollutants"].items()]
    forecast = json.loads(data_tools.get_forecast(snap["city"], parameter, 3))
    if "error" in forecast:
        forecast = None
    else:
        forecast = {"parameter": parameter, "method": forecast["method_label"],
                    "typical_error": forecast.get("backtest_mae"), "range_note": forecast["range_note"],
                    "stale": forecast.get("forecast_is_stale"), "rows": forecast["forecast"]}
    live_now = snap.get("live")
    # only when the headline index really rests on them
    head = _city_aqi(city, allow_fetch=False) or {}
    behind = None
    if head.get("provider") == "cpcb":
        behind = {"oldest_reading_at": head["last_updated"], "stations": head["stations"], "provider": "cpcb"}
    elif head.get("provider") == "openaq" and live_now:
        behind = {"oldest_reading_at": live_now["oldest_reading_at"], "stations": live_now["stations"],
                  "provider": "openaq"}
    return {"city": snap["city"], "levels": levels, "forecast": forecast, "live": behind}


@app.get("/api/analysis")
def analysis(city: str = "Delhi"):
    """What changed since last year after allowing for weather, the city's bad spells, and
    early warnings. Precomputed by `python -m vayuanalysis.run`."""
    path = ROOT / "benchmark" / "analysis.json"
    match = data_tools.city_name(city)
    if match is None or not path.exists():
        return JSONResponse({"error": f"no analysis for '{city}'"}, status_code=404)
    report = json.loads(path.read_text())
    mine = lambda rows: [r for r in rows if r["city"] == match]
    return {
        "city": match, "data_until": report["data_until"], "trends": mine(report["trends"]),
        "episodes": mine(report["episodes"]["list"]),
        "episode_threshold": report["episodes"]["threshold_pm25"],
        "warnings": mine(report["warnings"]["ahead"]),
        "warning_record": report["warnings"]["scores_by_days_ahead"],
        "warning_tested_on": report["warnings"]["tested_on"],
    }


@app.get("/api/yoy")
def yoy(city: str = "Delhi", window: int = 7):
    return _tool_response(data_tools.get_year_over_year(city, window))


@data_tools.once(maxsize=8)
def _yoy_ranking_cached(window: int) -> tuple:
    cities = json.loads(data_tools.list_cities())
    rows = []
    for c in cities:
        r = json.loads(data_tools.get_year_over_year(c, window))
        if "error" not in r:
            rows.append((c, r["pct_change"], r["current_period"]["avg_aqi"],
                          r["same_period_last_year"]["avg_aqi"], r["verdict"]))
    rows.sort(key=lambda t: t[1])
    return tuple(rows)


@app.get("/api/yoy_ranking")
def yoy_ranking(window: int = 7):
    # get_year_over_year() clamps to 1..30 internally, so every out-of-range
    # value yields an identical result -- but the cache is keyed on what it
    # is handed, so clamping here too keeps an unbounded query parameter from
    # minting unbounded distinct cache keys and forcing a full 36-city
    # recompute per novel value.
    window = max(1, min(window, 30))
    rows = _yoy_ranking_cached(window)
    return {
        "window_days": window,
        "most_improved": [
            {"city": c, "pct_change": p, "current_avg_aqi": cur, "last_year_avg_aqi": ly, "verdict": v}
            for c, p, cur, ly, v in rows[:5]
        ],
        "most_worsened": [
            {"city": c, "pct_change": p, "current_avg_aqi": cur, "last_year_avg_aqi": ly, "verdict": v}
            for c, p, cur, ly, v in list(reversed(rows))[:5]
        ],
        "cities_compared": len(rows),
    }


@app.get("/api/forecast")
def forecast(city: str = "Delhi", parameter: str = "pm25", days: int = 3):
    return _tool_response(data_tools.get_forecast_for_chart(city, parameter, days))


@app.get("/api/outlook")
def outlook(city: str = "Delhi", days: int = 3):
    """The index forecast for the coming days, with its range and reasons."""
    return _tool_response(data_tools.get_outlook(city, days))


@app.get("/api/track_record")
def track_record(city: str = ""):
    """How forecasts already published turned out."""
    if city and data_tools.city_name(city) is None:
        return JSONResponse({"error": "no data for this city"}, status_code=404)
    return _tool_response(data_tools.get_track_record(city))


@app.get("/api/forecast_bench")
def forecast_bench(city: str = "Delhi", parameter: str = "pm25"):
    return _tool_response(data_tools.get_forecast_bench(city, parameter))


def _archive_concs(city: str) -> tuple[dict, dict, str] | None:
    return _archive_concs_from(_Frame(data_tools._daily()), city.lower())


class _Frame:
    """Lets a table be a cache key: equal only to itself."""
    def __init__(self, df):
        self.df = df

    def __hash__(self):
        return id(self.df)

    def __eq__(self, other):
        return self.df is other.df


@lru_cache(maxsize=64)  # must exceed the 36 cities
def _archive_concs_from(frame: _Frame, city: str) -> tuple[dict, dict, str] | None:
    df = frame.df
    d = df[df["city"].str.lower() == city.lower()]
    if d.empty:
        return None
    levels = {}
    for param, grp in d.groupby("parameter"):
        grp = grp.sort_values("date")
        # Some stations fault into reporting a literal 0.0 for every
        # pollutant for an extended stretch (seen live: Kochi's station did
        # this for ~4 months, Apr-Jun 2026, which meant the "latest" row was
        # always the fault reading -- served as a fake "Good, AQI 0" result
        # the entire time instead of the last genuine measurement). Prefer
        # the latest row that isn't this failure mode; only fall back to a
        # zero row if a parameter has literally never had a real reading.
        nonzero = grp[grp["mean"] > 0]
        row = nonzero.iloc[-1] if not nonzero.empty else grp.iloc[-1]
        levels[param] = (float(row["mean"]), row["date"].date())
    return data_tools.together(levels), dict(ARCHIVE_UNITS), str(max(day for _, day in levels.values()))


def _feed_aqi(city: str, allow_fetch: bool) -> dict | None:
    """The index from CPCB's own feed. It carries scores, not concentrations, so
    none are shown; the health advice works them back out to stay cautious."""
    got = cpcb_feed.get_city(city, allow_fetch)
    if got is None:
        return None
    subs, n = got["subs"], got["stations"]
    dominant = max(subs, key=subs.get)
    aqi = subs[dominant]
    behind = {p: concentration_for(p, v) for p, v in subs.items()}
    units = {p: "mgm3" if p == "co" else "ugm3" for p in subs}
    return {"city": city, "aqi": aqi, "category": aqi_category(aqi),
            "advice": advice_level(aqi_category(aqi)["key"], behind, units),
            "dominant": dominant, "sub_aqi": subs, "concs": {}, "units": {},
            "source": "live", "provider": "cpcb", "last_updated": got["last_updated"],
            "basis": f"CPCB hourly feed, average of {n} station{'' if n == 1 else 's'}",
            "stations": n, "live_partial": None}


def _city_aqi(city: str, allow_fetch: bool) -> dict | None:
    official = _feed_aqi(city, allow_fetch)
    if official:
        return official
    lv = live.get_live_city(city) if allow_fetch else live.peek_live_city(city)
    partial = None  # a live reading too thin for an index, shown beside it
    if lv:
        # too few pollutants reporting for an index: use the archive instead
        try:
            overall_aqi({p: m["value"] for p, m in lv["concs"].items()},
                        {p: m["unit"] for p, m in lv["concs"].items()})
        except ValueError:
            partial = {"readings": [{"parameter": k, "value": round(float(m["value"]), 1), "unit": m["unit"]}
                                    for k, m in lv["concs"].items()],
                       "oldest_reading_at": lv["last_updated"], "stations": lv.get("stations")}
            lv = None
    if lv:
        concs = {p: m["value"] for p, m in lv["concs"].items()}
        units = {p: m["unit"] for p, m in lv["concs"].items()}
        source, last_updated, stations = "live", lv["last_updated"], lv.get("stations")
        basis = (f"estimate from single latest readings at {stations} station{'' if stations == 1 else 's'}; "
                 "the index is defined on 24-hour averages")
    else:
        arch = _archive_concs(city)
        if arch is None:
            return None
        concs, units, last_updated = arch
        source, basis, stations = "archive", "CPCB National AQI method applied to daily averages", None
    try:
        aqi, dominant, subs = overall_aqi(concs, units)
    except ValueError:
        return None
    return {"city": city, "aqi": aqi, "category": aqi_category(aqi),
            "advice": advice_level(aqi_category(aqi)["key"], concs, units),
            "dominant": dominant, "sub_aqi": subs,
            "concs": {p: round(float(v), 1) for p, v in concs.items()},
            "units": units,
            "source": source, "provider": "openaq" if source == "live" else None, "last_updated": last_updated, "basis": basis, "stations": stations,
            "live_partial": partial}


@app.get("/api/aqi")
def city_aqi(city: str = "Delhi"):
    city = data_tools.city_name(city) or ""
    main_out = _city_aqi(city, allow_fetch=True) if city else None
    if main_out is None:
        return JSONResponse({"error": "no data for this city"}, status_code=404)
    # Every ranking row goes through the SAME live-preferred/archive-fallback
    # path as the hero number, so a row's "source" always matches the data
    # that actually produced its "aqi" — no city can show a live hero number
    # while its own ranking row silently used a different (stale) basis.
    others = [c for c in json.loads(data_tools.list_cities()) if c.lower() != city.lower()]
    # Never fetch 35 cities inside one request: OpenAQ allows 60 calls a minute.
    # OpenAQ is only asked about the cities the government feed does not cover
    uncovered = [c for c in others if not cpcb_feed.get_city(c, allow_fetch=False)]
    live.refresh_in_background(uncovered)
    results = [_city_aqi(c, allow_fetch=False) for c in others]
    ranking = [{"city": main_out["city"], "aqi": main_out["aqi"],
                "category": main_out["category"]["label"], "key": main_out["category"]["key"],
                "dominant": main_out["dominant"], "source": main_out["source"]}]
    for c, row in zip(others, results):
        if row is None:
            continue
        ranking.append({"city": c, "aqi": row["aqi"], "category": row["category"]["label"], "key": row["category"]["key"],
                        "dominant": row["dominant"], "source": row["source"]})
    ranking.sort(key=lambda x: -x["aqi"])
    main_out["ranking"] = ranking
    main_out["ranking_basis"] = "CPCB's hourly feed or live OpenAQ readings where available, the archive otherwise"
    waiting = live.pending(uncovered)
    if waiting:
        main_out["ranking_basis"] += f". Live readings for {waiting} more cities are still arriving: reload in a few minutes"
    main_out["of"] = len(ranking)
    main_out["rank"] = next((i + 1 for i, r in enumerate(ranking)
                             if r["city"].lower() == city.lower()), None)
    return main_out


def _daily_overall(city: str) -> list[dict]:
    return [{"date": str(day), "aqi": aqi, "key": aqi_category(aqi)["key"]}
            for day, aqi in data_tools.daily_index_for(city)]


@app.get("/api/calendar")
def calendar_api(city: str = "Delhi", year: int | None = None):
    city = data_tools.city_name(city) or city
    days = _daily_overall(city)
    if not days:
        return JSONResponse({"error": f"no data for city '{city}'"}, status_code=404)
    years = sorted({int(d["date"][:4]) for d in days})
    year = year or years[-1]
    sel = [d for d in days if d["date"].startswith(f"{year}-")]
    return {"city": city, "year": year, "years_available": years,
            "basis": "CPCB-method daily AQI from the archive", "days": sel}


@app.get("/api/export")
def export_data(city: str = "Delhi", format: str = "csv"):
    # An unrecognised format used to fall through to CSV silently, so a client
    # asking for XML got a CSV file and no hint that XML is unsupported.
    if format not in ("csv", "json"):
        return JSONResponse({"error": f"unsupported format '{format}'; use csv or json"}, status_code=400)
    city = data_tools.city_name(city) or city
    d = data_tools.city_rows(city)[
        ["date", "parameter", "mean", "max", "count", "roll7", "anomaly"]
    ].sort_values(["parameter", "date"])
    if d.empty:
        return JSONResponse({"error": f"no data for city '{city}'"}, status_code=404)
    d = d.rename(columns={"mean": "daily_mean", "max": "daily_max", "count": "n_readings",
                           "roll7": "rolling_7day_mean"})
    fname_base = f"vayusense_{city.lower()}_daily_archive"
    if format == "json":
        records = json.loads(d.to_json(orient="records", date_format="iso"))
        return JSONResponse({
            "city": city, "rows": len(records),
            "source": "OpenAQ archive (AWS Open Data)",
            "data": records,
        }, headers={"Content-Disposition": f'attachment; filename="{fname_base}.json"'})
    buf = io.StringIO()
    d.to_csv(buf, index=False)
    return Response(content=buf.getvalue(), media_type="text/csv",
                     headers={"Content-Disposition": f'attachment; filename="{fname_base}.csv"'})


@app.get("/api/alerts")
def alerts_api(city: str | None = None):
    """Every current alert across all tracked cities -- category-threshold
    breaches, WHO 24-hour guideline exceedances, and statistically detected
    pollutant spikes -- worst-first. See agents/alerts.py. Pass ?city= to
    filter to one city. A clean city gives an empty list; one that is not covered is
    an error, because "no alerts" would read as clean air."""
    if city and not (city := data_tools.city_name(city)):
        return JSONResponse({"error": "no data for this city"}, status_code=404)
    alerts, about = get_active_alerts(), {}
    if city:
        alerts = [a for a in alerts if a["city"].lower() == city.lower()]
        # an old archive raises no alert, which must not be read as clean air
        as_of = json.loads(data_tools.get_archive_snapshot(city))["data_as_of"]
        about = {"data_as_of": as_of, "data_too_old": too_old(as_of)}
    return {"count": len(alerts), "alerts": alerts, **about,
            "generated_at": datetime.now(timezone.utc).isoformat()}


@app.get("/api/health_guidance")
def health_guidance_api():
    return {"conditions": CONDITIONS, "labels": CONDITION_LABELS,
            "guidance": GUIDANCE, "citation": health_citation()}


def _air_for_advice(city: str) -> dict[str, dict]:
    """The air now and tomorrow, with the advice level the page already uses for each."""
    out = {}
    if now := _city_aqi(city, allow_fetch=True):
        out["now"] = {k: now[k] for k in ("aqi", "category", "advice", "dominant", "source")}
    ahead = json.loads(data_tools.get_outlook(city, 3)).get("outlook", [])
    if day := next((d for d in ahead if d["days_from_today"] == 1), None):
        out["tomorrow"] = {"aqi": day["aqi"], "category": aqi_category(day["aqi"]), "dominant": day["main_pollutant"], "source": "forecast",
                           "range": [day["aqi_low"], day["aqi_high"]],
                           "advice": forecast_advice(day)}
    return out


@app.post("/api/advice")
async def advice_api(body: AdviceBody, request: Request):
    """Advice for one situation. The rules in agents/personal_advice.py decide it; when words
    were typed, a model reads them and may add a note. Typed words are never logged."""
    city = data_tools.city_name(body.city)
    if not city:
        return JSONResponse({"error": "no data for this city"}, status_code=404)
    text, client_id = " ".join(body.text.split()), _client_id(request)
    if _rate_limited(client_id, _advice_hits, ADVICE_RATE_LIMIT) or (text and _rate_limited(client_id)):
        return JSONResponse({"error": "That is a lot of requests in a minute. Please wait a moment and try again."}, status_code=429)
    air = await asyncio.to_thread(_air_for_advice, city)
    if not air:
        return JSONResponse({"error": "There is no reading to base advice on."}, status_code=404)
    who, doing, day = [w for w in body.who if w in personal_advice.PEOPLE], body.doing, body.day
    note, evidence, other, read_by, urgent = [], [], None, None, False
    if text:
        found, urgent = personal_advice.read_words(text), personal_advice.is_urgent(text)
        read_by = "words"
        if not urgent:                       # no waiting for a model when someone may need help
            level = lambda d: air[d]["advice"]["key"] if d in air else None
            try:
                got = await situation.read(text, city, level("now") or level("tomorrow"), level("tomorrow"))
                note, evidence, other, read_by = got["note"], got["evidence"], got["other"], "ai"
                found = {"who": [*found["who"], *got["who"]], "doing": got["doing"] or found["doing"],
                         "day": got["day"] or found["day"]}
            except Exception as e:
                log.warning("no model read the situation: %s", type(e).__name__)
        who, doing, day = [*who, *found["who"]], found["doing"] or doing, found["day"] or day
        if not (found["who"] or found["doing"]) and not note:
            read_by = "nothing"
    doing = doing if doing in personal_advice.PLANS else "walk"
    day = day if day in air else next(iter(air))
    then = air[day]
    best = await asyncio.to_thread(more_tools.get_best_time, city)
    best = json.loads(best)
    out = personal_advice.advise(who, doing, then["advice"]["key"], then["dominant"],
                                 best if "error" not in best and then["dominant"] == "pm25" else None, other)
    if urgent:               # advice about the air beside this could talk someone out of calling
        out = {**out, "verdict": 3, "headline": "Get medical help now", "why": [], "steps": [], "signs": []}
    return JSONResponse({
        "city": city, "day": day, "days": list(air), "air": then, "doing": doing,
        "who": [w for w in personal_advice.PEOPLE if w in who], "other": other or None,
        **out, "note": situation.keep(note, out["verdict"], evidence), "read_by": read_by, "urgent": urgent,
        "options": personal_advice.options()}, headers={"Cache-Control": "no-store"})


@lru_cache(maxsize=1)
def _archive_size() -> dict:
    """The raw readings behind the archive, counted from the raw files (vayudata/count.py), and
    the clean hourly values made from them, which is what the averages rest on."""
    size = json.loads((ROOT / "benchmark" / "archive_size.json").read_text())
    return size | {"clean_hours": int(data_tools._daily()["count"].sum())}


@app.get("/api/benchmark")
def benchmark():
    f = ROOT / "benchmark" / "benchmark_results.json"
    if f.exists():
        payload = json.loads(f.read_text())
        payload["archive"] = _archive_size()
        return payload
    return JSONResponse({"error": "benchmark not yet generated"}, status_code=404)


def _friendly_llm_error(e: Exception) -> str:
    msg = str(e)
    if "429" in msg or "RESOURCE_EXHAUSTED" in msg or "quota" in msg.lower():
        return "VayuSense is getting a lot of questions right now (API rate limit). Please wait a few seconds and try again."
    if key_refused(e):
        return "The AI is not available right now. Name one of the 36 cities and you will get an answer from the data."
    return "Something went wrong answering that question. Please try again in a moment."


def _validate_ask(body: AskBody, request: Request) -> str | None:
    """Returns a client-facing error string, or None if the request is valid."""
    question = body.question.strip()
    if not question:
        return "Please type a question first."
    if len(question) > 500:
        return "That question is too long. Try something shorter."
    client_id = _client_id(request)
    if _rate_limited(client_id):
        log.warning("rate limit hit: ask client=%s", client_id)
        return "You're asking questions faster than VayuSense can think. Please wait a moment and try again."
    return None


def _without_ai(e: Exception, question: str, body: AskBody) -> tuple[str, dict | None] | None:
    """An answer written from the data when no model is available; other faults stay faults."""
    if not (isinstance(e, asyncio.TimeoutError) or getattr(e, "code", None) in BUSY or key_refused(e)):
        return None
    try:
        return chat.plain_answer(question, body.city, body.profile)
    except Exception:
        log.exception("no plain answer either")
        return None


async def _check_figures(session_id: str, question: str, answer: str, run_events: list) -> dict:
    """Which figures in the answer no tool returned, over the whole conversation."""
    session = await runner.session_service.get_session(app_name="vayusense", user_id="web", session_id=session_id)
    events = list(session.events if session else []) + run_events
    return checker.check(answer, checker.evidence(events) + [question])


@app.post("/api/ask")
async def ask(body: AskBody, request: Request):
    question = body.question.strip()
    err = _validate_ask(body, request)
    if err:
        status = 429 if "faster than" in err else 400
        return JSONResponse({"error": err}, status_code=status)

    session = None
    try:
        session = await _open_session(body.session_id)
        content = types.Content(role="user", parts=[types.Part.from_text(text=question)])
        answer, analysis, trace, extras, run_events = "", "", [], [], []
        async for event in runner.run_async(
            user_id="web", session_id=session.id, new_message=content,
            state_delta=chat.state_for(body.profile, body.city),
        ):
            # Every tool call the agents actually make, in call order -- this is
            # what "explainable AI" means here in concrete terms: not a claim
            # that the answer is grounded, a literal list of the real function
            # calls (name + args) that produced it, so a user can see this
            # wasn't free-form generation over the question alone.
            run_events.append(event)
            for call in chat.real_calls(event):
                trace.append({"agent": event.author, "tool": call.name, "args": dict(call.args or {})})
            extras += chat.extras(event)
            text = chat.said(event)
            if text and event.author == "data_analyst":
                analysis = text
            elif text:
                answer = text
        if not (answer or analysis):
            return JSONResponse(
                {"error": "The agent didn't return an answer. Please try rephrasing your question."},
                status_code=502,
            )
        return {"answer": answer or analysis, "analysis": analysis, "session_id": session.id, "trace": trace,
                "extras": extras,
                "check": await _check_figures(session.id, question, answer or analysis, run_events)}
    except Exception as e:
        log.exception("ask() failed for question=%r", question)
        plain = await asyncio.to_thread(_without_ai, e, question, body)
        if plain:
            return {"answer": plain[0], "analysis": "", "session_id": session.id if session else None, "trace": [],
                    "extras": [plain[1]] if plain[1] else [], "plain": True}
        return JSONResponse({"error": _friendly_llm_error(e)}, status_code=503)


@app.post("/api/ask/stream")
async def ask_stream(body: AskBody, request: Request):
    """Same agent pipeline as /api/ask, but token-by-token over SSE instead of
    blocking for the full answer -- "real-time inference," concretely: this
    was previously the single biggest gap against that criterion (verified:
    the old endpoint had no streaming path of any kind)."""
    question = body.question.strip()
    err = _validate_ask(body, request)
    if err:
        status = 429 if "faster than" in err else 400
        return JSONResponse({"error": err}, status_code=status)

    async def gen():
        def sse(payload: dict) -> str:
            return f"data: {json.dumps(payload)}\n\n"
        try:
            session = await _open_session(body.session_id)
            yield sse({"type": "session", "session_id": session.id})
            content = types.Content(role="user", parts=[types.Part.from_text(text=question)])
            got_answer, final_text, run_events, speaker = False, "", [], None
            seen_extras = set()
            # Under StreamingMode.SSE, ADK's aggregator re-emits the same
            # accumulated event as a turn assembles (the same mechanism that
            # sends a text delta as partial=True chunks then one final
            # partial=False event with the full text) -- get_function_calls()
            # returns the same calls again on each re-emission, not just new
            # ones. Without dedup this doubled every trace chip shown to the
            # user (verified live: 8 SSE "tool" frames for 4 real calls,
            # confirmed against /api/ask's non-streaming trace of the same
            # calls, which has no such duplication).
            seen_calls = set()
            async for event in runner.run_async(
                user_id="web", session_id=session.id, new_message=content,
                run_config=RunConfig(streaming_mode=StreamingMode.SSE),
                state_delta=chat.state_for(body.profile, body.city),
            ):
                run_events.append(event)
                for call in chat.real_calls(event):
                    args = dict(call.args or {})
                    key = (event.author, call.name, json.dumps(args, sort_keys=True, default=str))
                    if key in seen_calls:
                        continue
                    seen_calls.add(key)
                    yield sse({"type": "tool", "agent": event.author, "tool": call.name, "args": args})
                for extra in chat.extras(event):
                    key = json.dumps(extra, sort_keys=True)
                    if key not in seen_extras:
                        seen_extras.add(key)
                        yield sse(extra)
                # data_analyst's output is internal context for health_advisor,
                # never shown to the user (same rule as /api/ask) -- only
                # stream the final agent's text deltas.
                part = chat.said(event)
                if part and event.author != "data_analyst":
                    if got_answer and speaker != event.author:
                        final_text = ""          # the fact checker is writing the answer again
                        yield sse({"type": "revise"})
                    got_answer, speaker = True, event.author
                    final_text = final_text + part if event.partial else part
                    yield sse({"type": "delta", "text": part,
                               "partial": bool(event.partial)})
            if not got_answer:
                yield sse({"type": "error",
                           "error": "The agent didn't return an answer. Please try rephrasing your question."})
            else:
                yield sse({"type": "check", **await _check_figures(session.id, question, final_text, run_events)})
            yield sse({"type": "done"})
        except Exception as e:
            log.exception("ask_stream() failed for question=%r", question)
            plain = await asyncio.to_thread(_without_ai, e, question, body)
            if plain:
                yield sse({"type": "revise"})        # clears a half-written answer
                yield sse({"type": "delta", "text": plain[0], "partial": False})
                if plain[1]:
                    yield sse(plain[1])
                yield sse({"type": "done"})
                return
            yield sse({"type": "error", "error": _friendly_llm_error(e)})

    return StreamingResponse(gen(), media_type="text/event-stream",
                              headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

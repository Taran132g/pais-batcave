"""PAIS API on Oracle: authenticator login + the snapshot the Mac publishes every 15 minutes.

Read-only by design: agents never run from the site.
"""
import json
import time

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from datetime import date, datetime

from . import athletic, config, daily_goal, in_play, intraday, lifts, live, signals
from .canvas import TZ
from .auth import COOKIE, Authenticator, _read_env_value

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def _temp_expiry() -> float | None:
    raw = _read_env_value(config.LOCAL_ENV_FILE, "TEMP_PASSCODE_EXPIRES")
    return float(raw) if raw else None


auth = Authenticator(temp_passcode_sha256=_read_env_value(config.LOCAL_ENV_FILE, "TEMP_PASSCODE_SHA256"),
                     temp_passcode_expires=_temp_expiry())


class LoginBody(BaseModel):
    code: str


class MarkBody(BaseModel):
    date: date
    url: str
    done: bool


@app.middleware("http")
async def no_store(request: Request, call_next):
    response = await call_next(request)
    if not request.url.path.startswith("/bg/"):
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.exception_handler(HTTPException)
async def http_error(_: Request, exc: HTTPException):
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


@app.post("/login")
def login(body: LoginBody, response: Response):
    wait = auth.locked_for()
    if wait:
        raise HTTPException(status_code=429, detail=f"Lockdown engaged. Try again in {wait}s.")
    if not auth.verify_code(body.code):
        raise HTTPException(status_code=401, detail="Access denied.")
    response.set_cookie(COOKIE, auth.issue(), max_age=config.SESSION_DAYS * 86400, httponly=True,
                        secure=True, samesite="strict", path=config.COOKIE_PATH,
                        domain=config.COOKIE_DOMAIN)
    return {"ok": True}


@app.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE, path=config.COOKIE_PATH)   # host-only cookie from before the trade subdomain
    if config.COOKIE_DOMAIN:
        response.delete_cookie(COOKIE, path=config.COOKIE_PATH, domain=config.COOKIE_DOMAIN)
    return {"ok": True}


@app.get("/session")
def session(request: Request):
    return {"authenticated": auth.valid(request.cookies.get(COOKIE))}


@app.get("/snapshot")
def snapshot(request: Request):
    if not auth.valid(request.cookies.get(COOKIE)):
        raise HTTPException(status_code=401, detail="Identify yourself.")
    try:
        data = json.loads(config.SNAPSHOT_FILE.read_text())
    except (OSError, json.JSONDecodeError):
        raise HTTPException(status_code=503, detail="The Batcomputer hasn't reported in yet.") from None
    age = int(time.time() - config.SNAPSHOT_FILE.stat().st_mtime)
    job_file = config.ROOT / "data/job.json"
    if job_file.exists():  # Job tab is computed on Oracle from Gmail, independent of the Mac
        try:
            data["job"] = json.loads(job_file.read_text())
            data["job"]["in_play"] = in_play.build(data["job"].get("pipeline", []))
        except json.JSONDecodeError:
            pass
    academics = config.ROOT / "data/academics.json"
    if academics.exists():  # Canvas pull, also on Oracle
        try:
            data["academics"] = json.loads(academics.read_text())
        except json.JSONDecodeError:
            pass
    inbox = config.ROOT / "data/academic_mail.json"
    if inbox.exists() and isinstance(data.get("academics"), dict):
        try:
            data["academics"]["inbox"] = json.loads(inbox.read_text())
        except json.JSONDecodeError:
            pass
    issues = sorted((config.ROOT / "data/ai_news").glob("*.json"))
    if issues:  # AI Brief is written on Oracle now (scout/ai_news.py); newest issue wins
        try:
            data["ai_news"] = {"status": "ok", **json.loads(issues[-1].read_text())}
        except json.JSONDecodeError:
            pass
    data["daily"] = daily_goal.for_day(datetime.now(TZ).date())
    data["lifts"] = lifts.current()   # strength log is written from the Gym tab, so it lives on Oracle
    data["athletic"] = athletic.build(data.get("gym"), data["lifts"])
    return {**data, "age_s": age, "stale": age > config.STALE_AFTER_S}


@app.post("/daily/mark")
def daily_mark(body: MarkBody, request: Request):
    """Tick/untick one of the day's applications by hand (Gmail confirmations tick themselves)."""
    if not auth.valid(request.cookies.get(COOKIE)):
        raise HTTPException(status_code=401, detail="Identify yourself.")
    try:
        return daily_goal.set_mark(body.date, body.url, body.done)
    except KeyError:
        raise HTTPException(status_code=404, detail="That job isn't on that day's list.") from None


def _with_athletic(summary: dict) -> dict:
    """Lift writes return the new athleticism score too, so the Gym tab can redraw both without a reload."""
    try:
        gym = json.loads(config.SNAPSHOT_FILE.read_text()).get("gym")
    except (OSError, json.JSONDecodeError):
        gym = None
    return {**summary, "athletic": athletic.build(gym, summary)}


def _require_session(request: Request) -> None:
    if not auth.valid(request.cookies.get(COOKIE)):
        raise HTTPException(status_code=401, detail="Identify yourself.")


@app.post("/lifts/sets")
def add_lift_set(body: dict, request: Request):
    _require_session(request)
    try:
        return _with_athletic(lifts.add_set(body, time.time()))
    except lifts.LiftError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None


@app.delete("/lifts/sets/{set_id}")
def delete_lift_set(set_id: str, request: Request):
    _require_session(request)
    try:
        return _with_athletic(lifts.delete_set(set_id))
    except KeyError:
        raise HTTPException(status_code=404, detail="That set is already gone.") from None


@app.post("/lifts/profile")
def lift_profile(body: dict, request: Request):
    _require_session(request)
    try:
        return _with_athletic(lifts.set_profile(body))
    except lifts.LiftError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None


@app.post("/job/in-play")
def mark_in_play(body: dict, request: Request):
    """Taran's read on an application that got past "applied" (did the round, waiting, closed...)."""
    _require_session(request)
    try:
        in_play.set_mark(body, datetime.now(TZ))
    except in_play.InPlayError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    return {"in_play": _in_play_now()}


@app.post("/job/in-play/add")
def add_in_play(body: dict, request: Request):
    """A company Gmail didn't catch (recruiter call, on-campus interview...)."""
    _require_session(request)
    try:
        in_play.add_manual(body, datetime.now(TZ))
    except in_play.InPlayError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    return {"in_play": _in_play_now()}


def _in_play_now() -> list[dict]:
    try:
        pipeline = json.loads((config.ROOT / "data/job.json").read_text()).get("pipeline", [])
    except (OSError, json.JSONDecodeError):
        pipeline = []
    return in_play.build(pipeline)


@app.get("/signals")
def list_signals(request: Request):
    _require_session(request)
    return signals.listing()


@app.post("/signals/{signal_id}/take")
def take_signal(signal_id: str, body: dict, request: Request):
    """Log a trader signal as a trade Taran took (entry/stop/size/note optional, default to the call)."""
    _require_session(request)
    try:
        return signals.take(signal_id, body)
    except KeyError:
        raise HTTPException(status_code=404, detail="That signal isn't on file.") from None
    except signals.SignalError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None


@app.post("/signals/{signal_id}/debate")
def request_debate(signal_id: str, request: Request):
    _require_session(request)
    try:
        return signals.request_debate(signal_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="That signal isn't on file.") from None


@app.post("/signals/{signal_id}/dismiss")
def dismiss_signal(signal_id: str, request: Request):
    _require_session(request)
    try:
        return signals.dismiss(signal_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="That signal isn't on file.") from None


BACKGROUNDS = {"bunker": config.ROOT / "assets/bunker.webp"}


@app.get("/bg/{name}")
def background(name: str, request: Request):
    """Signed-in background art. Behind the session so film stills aren't publicly downloadable."""
    if not auth.valid(request.cookies.get(COOKIE)):
        raise HTTPException(status_code=401, detail="Identify yourself.")
    path = BACKGROUNDS.get(name)
    if path is None or not path.exists():
        raise HTTPException(status_code=404, detail="No such background.")
    return FileResponse(path, media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"})


@app.on_event("startup")
def _start_sampler():
    intraday.start()


@app.get("/candles")
def equity_candles(request: Request, tf: str = "15m"):
    """Yubit equity candles (1m, 5m, 15m, 1h, 4h, 1d) for the Trading chart."""
    if not auth.valid(request.cookies.get(COOKIE)):
        raise HTTPException(status_code=401, detail="Identify yourself.")
    try:
        return {"tf": tf, "candles": intraday.candles(tf)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (OSError, json.JSONDecodeError):
        raise HTTPException(status_code=503, detail="No snapshot yet.") from None


@app.get("/live")
def live_marks(request: Request):
    """Positions re-marked at live prices; the site polls this every ~20s on the Trading tab."""
    if not auth.valid(request.cookies.get(COOKIE)):
        raise HTTPException(status_code=401, detail="Identify yourself.")
    try:
        trading = json.loads(config.SNAPSHOT_FILE.read_text()).get("roi") or {}
    except (OSError, json.JSONDecodeError):
        raise HTTPException(status_code=503, detail="No snapshot yet.") from None
    if trading.get("balance") is None:
        raise HTTPException(status_code=503, detail="Snapshot has no balance to mark.")
    return live.mark(trading)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="info")

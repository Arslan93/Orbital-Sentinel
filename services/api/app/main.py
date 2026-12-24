"""Ground-facing API. Simulator measurements are never returned directly."""

import asyncio
from contextlib import asynccontextmanager, suppress
import hmac
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.responses import FileResponse

from .communication import MissionPipeline
from .models import (
    CommunicationEventList,
    ConjunctionConfig,
    ConjunctionDetail,
    ConjunctionHistory,
    ConjunctionList,
    ConjunctionMetrics,
    EvaluationSnapshot,
    IncidentEvidence,
    LegacyObservationResponse,
    LinkConfig,
    LinkControlRequest,
    LinkStatus,
    MissionEvidence,
    ScenarioSnapshot,
    SizeEstimate,
    SizeEstimateList,
    TrackHistory,
    TrackMetrics,
    TrackRejectionList,
)
from .reporting import incident_html, metrics_csv
from .settings import Settings
from .simulation import ScenarioEngine


SETTINGS = Settings.from_env()
STATIC_DIR = Path(__file__).resolve().parent / "static"


def require_control_token(request: Request) -> None:
    configured = request.app.state.settings.demo_control_token
    if not configured:
        raise HTTPException(status_code=503, detail="Control authentication is not configured")
    scheme, separator, supplied = request.headers.get("authorization", "").partition(" ")
    if not separator or scheme.lower() != "bearer" or not hmac.compare_digest(supplied, configured):
        raise HTTPException(status_code=401, detail="A valid control bearer token is required", headers={"WWW-Authenticate": "Bearer"})


def _evaluation_allowed(request: Request, requested: bool = True) -> bool:
    if requested and not request.app.state.settings.evaluation_enabled:
        raise HTTPException(status_code=403, detail="Evaluation mode is disabled")
    return requested


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = app.state.settings
    app.state.pipeline = MissionPipeline(engine=ScenarioEngine(
        seed=settings.seed, object_count=settings.object_count, time_scale=settings.time_scale,
    ))
    # Keep observation delivery and pair assessment moving while no browser is polling.
    # The in-memory mission has exactly one API process; the pipeline lock serializes
    # this heartbeat with requests and operator controls.
    async def heartbeat() -> None:
        while True:
            await asyncio.sleep(0.5)
            await asyncio.to_thread(app.state.pipeline.snapshot)

    task = asyncio.create_task(heartbeat())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="Orbital Sentinel API", version="0.7.0", lifespan=lifespan)
app.state.settings = SETTINGS
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(SETTINGS.cors_origins),
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["*"],
)


@app.exception_handler(HTTPException)
async def http_error(_request: Request, exc: HTTPException) -> JSONResponse:
    code = {401: "CONTROL_UNAUTHORIZED", 403: "EVALUATION_DISABLED", 404: "NOT_FOUND", 503: "SERVICE_UNAVAILABLE"}.get(exc.status_code, "API_ERROR")
    return JSONResponse(status_code=exc.status_code, content={"error": {"code": code, "message": str(exc.detail)}}, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"error": {
        "code": "VALIDATION_ERROR", "message": "Request validation failed",
        "fields": [".".join(str(part) for part in error["loc"]) for error in exc.errors()],
    }})


@app.get("/healthz")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/icon.svg", include_in_schema=False)
def icon_svg() -> FileResponse:
    return FileResponse(STATIC_DIR / "icon.svg", media_type="image/svg+xml")


@app.get("/favicon.ico", include_in_schema=False)
def favicon_ico() -> FileResponse:
    return FileResponse(STATIC_DIR / "favicon.ico", media_type="image/x-icon")


@app.get("/readyz")
def ready(request: Request) -> dict[str, str]:
    if not hasattr(request.app.state, "pipeline"):
        raise HTTPException(status_code=503, detail="Mission pipeline is not initialized")
    return {"status": "ready"}


@app.get("/api/observation", response_model=LegacyObservationResponse)
def get_observation(request: Request) -> LegacyObservationResponse:
    observation = request.app.state.pipeline.legacy_observation()
    if observation is None:
        raise HTTPException(status_code=503, detail="No validated ground observation available")
    return observation


@app.get("/api/scenario", response_model=ScenarioSnapshot)
def get_scenario(request: Request) -> ScenarioSnapshot:
    return request.app.state.pipeline.snapshot()


@app.post("/api/scenario/start", response_model=ScenarioSnapshot, dependencies=[Depends(require_control_token)])
def start_scenario(request: Request, stop_at_sim_s: float | None = None) -> ScenarioSnapshot:
    try:
        return request.app.state.pipeline.start_scenario(stop_at_sim_s)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@app.post("/api/scenario/pause", response_model=ScenarioSnapshot, dependencies=[Depends(require_control_token)])
def pause_scenario(request: Request) -> ScenarioSnapshot:
    return request.app.state.pipeline.pause_scenario()


@app.post("/api/scenario/reset", response_model=ScenarioSnapshot, dependencies=[Depends(require_control_token)])
def reset_scenario(request: Request) -> ScenarioSnapshot:
    return request.app.state.pipeline.reset_scenario()


@app.get("/api/link/status", response_model=LinkStatus)
def get_link_status(request: Request) -> LinkStatus:
    return request.app.state.pipeline.link_status()


@app.get("/api/link/events", response_model=CommunicationEventList)
def get_link_events(request: Request) -> CommunicationEventList:
    return request.app.state.pipeline.events()


@app.post("/api/link/control", response_model=ScenarioSnapshot, dependencies=[Depends(require_control_token)])
def control_link(command: LinkControlRequest, request: Request) -> ScenarioSnapshot:
    return request.app.state.pipeline.control_link(command.mode)


@app.put("/api/link/config", response_model=LinkStatus, dependencies=[Depends(require_control_token)])
def configure_link(config: LinkConfig, request: Request) -> LinkStatus:
    return request.app.state.pipeline.configure(config)


@app.get("/api/tracks/metrics", response_model=TrackMetrics)
def get_track_metrics(request: Request) -> TrackMetrics:
    return request.app.state.pipeline.track_metrics()


@app.get("/api/tracks/{object_id}/history", response_model=TrackHistory)
def get_track_history(object_id: str, request: Request) -> TrackHistory:
    history = request.app.state.pipeline.track_history(object_id)
    if history is None:
        raise HTTPException(status_code=404, detail="Unknown space object")
    return history


@app.get("/api/tracks/{object_id}/rejections", response_model=TrackRejectionList)
def get_track_rejections(object_id: str, request: Request) -> TrackRejectionList:
    rejections = request.app.state.pipeline.track_rejections(object_id)
    if rejections is None:
        raise HTTPException(status_code=404, detail="Unknown space object")
    return rejections


@app.get("/api/evaluation", response_model=EvaluationSnapshot)
def get_evaluation(request: Request) -> EvaluationSnapshot:
    """Evaluation-only route; regular snapshots never serialize truth."""
    _evaluation_allowed(request)
    return request.app.state.pipeline.evaluation()


@app.get("/api/sizes", response_model=SizeEstimateList)
def get_sizes(request: Request) -> SizeEstimateList:
    return request.app.state.pipeline.size_list()


@app.get("/api/sizes/{object_id}", response_model=SizeEstimate)
def get_size(object_id: str, request: Request) -> SizeEstimate:
    estimate = request.app.state.pipeline.size_detail(object_id)
    if estimate is None:
        raise HTTPException(status_code=404, detail="Unknown debris object")
    return estimate


@app.get("/api/mission/evidence", response_model=MissionEvidence, response_model_exclude_none=True)
def get_mission_evidence(request: Request, include_evaluation: bool = False) -> MissionEvidence:
    return request.app.state.pipeline.mission_evidence(_evaluation_allowed(request, include_evaluation))


@app.get("/api/mission/metrics.csv")
def export_metrics_csv(request: Request, include_evaluation: bool = False) -> Response:
    body = metrics_csv(request.app.state.pipeline.mission_evidence(_evaluation_allowed(request, include_evaluation)))
    return Response(body, media_type="text/csv", headers={
        "Content-Disposition": 'attachment; filename="orbital-sentinel-metrics.csv"'
    })


@app.get("/api/incidents/{event_id}/evidence.json", response_model=IncidentEvidence, response_model_exclude_none=True)
def export_incident_evidence(event_id: str, request: Request, include_evaluation: bool = False) -> IncidentEvidence:
    report = request.app.state.pipeline.incident_evidence(event_id, _evaluation_allowed(request, include_evaluation))
    if report is None:
        raise HTTPException(status_code=404, detail="Unknown conjunction event")
    return report


@app.get("/api/incidents/{event_id}/report")
def get_incident_report(event_id: str, request: Request, include_evaluation: bool = False) -> Response:
    report = request.app.state.pipeline.incident_evidence(event_id, _evaluation_allowed(request, include_evaluation))
    if report is None:
        raise HTTPException(status_code=404, detail="Unknown conjunction event")
    return Response(incident_html(report), media_type="text/html")


@app.get("/api/conjunctions/config", response_model=ConjunctionConfig)
def get_conjunction_config(request: Request) -> ConjunctionConfig:
    return request.app.state.pipeline.conjunction_config()


@app.put("/api/conjunctions/config", response_model=ScenarioSnapshot, dependencies=[Depends(require_control_token)])
def put_conjunction_config(config: ConjunctionConfig, request: Request) -> ScenarioSnapshot:
    return request.app.state.pipeline.configure_conjunctions(config)


@app.get("/api/conjunctions/metrics", response_model=ConjunctionMetrics)
def get_conjunction_metrics(request: Request) -> ConjunctionMetrics:
    return request.app.state.pipeline.conjunction_metrics()


@app.get("/api/conjunctions", response_model=ConjunctionList)
def get_conjunctions(request: Request) -> ConjunctionList:
    return request.app.state.pipeline.conjunction_list()


@app.get("/api/conjunctions/{event_id}", response_model=ConjunctionDetail)
def get_conjunction(event_id: str, request: Request) -> ConjunctionDetail:
    detail = request.app.state.pipeline.conjunction_detail(event_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Unknown conjunction event")
    return detail


@app.get("/api/conjunctions/{event_id}/history", response_model=ConjunctionHistory)
def get_conjunction_history(event_id: str, request: Request) -> ConjunctionHistory:
    history = request.app.state.pipeline.conjunction_history(event_id)
    if history is None:
        raise HTTPException(status_code=404, detail="Unknown conjunction event")
    return history


@app.post("/api/conjunctions/{event_id}/ack", response_model=ConjunctionDetail, dependencies=[Depends(require_control_token)])
def acknowledge_conjunction(event_id: str, request: Request) -> ConjunctionDetail:
    detail = request.app.state.pipeline.acknowledge_conjunction(event_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Unknown conjunction event")
    return detail

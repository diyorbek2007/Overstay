"""FastAPI routes over :mod:`overstay.service`.

Trust boundary (docs/api.md): one user on this machine. There is no login, so
the service listens on loopback only and refuses requests that a web page on
another origin could make on the user's behalf.
"""

import logging
import re
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from .. import POLICY_VERSION, __version__, service, storage
from ..capacity import catalog as capacity_catalog
from ..capacity.compare import trace as capacity_trace
from ..capacity.text import simulation_markdown
from ..errors import InputError
from ..experiment import catalog as experiment_catalog
from ..experiment.compare import trace
from ..experiment.text import comparison_markdown
from ..lifecycle.policy import LIFECYCLE_POLICY_VERSION
from ..loader import MAX_BYTES, decode
from .headers import SECURITY_HEADERS

CLIENT_HEADER = "x-overstay-client"
LOCAL_HOSTS = re.compile(r"(127\.0\.0\.1|localhost|\[::1\])(:[0-9]{1,5})?")
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
REPORT_TYPES = {
    "markdown": ("text/markdown; charset=utf-8", "md"),
    "html": ("text/html; charset=utf-8", "html"),
    "json": ("application/json", "json"),
    "text": ("text/plain; charset=utf-8", "txt"),
}

log = logging.getLogger("overstay.api")


def problem(status: int, code: str, message: str, where: str = "") -> JSONResponse:
    body = {"error": {"code": code, "message": message}}
    if where:
        body["error"]["where"] = where
    return JSONResponse(body, status_code=status)


async def read_body(request: Request) -> str:
    """The request text, refusing anything over the input limit while it streams."""
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "request body is too large")
    return decode(bytes(data), "body")


def download(text: str, format: str, name: str) -> Response:
    """``name`` holds only characters that the loader allows in references; it is no path."""
    media_type, extension = REPORT_TYPES[format]
    headers = {"Content-Disposition": f'attachment; filename="{name}.{extension}"'}
    if format == "html":
        headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'")
    return Response(text.encode("utf-8"), media_type=media_type, headers=headers)


def create_app(database: str | Path, static_dir: str | Path | None = None) -> FastAPI:
    database = Path(database)
    storage.initialize(database)
    # Interactive docs load scripts from a CDN, so they are switched off.
    app = FastAPI(title="Overstay", version=__version__,
                  docs_url=None, redoc_url=None, openapi_url=None)

    def db():
        with storage.connect(database) as connection:
            yield connection

    Database = Annotated[object, Depends(db, scope="function")]
    Body = Annotated[str, Depends(read_body)]

    def refusal(request: Request) -> JSONResponse | None:
        """Why a request is not even looked at, or None."""
        host = request.headers.get("host", "")
        if not LOCAL_HOSTS.fullmatch(host):
            # Stops a hostile domain that resolves to 127.0.0.1 (DNS rebinding).
            return problem(400, "bad_host", "this service only answers to a loopback host name")
        # Browsers say where a request comes from. Another site, or another port of this
        # computer, could not read the answer, but it could start a download or keep this one busy.
        if (request.url.path.startswith("/api/")
                and request.headers.get("sec-fetch-site") in ("cross-site", "same-site")):
            return problem(403, "cross_site", "requests from other websites are not allowed")
        if request.method not in SAFE_METHODS:
            origin = request.headers.get("origin")
            if origin is not None and origin != f"http://{host}":
                return problem(403, "bad_origin", "cross-origin writes are not allowed")
            # A custom header cannot be sent cross-origin without a CORS preflight,
            # and no preflight is ever approved.
            if request.headers.get(CLIENT_HEADER) != "1":
                return problem(403, "missing_client_header", "send the header X-Overstay-Client: 1")
            content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
            if content_type != "application/json":
                return problem(415, "unsupported_media_type", "send application/json")
        return None

    @app.middleware("http")
    async def guard(request: Request, call_next):
        try:
            response = refusal(request) or await call_next(request)
        except Exception as error:  # noqa: BLE001 - never return a traceback or internal path
            log.error("request failed: %s", type(error).__name__)
            response = problem(500, "internal_error", "the request could not be completed")
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(InputError)
    async def input_error(_: Request, error: InputError):
        return problem(422, "input_error", error.message, error.where)

    @app.exception_handler(service.NotFound)
    async def not_found(_: Request, error: service.NotFound):
        return problem(404, "not_found", str(error))

    @app.exception_handler(service.Conflict)
    async def conflict(_: Request, error: service.Conflict):
        return problem(409, "conflict", str(error))

    @app.exception_handler(RequestValidationError)
    async def invalid_parameter(_: Request, error: RequestValidationError):
        # The default response repeats the input, so only the field name is returned.
        where = ".".join(str(part) for part in error.errors()[0]["loc"])
        return problem(422, "input_error", "invalid parameter", where)

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, error: HTTPException):
        code = {404: "not_found", 405: "method_not_allowed", 413: "too_large"}
        return problem(error.status_code, code.get(error.status_code, "http_error"),
                       str(error.detail))

    # The service returns plain JSON data. A handler that wraps it in a JSONResponse itself keeps
    # FastAPI from walking through every value first, which took longer than the answer.

    @app.get("/api/health")
    def health():
        return {"status": "ok", "version": __version__, "policy_version": POLICY_VERSION,
                "lifecycle_policy_version": LIFECYCLE_POLICY_VERSION}

    @app.get("/api/cases")
    def cases(connection: Database, as_of: str | None = None):
        unreadable: list[str] = []
        found = service.list_cases(connection, service.parse_as_of(as_of), unreadable)
        return JSONResponse({"cases": found, "unreadable": unreadable})

    @app.post("/api/cases")
    def import_case(connection: Database, body: Body, new_version: bool = False):
        result = service.import_case(connection, body, new_version=new_version)
        status = 200 if result["status"] == "unchanged" else 201
        return JSONResponse(result, status_code=status)

    @app.get("/api/cases/{case_id}")
    def case(connection: Database, case_id: str, as_of: str | None = None,
             version: int | None = None):
        moment = service.parse_as_of(as_of)
        return JSONResponse(service.case_evidence(connection, case_id, moment, version))

    @app.get("/api/cases/{case_id}/step")
    def step(connection: Database, case_id: str, direction: str, as_of: str | None = None,
             version: int | None = None):
        moment = service.parse_as_of(as_of)
        return {"as_of": service.step_cutoff(connection, case_id, moment, direction, version)}

    @app.post("/api/cases/{case_id}/evaluations")
    def evaluate(connection: Database, case_id: str, body: Body, as_of: str | None = None,
                 version: int | None = None):
        if body.strip() not in ("", "{}"):
            raise InputError("this request takes its cutoff from the query string", "body")
        moment = service.parse_as_of(as_of)
        return JSONResponse(service.evaluate_case(connection, case_id, moment, version))

    @app.get("/api/cases/{case_id}/evaluations")
    def evaluations(connection: Database, case_id: str, as_of: str | None = None):
        moment = service.parse_as_of(as_of)
        return JSONResponse({"evaluations": service.list_evaluations(connection, case_id, moment)})

    @app.get("/api/cases/{case_id}/reviews")
    def reviews(connection: Database, case_id: str, as_of: str | None = None):
        moment = service.parse_as_of(as_of)
        return JSONResponse({"reviews": service.list_reviews(connection, case_id, moment)})

    @app.post("/api/cases/{case_id}/reviews")
    def add_review(connection: Database, case_id: str, body: Body):
        review, created = service.add_review(connection, case_id, body)
        return JSONResponse(review, status_code=201 if created else 200)

    @app.get("/api/cases/{case_id}/relationships")
    def relationships(connection: Database, case_id: str, format: str | None = None,
                      as_of: str | None = None, version: int | None = None):
        moment = service.parse_as_of(as_of)
        if format is None:
            return JSONResponse(service.case_relationships(connection, case_id, moment, version))
        text = service.export_relationships(connection, case_id, format, moment, version)
        return download(text, format, f"{case_id}-relationships")

    @app.get("/api/cases/{case_id}/report")
    def export(connection: Database, case_id: str, format: str = "markdown",
               as_of: str | None = None, version: int | None = None):
        moment = service.parse_as_of(as_of)
        return download(service.export_report(connection, case_id, format, moment, version),
                        format, f"{case_id}-report")

    # Experiments read no stored case and write nothing. An invented organization takes up to half a
    # second of work, though. So a calculation is asked for like a write, with a request that no
    # link, image or other website can send. The two lists without a name calculate nothing.
    def no_body(body: Body):
        if body.strip() not in ("", "{}"):
            raise InputError("this request takes its inputs from the query string", "body")

    calculation = [Depends(no_body)]

    @app.get("/api/experiments")
    def experiments():
        return experiment_catalog.options()

    @app.post("/api/experiments/{name}", dependencies=calculation)
    def experiment(name: str):
        return JSONResponse(experiment_catalog.describe(name))

    @app.post("/api/experiments/{name}/comparison", dependencies=calculation)
    def comparison(name: str, format: str | None = None):
        result = experiment_catalog.comparison(name)
        if format is None:
            return JSONResponse(result)
        if format != "markdown":
            raise InputError("must be markdown", "format")
        return download(comparison_markdown(result), format, f"experiment-{name}")

    @app.post("/api/experiments/{name}/items/{case_id}", dependencies=calculation)
    def experiment_item(name: str, case_id: str):
        return JSONResponse(trace(experiment_catalog.open_experiment(name), case_id))

    @app.get("/api/capacity")
    def capacity():
        return capacity_catalog.options()

    def staffing(name: str, analysts: int | None = None, shift_minutes: int | None = None,
                 shift_start: int | None = None, urgent_target: int | None = None,
                 routine_target: int | None = None, waiting_limit: int | None = None):
        return capacity_catalog.settings_for(name, {
            "analysts": analysts, "shift_minutes": shift_minutes, "shift_start": shift_start,
            "urgent_target": urgent_target, "routine_target": routine_target,
            "waiting_limit": waiting_limit})

    Staffing = Annotated[object, Depends(staffing)]

    @app.post("/api/capacity/{name}", dependencies=calculation)
    def simulate(name: str, settings: Staffing, approach: str | None = None,
                 format: str | None = None):
        result = capacity_catalog.simulation(name, approach, settings)
        if format is None:
            return JSONResponse(result)
        if format != "markdown":
            raise InputError("must be markdown", "format")
        return download(simulation_markdown(result), format, f"capacity-{name}")

    @app.post("/api/capacity/{name}/items/{case_id}", dependencies=calculation)
    def capacity_item(name: str, case_id: str, settings: Staffing, approach: str | None = None):
        stream = capacity_catalog.open_stream(name, approach, settings)
        return JSONResponse(capacity_trace(stream, settings, case_id))

    @app.get("/api/experiments/{rest:path}")
    @app.get("/api/capacity/{rest:path}")
    def calculation_by_link(rest: str):
        raise HTTPException(405, "a calculation starts with POST")

    @app.api_route("/api/{rest:path}", methods=["GET", "POST"])
    def unknown(rest: str):
        return problem(404, "not_found", "no such operation")

    if static_dir is not None and Path(static_dir, "index.html").is_file():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="ui")
    return app

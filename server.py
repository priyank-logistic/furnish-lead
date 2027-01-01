"""Web page and API for transcribing and summarising calls.

  .venv/bin/python server.py

Page: http://localhost:8200    API to try in the browser: http://localhost:8200/docs
Other computers on the network can use the API with the key in api_key.txt. See API.md.
"""
import argparse
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field

import summarize
import transcribe

ROOT = Path(__file__).resolve().parent
PORT = 8200
KEY_FILE = ROOT / "api_key.txt"
OPEN_PAGES = {"/docs", "/openapi.json"}  # describe the API but hold no call data
MAX_BYTES = 500 * 1024 * 1024
JOBS = {}
WORKER = threading.Lock()  # one job at a time, to fit in GPU memory


def load_key():
    """The key other computers must send. Created on first use; delete the file to change it."""
    if not KEY_FILE.exists():
        with os.fdopen(os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.write(secrets.token_urlsafe(32) + "\n")
    key = KEY_FILE.read_text().strip()
    if not key:
        raise SystemExit(f"{KEY_FILE} is empty. Delete it and start again.")
    return key


API_KEY = load_key()
app = FastAPI(
    title="furnish_lead API", version="2.0",
    # Only adds the Authorize button to /docs; check_access does the checking.
    dependencies=[Depends(APIKeyHeader(name="X-API-Key", auto_error=False))],
    description=(
        "`/api/call` turns a recording into text with names and a summary. `/api/main-summary` combines the "
        "summaries of several calls. Other computers must send the `X-API-Key` header.\n\n"
        "The older `/api/transcribe` and `/api/summarize` return a `job_id`; ask `/api/jobs/{job_id}` until "
        "`status` is `done` or `error`."))


@app.middleware("http")
async def check_access(request: Request, call_next):
    """This computer's own page needs no key. Other computers and other websites do."""
    here = {f"{name}:{request.url.port or 80}" for name in ("localhost", "127.0.0.1")}
    origin = request.headers.get("origin")
    own_page = (request.client.host == "127.0.0.1" and request.headers.get("host") in here
                and (not origin or origin.removeprefix("http://") in here))
    sent = request.headers.get("x-api-key", "")
    if not own_page and request.url.path not in OPEN_PAGES \
            and not secrets.compare_digest(sent.encode(), API_KEY.encode()):
        return JSONResponse({"detail": "Missing or wrong X-API-Key header."}, 401)
    if int(request.headers.get("content-length") or 0) > MAX_BYTES:
        return JSONResponse({"detail": "The file is larger than 500 MB."}, 413)
    return await call_next(request)


# Lets a web page served from another computer read the answers. Added last so it also
# covers the errors above; check_access still asks for the key.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"],
                   allow_headers=["X-API-Key", "Content-Type"])


class Line(BaseModel):
    speaker: str
    text: str


class CallSummary(BaseModel):
    call_id: str = Field(min_length=1, max_length=100)
    summary: str | dict = Field(description="`summary` from /api/call, unchanged, or plain text")


class MainSummaryRequest(BaseModel):
    calls: list[CallSummary] = Field(min_length=1, description="All calls with one customer, oldest first")
    language: Literal["English", "Gujarati", "Hindi"] = "English"


class SummaryRequest(BaseModel):
    job_id: str | None = Field(None, description="A finished transcription job")
    lines: list[Line] | None = Field(None, description="Or the conversation itself, instead of job_id")
    language: Literal["English", "Gujarati", "Hindi"] = "English"


def start(work, wait):
    """Run work(job) in the background. With wait, return only when it has finished."""
    key = uuid.uuid4().hex
    job = JOBS[key] = {"job_id": key, "status": "queued", "stage": "waiting", "progress": 0,
                       "result": None, "error": None}

    def run():
        with WORKER:
            job.update(status="processing")
            try:
                job.update(result=work(job), stage="done", progress=1, status="done")
            except (ValueError, subprocess.CalledProcessError) as err:
                job.update(stage="error", error=str(err), status="error")
            except Exception as err:
                traceback.print_exc()
                job.update(stage="error", error=f"Processing failed: {err}", status="error")

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    if wait:
        thread.join()
    return job


def finished(job):
    """The result of a finished job, or its problem as an HTTP error."""
    if job["status"] == "error":
        raise HTTPException(422, job["error"])
    return job["result"]


def save_upload(file):
    """Keep an uploaded recording in recordings/ under a safe, unique name."""
    name = Path((file.filename or "").replace("\\", "/"))
    stem = re.sub(r"[^\w .-]", "_", name.stem).strip(" .")[:80] or "recording"
    ext = re.sub(r"[^\w.]", "", name.suffix)[:10]
    path = ROOT / "recordings" / f"{stem}_{time.strftime('%Y%m%d-%H%M%S')}_{uuid.uuid4().hex[:4]}{ext}"
    with path.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    return path


def transcribe_file(job, path, language, speakers, names):
    args = argparse.Namespace(language=None if language == "auto" else language, speakers=speakers,
                              device="auto", names=names)
    job["stage"] = "starting"
    try:
        return transcribe.process(path, args, lambda stage, done=0: job.update(stage=stage, progress=done))
    except (ValueError, subprocess.CalledProcessError) as err:
        path.unlink(missing_ok=True)
        raise ValueError("This file could not be read as audio. Try another recording.") from err


@app.get("/", include_in_schema=False)
def page():
    return FileResponse(ROOT / "index.html", headers={"Cache-Control": "no-store"})


@app.post("/api/call", tags=["Main"])
def process_call(
    file: UploadFile = File(description="The recording: MP3, WAV, M4A, AMR, OGG and others"),
    call_id: str = Form(min_length=1, max_length=100, description="Your id for the call; returned unchanged"),
    person1: str = Form(min_length=1, max_length=60, description="The person who speaks first"),
    person2: str = Form(min_length=1, max_length=60, description="The other person"),
    language: Literal["auto", "gu", "hi", "en"] = Form("auto", description="Language spoken on the call"),
    summary_language: Literal["English", "Gujarati", "Hindi"] = Form("English"),
):
    """Transcribe and summarise one call. Answers when both are finished, which can take minutes."""
    people = [person1.strip(), person2.strip()]
    if not all(people) or people[0] == people[1]:
        raise HTTPException(422, "person1 and person2 must be two different names.")
    path = save_upload(file)

    def work(job):
        result = transcribe_file(job, path, language, 2, people)
        job["stage"] = "summary"
        summary = problem = None
        try:
            summary = summarize.summarize(result, summary_language)
        except ValueError as err:  # the transcript is still useful without its summary
            problem = str(err)
        return {"call_id": call_id, "person1": people[0], "person2": people[1], "language": result["language"],
                "transcript": result["lines"], "summary": summary, "summary_error": problem}

    return finished(start(work, wait=True))


@app.post("/api/main-summary", tags=["Main"])
def summarize_all_calls(body: MainSummaryRequest):
    """Combine the summaries of all calls with one customer into one overall summary."""
    def work(job):
        job["stage"] = "summary"
        return summarize.main_summary([call.model_dump() for call in body.calls], body.language)

    answer = finished(start(work, wait=True))
    return {"call_ids": [call.call_id for call in body.calls], "main_summary": answer}


@app.post("/api/transcribe", status_code=202, tags=["Transcription"])
def transcribe_call(
    file: UploadFile = File(description="The recording: MP3, WAV, M4A, AMR, OGG and others"),
    language: Literal["auto", "gu", "hi", "en"] = Form("auto"),
    speakers: int = Form(2, ge=0, le=10, description="People on the call; 0 = work it out"),
    names: str = Form("", description="Comma-separated names, in the order they first speak"),
    wait: bool = False,
):
    """Turn a recording into text, with the speaker and time of each line."""
    path = save_upload(file)
    people = [n.strip()[:60] for n in names.split(",") if n.strip()]
    return start(lambda job: transcribe_file(job, path, language, speakers, people), wait)


@app.post("/api/summarize", status_code=202, tags=["Summary"])
def summarize_call(body: SummaryRequest, wait: bool = False):
    """Summarise a call: summary, requests, next steps and unclear parts."""
    if (body.job_id is None) == (body.lines is None):
        raise HTTPException(400, "Send either job_id or lines.")
    if body.lines is not None:
        source = {"file": f"api_{time.strftime('%Y%m%d-%H%M%S')}_{uuid.uuid4().hex[:4]}",
                  "lines": [line.model_dump() for line in body.lines]}
    else:
        source = (JOBS.get(body.job_id) or {}).get("result")
        if not source or "lines" not in source:
            raise HTTPException(404, "No finished transcript with this job_id. Transcribe the recording again.")

    def work(job):
        job["stage"] = "summary"
        return summarize.summarize(source, body.language)

    return start(work, wait)


@app.get("/api/jobs/{job_id}", tags=["Jobs"])
def get_job(job_id: str):
    """Check a job. `result` is filled in when `status` is `done`."""
    if job_id not in JOBS:
        raise HTTPException(404, "Job not found. The server may have restarted.")
    return JOBS[job_id]


def network_address():
    """This computer's address on the local network. Sends nothing."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=PORT)
    port = p.parse_args().port
    print(f"Page: http://localhost:{port}   API: http://{network_address()}:{port}/docs   "
          f"Key for other computers: {KEY_FILE}   (Ctrl+C to stop)", flush=True)
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning")

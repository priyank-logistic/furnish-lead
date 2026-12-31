"""Web page and API for transcribing and summarising calls.

  .venv/bin/python server.py

Page: http://localhost:8200    API to try in the browser: http://localhost:8200/docs
"""
import argparse
import re
import shutil
import subprocess
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

import summarize
import transcribe

ROOT = Path(__file__).resolve().parent
PORT = 8200
HOSTS = {f"localhost:{PORT}", f"127.0.0.1:{PORT}"}
MAX_BYTES = 500 * 1024 * 1024
JOBS = {}
WORKER = threading.Lock()  # one job at a time, to fit in GPU memory

app = FastAPI(title="furnish_lead API", version="1.0", description=(
    "Turn call recordings into text with speaker names, and summarise them. Both take time, so each "
    "request returns a `job_id`; ask `/api/jobs/{job_id}` until `status` is `done` or `error`. "
    "Add `?wait=true` to get the finished result in one request instead."))


@app.middleware("http")
async def only_this_computer(request: Request, call_next):
    """Refuse other websites that try to reach this server through the browser."""
    origin = request.headers.get("origin")
    if request.headers.get("host") not in HOSTS or (origin and origin.removeprefix("http://") not in HOSTS):
        return JSONResponse({"detail": "Only available on this computer, at localhost."}, 403)
    if int(request.headers.get("content-length") or 0) > MAX_BYTES:
        return JSONResponse({"detail": "The file is larger than 500 MB."}, 413)
    return await call_next(request)


class Line(BaseModel):
    speaker: str
    text: str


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


@app.get("/", include_in_schema=False)
def page():
    return FileResponse(ROOT / "index.html", headers={"Cache-Control": "no-store"})


@app.post("/api/transcribe", status_code=202, tags=["Transcription"])
def transcribe_call(
    file: UploadFile = File(description="The recording: MP3, WAV, M4A, AMR, OGG and others"),
    language: Literal["auto", "gu", "hi", "en"] = Form("auto"),
    speakers: int = Form(2, ge=0, le=10, description="People on the call; 0 = work it out"),
    names: str = Form("", description="Comma-separated names, in the order they first speak"),
    wait: bool = False,
):
    """Turn a recording into text, with the speaker and time of each line."""
    name = Path((file.filename or "").replace("\\", "/"))
    stem = re.sub(r"[^\w .-]", "_", name.stem).strip(" .")[:80] or "recording"
    ext = re.sub(r"[^\w.]", "", name.suffix)[:10]
    path = ROOT / "recordings" / f"{stem}_{time.strftime('%Y%m%d-%H%M%S')}_{uuid.uuid4().hex[:4]}{ext}"
    with path.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    args = argparse.Namespace(language=None if language == "auto" else language, speakers=speakers, device="auto",
                              names=[n.strip()[:60] for n in names.split(",") if n.strip()])

    def work(job):
        job["stage"] = "starting"
        try:
            return transcribe.process(path, args, lambda stage, done=0: job.update(stage=stage, progress=done))
        except (ValueError, subprocess.CalledProcessError) as err:
            path.unlink(missing_ok=True)
            raise ValueError("This file could not be read as audio. Try another recording.") from err

    return start(work, wait)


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


if __name__ == "__main__":
    print(f"Page: http://localhost:{PORT}   API: http://localhost:{PORT}/docs   (Ctrl+C to stop)", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")

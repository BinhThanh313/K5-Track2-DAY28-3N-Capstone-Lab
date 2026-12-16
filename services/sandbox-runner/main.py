import platform
import threading

import docker
import shared as s
from fastapi import FastAPI, Header, HTTPException
from prometheus_client import Counter
from pydantic import BaseModel, ConfigDict, Field

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
runs = Counter("day28_sandbox_runs", "Sandbox runs", ["outcome"])
slots = threading.BoundedSemaphore(2)
IMAGE = "python:3.12-slim"


class Job(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=8000)


@app.get("/health")
def health():
    with_client = docker.from_env()
    try:
        with_client.images.get(IMAGE)
        return {"status": "ok"}
    finally:
        with_client.close()


@app.get("/metrics")
def metrics(authorization: str = Header(default="")):
    s.require_service(authorization, "METRICS_TOKEN")
    return s.metrics()


def runtime(client):
    return "runsc" if "runsc" in client.info()["Runtimes"] else "runc"


@app.get("/probe")
def probe(authorization: str = Header(default="")):
    s.require_service(authorization, "SANDBOX_TOKEN")
    client = docker.from_env()
    try:
        return {"kernel": platform.release(), "runtime": runtime(client)}
    finally:
        client.close()


@app.post("/run")
def run(job: Job, authorization: str = Header(default="")):
    import time

    s.require_service(authorization, "SANDBOX_TOKEN")
    if not slots.acquire(blocking=False):
        raise HTTPException(429)
    outcome = "error"
    client = c = None
    try:
        client = docker.from_env()
        c = client.containers.create(
            IMAGE,
            ["python", "-I", "-c", job.code],
            network_mode="none",
            read_only=True,
            cap_drop=["ALL"],
            security_opt=["no-new-privileges:true"],
            pids_limit=32,
            mem_limit="128m",
            memswap_limit="128m",
            nano_cpus=500000000,
            user="65534:65534",
            tmpfs={"/tmp": "rw,noexec,nosuid,nodev,size=16m,mode=1777"},
            runtime=runtime(client),
            log_config=docker.types.LogConfig(
                type="json-file", config={"max-size": "64k", "max-file": "1"}
            ),
        )
        start = time.monotonic()
        c.start()
        while True:
            c.reload()
            if not c.attrs["State"]["Running"]:
                code = c.attrs["State"]["ExitCode"]
                outcome = "ok" if code == 0 else "error"
                break
            if time.monotonic() - start >= 10:
                c.kill()
                c.reload()
                code = 137
                outcome = "timeout"
                break
            time.sleep(0.15)
        return {
            "exit_code": code,
            "timed_out": outcome == "timeout",
            "stdout": c.logs(stderr=False).decode(errors="replace")[:4000],
            "stderr": c.logs(stdout=False).decode(errors="replace")[:2000],
            "oom_killed": c.attrs["State"]["OOMKilled"],
            "runtime": c.attrs["HostConfig"]["Runtime"],
            "seconds": round(time.monotonic() - start, 3),
        }
    finally:
        try:
            if c is not None:
                c.remove(force=True)
        finally:
            if client:
                client.close()
            slots.release()
            runs.labels(outcome).inc()

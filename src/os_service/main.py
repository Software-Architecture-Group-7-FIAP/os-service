from importlib.metadata import version

from fastapi import FastAPI

app = FastAPI(title="os-service", version=version("os-service"))


@app.get("/health/live", tags=["health"])
def liveness() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"])
def readiness() -> dict[str, str]:
    return {"status": "ok"}


import os
from contextlib import asynccontextmanager

import numpy as np
import torch
import timesfm
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field


API_KEY = os.getenv("TIMESFM_API_KEY", "")
MODEL_ID = "google/timesfm-2.5-200m-pytorch"
model = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global model

    torch.set_float32_matmul_precision("high")

    model = timesfm.TimesFM_2p5_200M_torch.from_pretrained(
        MODEL_ID,
        torch_compile=False,
    )

    model.compile(
        timesfm.ForecastConfig(
            max_context=512,
            max_horizon=1,
            normalize_inputs=True,
            per_core_batch_size=4,
            use_continuous_quantile_head=True,
            force_flip_invariance=True,
            infer_is_positive=True,
            fix_quantile_crossing=True,
        )
    )

    yield
    model = None


app = FastAPI(
    title="Predictor TimesFM Service",
    version="1.0.0",
    lifespan=lifespan,
)


class ForecastRequest(BaseModel):
    series: list[list[float]] = Field(min_length=1, max_length=32)


@app.get("/health")
def health():
    return {
        "status": "ok" if model is not None else "loading",
        "model": MODEL_ID,
    }


@app.post("/forecast")
def forecast(
    payload: ForecastRequest,
    x_timesfm_key: str | None = Header(default=None),
):
    if not API_KEY or x_timesfm_key != API_KEY:
        raise HTTPException(status_code=401, detail="Unauthorized")

    if model is None:
        raise HTTPException(status_code=503, detail="Model is loading")

    inputs = []

    for series in payload.series:
        if len(series) < 8:
            raise HTTPException(
                status_code=422,
                detail="Every series must contain at least 8 values",
            )

        values = np.asarray(series[-512:], dtype=np.float32)

        if not np.all(np.isfinite(values)):
            raise HTTPException(
                status_code=422,
                detail="Series contains invalid values",
            )

        inputs.append(values)

    try:
        point, _ = model.forecast(
            horizon=1,
            inputs=inputs,
        )

        predictions = [
            max(0.0, float(value))
            for value in point[:, 0]
        ]

        return {
            "model": MODEL_ID,
            "forecasts": predictions,
        }

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"TimesFM forecasting failed: {exc}",
        ) from exc

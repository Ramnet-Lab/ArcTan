from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, Field, model_validator


class Observer(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    height_m: float = Field(default=2.0, ge=0, le=10000)


class TLEInput(BaseModel):
    line1: str
    line2: str
    name: str = "UNKNOWN"


class TimeWindow(BaseModel):
    start_utc: datetime
    end_utc: datetime

    @model_validator(mode="after")
    def validate_range(self) -> "TimeWindow":
        if self.end_utc <= self.start_utc:
            raise ValueError("end_utc must be after start_utc")
        return self


class BBox(BaseModel):
    bbox: list[float] = Field(description="[min_lon, min_lat, max_lon, max_lat]")

    @model_validator(mode="after")
    def validate_bbox(self) -> "BBox":
        if len(self.bbox) != 4:
            raise ValueError("bbox must contain exactly 4 values")
        min_lon, min_lat, max_lon, max_lat = self.bbox
        if min_lon >= max_lon or min_lat >= max_lat:
            raise ValueError("bbox values are invalid")
        if min_lat < -90 or max_lat > 90 or min_lon < -180 or max_lon > 180:
            raise ValueError("bbox out of bounds")
        return self


class Sampling(BaseModel):
    timestep_s: int = Field(default=5, ge=1)
    grid_m: int = Field(default=500, ge=10)


class JobOptions(BaseModel):
    lighting_filter: bool = False
    curvature: bool = True
    refraction: bool = False
    compute_workers: int | None = Field(default=None, ge=1)


class ViewshedJobRequest(BaseModel):
    observer: Observer
    tle: TLEInput
    time_window: TimeWindow
    aoi: BBox
    sampling: Sampling = Sampling()
    options: JobOptions = JobOptions()


class JobCreateResponse(BaseModel):
    job_id: str
    status: str
    cache_hit: bool


class JobStatusResponse(BaseModel):
    job_id: str
    status: str
    progress_pct: int = 0
    eta_s: int | None = None
    time_index_done: int = 0
    time_index_total: int = 0
    error: str | None = None

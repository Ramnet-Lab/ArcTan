from __future__ import annotations

from pydantic import BaseModel, Field


class Observer(BaseModel):
    lat: float = Field(ge=-85, le=85)
    lon: float = Field(ge=-180, le=180)
    height_m: float = Field(default=2.0, ge=0, le=10000)


class HorizonSampling(BaseModel):
    azimuth_step_deg: float = Field(default=2.0, gt=0.1, le=30)
    refraction_coeff: float = Field(default=0.0, ge=0.0, le=0.5)


class HorizonSplatRequest(BaseModel):
    observer: Observer
    sampling: HorizonSampling = HorizonSampling()


class TargetPoint(BaseModel):
    lat: float = Field(ge=-85, le=85)
    lon: float = Field(ge=-180, le=180)


class TerrainProfileSampling(BaseModel):
    refraction_coeff: float = Field(default=0.0, ge=0.0, le=0.5)


class TerrainProfileRequest(BaseModel):
    observer: Observer
    target: TargetPoint
    sampling: TerrainProfileSampling = TerrainProfileSampling()

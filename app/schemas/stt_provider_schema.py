from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class STTProviderConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool = True
    priority: int = 100
    model: Optional[str] = None
    endpoint: Optional[str] = None
    api_key: Optional[str] = None
    api_key_env: Optional[str] = None
    timeout_seconds: int = Field(default=300, ge=1, le=3600)
    concurrency_limit: int = Field(default=1, ge=1, le=16)


class STTProviderConfigPublic(BaseModel):
    enabled: bool = True
    priority: int = 100
    model: Optional[str] = None
    endpoint: Optional[str] = None
    api_key_configured: bool = False
    api_key_env: Optional[str] = None
    timeout_seconds: int = Field(default=300, ge=1, le=3600)
    concurrency_limit: int = Field(default=1, ge=1, le=16)


class STTProviderConfigResponse(BaseModel):
    active_provider: str
    fallback_providers: List[str] = Field(default_factory=list)
    retry_attempts: int = Field(default=1, ge=0, le=10)
    retry_backoff_seconds: float = Field(default=0.2, ge=0.0, le=60.0)
    request_timeout_seconds: int = Field(default=600, ge=1, le=3600)
    providers: Dict[str, STTProviderConfigPublic] = Field(default_factory=dict)


class STTProviderConfigPatchRequest(BaseModel):
    active_provider: Optional[str] = None
    fallback_providers: Optional[List[str]] = None
    retry_attempts: Optional[int] = Field(default=None, ge=0, le=10)
    retry_backoff_seconds: Optional[float] = Field(default=None, ge=0.0, le=60.0)
    request_timeout_seconds: Optional[int] = Field(default=None, ge=1, le=3600)
    providers: Dict[str, STTProviderConfig] = Field(default_factory=dict)


class STTProviderTestRequest(BaseModel):
    provider: str


class STTProviderHealth(BaseModel):
    provider: str
    status: str
    message: str
    is_local: bool


class STTProviderHealthResponse(BaseModel):
    active_provider: str
    providers: List[STTProviderHealth] = Field(default_factory=list)

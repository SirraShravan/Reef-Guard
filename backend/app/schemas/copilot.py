from typing import Any

from pydantic import BaseModel, Field


class CopilotQueryRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    basin_id: str | None = None
    forecast_hour: int = 0
    selected_detection_id: str | None = None
    selected_hotspot_id: str | None = None


class CopilotDbReference(BaseModel):
    server: str
    tool: str
    querySummary: str
    latencyMs: int
    recordCount: int


class CopilotAction(BaseModel):
    label: str
    type: str
    targetId: str | None = None
    forecastHour: int | None = None
    mode: str | None = None


class CopilotMessageOut(BaseModel):
    id: str
    role: str = 'assistant'
    timestamp: str
    content: str
    mcpCalls: list[CopilotDbReference] = Field(default_factory=list)
    citations: list[dict[str, Any]] = Field(default_factory=list)
    actions: list[CopilotAction] = Field(default_factory=list)


class CopilotQueryResponse(BaseModel):
    message: CopilotMessageOut

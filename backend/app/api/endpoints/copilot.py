from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.copilot import CopilotQueryRequest, CopilotQueryResponse
from app.services.copilot_service import copilot_service

router = APIRouter(prefix='/copilot', tags=['AI Copilot'])


@router.post(
    '/query',
    response_model=CopilotQueryResponse,
    summary='Query the database-grounded marine intelligence assistant',
)
def query_copilot(
    payload: CopilotQueryRequest,
    db: Session = Depends(get_db),
) -> CopilotQueryResponse:
    return copilot_service.query(db, payload)

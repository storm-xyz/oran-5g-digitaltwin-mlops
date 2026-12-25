"""
Network state forecasting endpoints.
"""

from typing import Optional
from fastapi import APIRouter
from starlette.concurrency import run_in_threadpool
from core.state import forecaster, model_manager

router = APIRouter(tags=["Forecasting"])


@router.get('/api/forecast')
async def api_forecast(cell_id: Optional[str] = None):
    """Next-reading forecast for one cell (default: the most recently updated one)."""
    result = await run_in_threadpool(forecaster.forecast, model_manager=model_manager, cell_id=cell_id)
    return result

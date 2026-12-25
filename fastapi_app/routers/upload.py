"""
Dataset upload and background training status endpoints.
"""

from fastapi import APIRouter, UploadFile, File, Form, BackgroundTasks, Depends
from core.security import require_api_key
from core.state import upload_status
from services.upload_service import handle_csv_upload

router = APIRouter(tags=["Dataset Upload & Training"])


@router.post('/api/data/upload', dependencies=[Depends(require_api_key)])
async def api_data_upload(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    target_column: str = Form(default="is_anomaly"),
):
    """
    Upload a CSV dataset and trigger background model training.
    Query /api/data/status for live progress.
    """
    return await handle_csv_upload(file, target_column, background_tasks)


@router.get('/api/data/status')
async def api_data_status():
    """Returns the current status of the dataset upload and auto-retraining pipeline."""
    return upload_status

from fastapi import APIRouter

from app.modules.ai.batch_grading_router import router as batch_grading_router
from app.modules.ai.chat_actions_router import router as chat_actions_router
from app.modules.ai.chat_router import router as chat_router
from app.modules.ai.providers_router import router as providers_router
from app.modules.ai.tasks_router import router as tasks_router

router = APIRouter(prefix="/ai", tags=["ai"])
router.include_router(providers_router)
router.include_router(tasks_router)
router.include_router(batch_grading_router)
router.include_router(chat_router)
router.include_router(chat_actions_router)

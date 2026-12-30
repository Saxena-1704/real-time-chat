from fastapi import APIRouter

from app.auth.routes import router as auth_router
from app.routes.conversations import router as conversations_router
from app.routes.messages import router as messages_router
from app.routes.users import router as users_router
from app.websockets.routes import router as ws_router

router = APIRouter()
router.include_router(auth_router)
router.include_router(conversations_router)
router.include_router(messages_router)
router.include_router(users_router)
router.include_router(ws_router)

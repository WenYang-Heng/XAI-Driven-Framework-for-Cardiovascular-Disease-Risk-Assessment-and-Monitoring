from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.models import ChatbotMessageRequest, ChatbotMessageResponse
from app.services import ai_events, ai_usage_limit, auth, chatbot_emergency, chatbot_service
from app.services.ai_usage_limit import VisitorAddress
from app.services.chatbot_what_if import InvalidLevers


router = APIRouter(prefix="/api/chatbot", tags=["chatbot"])

# Only read here. The session is checked in the handlers, after the emergency check: an expired session or a slow sign-in
# service must never hold back "call 999".
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]

INVALID_LEVERS = {"code": "INVALID_WHAT_IF", "message": "That what-if can't be tried. Please ask again."}


@router.post("/message", response_model=ChatbotMessageResponse)
async def send_chatbot_message(request: ChatbotMessageRequest, credentials: Credentials, address: VisitorAddress) -> dict:
    if not request.message.strip():
        raise HTTPException(status_code=422, detail="Message cannot be empty.")
    if chatbot_emergency.assess(request.message) == "emergency":
        return chatbot_service.emergency_payload(request.message)
    actor = await auth.optional_actor(credentials)
    ai_usage_limit.count_use(actor.id if actor else address, "chatbot")

    try:
        return await chatbot_service.generate_chatbot_message(
            message=request.message,
            page_context=request.page_context,
            conversation_history=request.conversation_history,
            actor=actor,
            what_if_levers=request.what_if_levers,
            from_chip=request.from_chip,
        )
    except InvalidLevers as error:
        raise HTTPException(status_code=422, detail=INVALID_LEVERS) from error
    except Exception as error:
        ai_events.record("chatbot", "error")
        raise HTTPException(status_code=500, detail=f"Unable to generate chatbot reply: {error}") from error


@router.post("/stream")
async def stream_chatbot_message(request: ChatbotMessageRequest, credentials: Credentials, address: VisitorAddress) -> StreamingResponse:
    """Same request as /message; the reply arrives as server-sent events (`delta` ... `done`).
    The `done` payload has the same shape as the /message response.

    The turn (guideline search, what-if scoring through server-ml) is awaited here, on the app's event loop,
    before the response starts; the stream itself only carries the single AI call."""
    if not request.message.strip():
        raise HTTPException(status_code=422, detail="Message cannot be empty.")
    if chatbot_emergency.assess(request.message) == "emergency":
        payload = chatbot_service.emergency_payload(request.message)
        return StreamingResponse(iter([chatbot_service._sse("done", payload)]), media_type="text/event-stream")
    actor = await auth.optional_actor(credentials)
    ai_usage_limit.count_use(actor.id if actor else address, "chatbot")

    try:
        turn = await chatbot_service.prepare_turn(
            request.message,
            request.page_context,
            request.conversation_history,
            actor=actor,
            what_if_levers=request.what_if_levers,
            from_chip=request.from_chip,
        )
    except InvalidLevers as error:
        raise HTTPException(status_code=422, detail=INVALID_LEVERS) from error
    except Exception:
        # Retrieval never raises, but never leave the client hanging.
        ai_events.record("chatbot", "error")
        return StreamingResponse(
            iter([chatbot_service._sse("error", {"detail": "Unable to generate chatbot reply."})]),
            media_type="text/event-stream",
        )

    return StreamingResponse(
        chatbot_service.stream_chatbot_events(turn),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

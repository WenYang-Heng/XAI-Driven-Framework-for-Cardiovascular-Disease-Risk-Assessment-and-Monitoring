from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.models import ChatbotMessageRequest, ChatbotMessageResponse
from app.services import chatbot_service
from app.services.auth import OptionalSession
from app.services.chatbot_what_if import InvalidLevers


router = APIRouter(prefix="/api/chatbot", tags=["chatbot"])

INVALID_LEVERS = {"code": "INVALID_WHAT_IF", "message": "That what-if can't be tried. Please ask again."}


@router.post("/message", response_model=ChatbotMessageResponse)
async def send_chatbot_message(request: ChatbotMessageRequest, actor: OptionalSession) -> dict:
    if not request.message.strip():
        raise HTTPException(status_code=422, detail="Message cannot be empty.")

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
        raise HTTPException(status_code=500, detail=f"Unable to generate chatbot reply: {error}") from error


@router.post("/stream")
async def stream_chatbot_message(request: ChatbotMessageRequest, actor: OptionalSession) -> StreamingResponse:
    """Same request as /message; the reply arrives as server-sent events (`delta` ... `done`).
    The `done` payload has the same shape as the /message response.

    The turn (guideline search, what-if scoring through server-ml) is awaited here, on the app's event loop,
    before the response starts; the stream itself only carries the single AI call."""
    if not request.message.strip():
        raise HTTPException(status_code=422, detail="Message cannot be empty.")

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
        return StreamingResponse(
            iter([chatbot_service._sse("error", {"detail": "Unable to generate chatbot reply."})]),
            media_type="text/event-stream",
        )

    return StreamingResponse(
        chatbot_service.stream_chatbot_events(turn),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

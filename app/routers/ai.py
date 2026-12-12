from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from .. import models as m, schemas
from ..database import get_db
from ..deps import get_current_user
from ..services import assistant, llm

router = APIRouter(prefix="/api/ai", tags=["AI Financial Assistant"])


def _unavailable(exc: llm.LLMError) -> str:
    """User-safe message: provider error (key already redacted) + actionable hint."""
    return f"AI service unavailable: {exc}" + (f" -> {exc.hint}" if exc.hint else "")


@router.get("/status")
def ai_status(user: m.User = Depends(get_current_user)):
    mode = llm.active_mode()
    return {"mode": mode, "provider": assistant.get_provider_name(mode), "warning": llm.config_warning(),
            "note": "Set LLM_PROVIDER and the API key in .env to enable a real LLM" if mode == "demo" else "Live LLM"}


@router.post("/diagnose")
def diagnose(user: m.User = Depends(get_current_user)):
    """Runs the step-by-step Gemini connectivity check (key format, model list, test call). Key is never returned."""
    return llm.diagnose()


@router.post("/chat", response_model=schemas.ChatOut)
def chat(body: schemas.ChatIn, user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.conversation_id:
        conv = db.query(m.AIConversation).filter_by(id=body.conversation_id, user_id=user.id).first()
        if not conv:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    else:
        conv = m.AIConversation(user_id=user.id, title=body.message[:60])
        db.add(conv)
        db.flush()
    history = [{"role": x.role, "content": x.content} for x in conv.messages[-6:]]
    try:
        text, meta = assistant.run(db, user, body.message, history)
    except llm.LLMError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, _unavailable(exc))
    db.add(m.AIMessage(conversation_id=conv.id, role="user", content=body.message))
    reply = m.AIMessage(conversation_id=conv.id, role="assistant", content=text, meta=meta)
    db.add(reply)
    db.commit()
    db.refresh(reply)
    return {"conversation_id": conv.id, "reply": reply}


@router.post("/analyze")
def analyze(user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """One-click spending analysis (no conversation stored)."""
    try:
        text, meta = assistant.run(db, user, "Analyze my spending this month and give personalised budgeting suggestions", [])
    except llm.LLMError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, _unavailable(exc))
    return {"analysis": text, "meta": meta}


@router.get("/conversations", response_model=list[schemas.ConversationOut])
def conversations(user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    return (db.query(m.AIConversation).filter_by(user_id=user.id)
            .order_by(m.AIConversation.updated_at.desc()).limit(30).all())


@router.get("/conversations/{cid}/messages", response_model=list[schemas.MessageOut])
def messages(cid: int, user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    conv = db.query(m.AIConversation).filter_by(id=cid, user_id=user.id).first()
    if not conv:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    return conv.messages


@router.delete("/conversations/{cid}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(cid: int, user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    conv = db.query(m.AIConversation).filter_by(id=cid, user_id=user.id).first()
    if not conv:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    db.delete(conv)
    db.commit()

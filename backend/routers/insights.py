from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from middleware.auth import require_customer
from models import User
from schemas.insights import InsightsOut
from services import insights_service
from utils.rate_limit import limiter

router = APIRouter(prefix="/insights", tags=["Insights (Gemini)"])


@router.get("/me", response_model=InsightsOut)
@limiter.limit(settings.RATE_LIMIT_INSIGHTS)
def my_order_insights(request: Request, refresh: bool = Query(False, description="Ignore a cached AI answer and ask Gemini again"),
                      user: User = Depends(require_customer), db: Session = Depends(get_db)):
    """'My Order Insights': spending summary, favourite dishes/restaurants, ordering patterns and AI-written
    recommendations for the authenticated customer. Always scoped to the caller's own orders. If Gemini is not configured,
    busy or returns something invalid, the response still contains the computed statistics plus rules-based text
    (see `ai.status`)."""
    return insights_service.get_insights(db, user, refresh)

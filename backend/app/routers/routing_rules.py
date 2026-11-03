"""Routing rules router — staff-configurable keyword → specialty mapping."""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models.routing_rule import RoutingRule
from app.models.specialty import Specialty

router = APIRouter()


@router.get("/routing-rules", summary="List all routing rules")
async def list_routing_rules(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(RoutingRule, Specialty)
        .join(Specialty, RoutingRule.specialty_id == Specialty.id)
        .order_by(RoutingRule.priority)
    )
    rows = result.all()
    return [
        {
            "id": str(r.id),
            "keyword": r.keyword,
            "keyword_hi": r.keyword_hi,
            "specialty_name": s.name,
            "specialty_name_hi": s.name_hi,
            "is_urgent": r.is_urgent,
            "priority": r.priority,
            "is_active": r.is_active,
        }
        for r, s in rows
    ]

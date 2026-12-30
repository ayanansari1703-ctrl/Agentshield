"""Attack Lab endpoints. Manager only: the lab is a demonstration tool, and its
gateway-off path is restricted further by DEMO_MODE (see app/attacklab.py)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import attacklab
from app.api.deps import require_role
from app.core.config import Settings, get_settings
from app.core.roles import Role
from app.db.base import get_db
from app.db.models import User
from app.schemas.attacklab import CaseOut, Comparison, RunAll

router = APIRouter(prefix="/attack-lab", tags=["attack-lab"])


@router.get("", response_model=list[CaseOut])
def list_cases(_: User = Depends(require_role(Role.MANAGER))) -> list[CaseOut]:
    return [CaseOut(**case, simulated=attacklab.SIMULATED) for case in attacklab.CASES]


@router.post("/run", response_model=RunAll)
def run(
    user: User = Depends(require_role(Role.MANAGER)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RunAll:
    return attacklab.run_all(db, user, settings)


@router.post("/compare", response_model=Comparison)
def compare(
    user: User = Depends(require_role(Role.MANAGER)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Comparison:
    return attacklab.compare(db, user, settings)

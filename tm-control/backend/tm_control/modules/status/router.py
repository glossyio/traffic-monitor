"""GET /status, the report of every module's check groups (any user), POST /status/rescan (admins), which runs
the checks again instead of returning the cached report, and PUT /status/steps (admins), which hides the home page's
setup steps for the place in use or shows them again."""

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from tm_control.core.auth import Audit, User
from tm_control.core.checks import Report
from tm_control.core.errors import ApiError
from tm_control.modules.auth.deps import current_user, require_admin
from tm_control.modules.location import setup_marks
from tm_control.modules.location.places import Places

router = APIRouter(prefix="/status", tags=["status"])


class StepsHiddenIn(BaseModel):
    hidden: bool


class StepsHiddenOut(BaseModel):
    hidden: bool


@router.get("", response_model=Report)
def status(request: Request, user: User = Depends(current_user)):
    return request.app.state.status.report()


@router.post("/rescan", response_model=Report)
def rescan(request: Request, admin: User = Depends(require_admin)):
    Audit(request.app.state.state).record(admin.id, "status.rescan")
    return request.app.state.status.report(force=True)


@router.put("/steps", response_model=StepsHiddenOut)
def steps_hidden(body: StepsHiddenIn, request: Request, admin: User = Depends(require_admin)):
    """Hide the setup steps for the place in use, or show them. Hiding with no place in use is 409 `no_place`."""
    state = request.app.state.state
    place = Places(state).in_use()
    audit = Audit(state)
    if body.hidden:
        if place is None:
            raise ApiError(409, "no_place", "This device has no place in use yet.")
        setup_marks.hide(state, place.id)
        audit.record(admin.id, "status.steps_hidden", place.id)
    else:
        setup_marks.show(state)
        audit.record(admin.id, "status.steps_shown", None if place is None else place.id)
    request.app.state.status.expire()
    return StepsHiddenOut(hidden=body.hidden)

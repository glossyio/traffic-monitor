"""tm-control's feature modules. Each one adds a Module to MODULES; create_app mounts their routers."""

from dataclasses import dataclass

from fastapi import APIRouter

from tm_control.core.checks import CheckGroup


@dataclass(frozen=True)
class Module:
    id: str
    router: APIRouter  # mounted under /api/v1
    root_router: APIRouter | None = None  # mounted at the app root, for the few non-API paths such as GET /logout
    check_groups: tuple[CheckGroup, ...] = ()  # in the status report, in MODULES order


# The modules import Module from here, so they come after it.
from tm_control.modules import (  # noqa: E402
    account, apps, auth, cameras, detection, hardware, jobs, location, network, secrets, services, setup, status,
    system, time, update,
)
from tm_control.modules.pictures.router import module as pictures_module  # noqa: E402  (see pictures/__init__.py)
from tm_control.modules.radars.router import module as radars_module  # noqa: E402  (see radars/__init__.py)
from tm_control.modules.sharing.router import module as sharing_module  # noqa: E402  (see sharing/__init__.py)

MODULES: list[Module] = [
    auth.module,
    setup.module,
    account.module,
    jobs.module,
    secrets.module,
    detection.module,
    location.module,
    radars_module,
    sharing_module,
    cameras.module,
    pictures_module,
    status.module,
    services.module,
    apps.module,
    hardware.module,
    network.module,
    system.module,
    time.module,
    update.module,
]

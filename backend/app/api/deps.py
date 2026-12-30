from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Role, User
from app.security import require

DB = Annotated[Session, Depends(get_db)]
Viewer = Annotated[User, Depends(require(Role.VIEWER))]
Analyst = Annotated[User, Depends(require(Role.ANALYST))]
Admin = Annotated[User, Depends(require(Role.ADMIN))]

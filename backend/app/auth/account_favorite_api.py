"""Private favorites owned by the account session, with serialized writes."""
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth.account_api import (
    AuthProblem, AuthRoute, csrf_invalid, current_account, read_csrf_context, unauthenticated, utc,
)
from app.auth.account_favorite_models import AccountFavoriteProgram as Favorite
from app.auth.accounts import AccountUser
from app.catalog.product_catalog import catalogue_snapshot, hydrate_programs, published_keys
from app.catalog.product_catalog_schemas import CatalogProgram, PublicProgramId
from app.core.schema_base import CamelModel

FAVORITE_LIMIT = 100


class FavoriteItem(CamelModel):
    program_id: str
    public_id: str
    created_at: datetime
    program: CatalogProgram | None


class FavoriteList(CamelModel):
    items: list[FavoriteItem]
    limit: int = FAVORITE_LIMIT


class FavoriteImportRequest(CamelModel):
    program_ids: list[PublicProgramId] = Field(min_length=1, max_length=FAVORITE_LIMIT)


class FavoriteImportItem(CamelModel):
    public_id: str
    status: Literal['added', 'already_saved', 'unavailable', 'limit_reached']


class FavoriteImportResult(CamelModel):
    items: list[FavoriteImportItem]
    limit: int = FAVORITE_LIMIT


def favorites_for(db: Session, owner: str):
    return db.scalars(select(Favorite).where(Favorite.user_id == owner)
                      .order_by(Favorite.created_at.desc(), Favorite.public_id)).all()


def install(app, database, clock):
    router = APIRouter(prefix='/api/v1/account/favorites', route_class=AuthRoute)

    def write_owner(db: Session, request: Request):
        now = clock()
        account_session, user = current_account(db, request, now)
        if read_csrf_context(db, request, now).session_id != account_session.id:
            raise csrf_invalid()
        owner = db.scalar(select(AccountUser.id).where(AccountUser.id == user.id).with_for_update())
        if owner is None:
            raise unauthenticated()
        # A concurrent revocation can finish while this request waits on the owner lock.
        current_account(db, request, clock())
        return owner

    @router.get('', response_model=FavoriteList)
    def list_favorites(request: Request, db: Session = Depends(database)):
        catalogue_snapshot(db)
        _, user = current_account(db, request, clock())
        rows = favorites_for(db, user.id)
        keys = published_keys(db, [row.public_id for row in rows])
        programs = {program.id: program for program in hydrate_programs(db, keys, {})}
        return FavoriteList(items=[
            FavoriteItem(program_id=row.program_id, public_id=row.public_id, created_at=utc(row.created_at),
                         program=programs.get(row.public_id))
            for row in rows
        ])

    @router.post('/import', response_model=FavoriteImportResult)
    def import_favorites(body: FavoriteImportRequest, request: Request, db: Session = Depends(database)):
        owner = write_owner(db, request)
        public_ids = list(dict.fromkeys(body.program_ids))
        by_id = {key.id: key.pid for key in published_keys(db, public_ids)}
        saved = {row.program_id for row in favorites_for(db, owner)}
        results = []
        for public_id in public_ids:
            program_id = by_id.get(public_id)
            if program_id is None:
                status = 'unavailable'
            elif program_id in saved:
                status = 'already_saved'
            elif len(saved) >= FAVORITE_LIMIT:
                status = 'limit_reached'
            else:
                status = 'added'
                saved.add(program_id)
                db.add(Favorite(user_id=owner, program_id=program_id, public_id=public_id))
            results.append(FavoriteImportItem(public_id=public_id, status=status))
        db.commit()
        return FavoriteImportResult(items=results)

    @router.put('/{program_id}', status_code=204, response_class=Response)
    def save_favorite(program_id: PublicProgramId, request: Request, db: Session = Depends(database)):
        owner = write_owner(db, request)
        keys = published_keys(db, [program_id])
        if not keys:
            raise AuthProblem(404, 'program_unavailable', 'Программа недоступна.')
        saved = {row.program_id for row in favorites_for(db, owner)}
        canonical_id = keys[0].pid
        if canonical_id not in saved:
            if len(saved) >= FAVORITE_LIMIT:
                raise AuthProblem(409, 'favorites_limit', 'В избранном уже 100 программ.')
            db.add(Favorite(user_id=owner, program_id=canonical_id, public_id=program_id))
        db.commit()
        return Response(status_code=204)

    @router.delete('/{program_id}', status_code=204, response_class=Response)
    def remove_favorite(program_id: PublicProgramId, request: Request, db: Session = Depends(database)):
        owner = write_owner(db, request)
        db.execute(delete(Favorite).where(Favorite.user_id == owner, Favorite.program_id == program_id))
        db.commit()
        return Response(status_code=204)

    @router.delete('', status_code=204, response_class=Response)
    def clear_favorites(request: Request, db: Session = Depends(database)):
        owner = write_owner(db, request)
        db.execute(delete(Favorite).where(Favorite.user_id == owner))
        db.commit()
        return Response(status_code=204)

    app.include_router(router)

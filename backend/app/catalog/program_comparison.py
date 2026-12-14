"""Bounded public reads of the existing verified catalogue."""
from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.product_catalog import catalogue_snapshot, hydrate_programs, published_keys
from app.catalog.program_catalog_models import ProgramCatalogRevision
from app.catalog.product_catalog_schemas import ExamRequirements, Provenance, PublicProgramId
from app.core.schema_base import CamelModel


class ComparisonProgram(CamelModel):
    id: str
    university_name: str
    title: str
    year: int
    code: str | None
    study_form: str | None
    funding: str | None
    seats: int | None
    region: str | None
    exam_requirements: ExamRequirements | None
    provenance: Provenance
    source_completeness: Literal['partial', 'complete']
    verification_status: Literal['verified']


class ProgramComparison(CamelModel):
    items: list[ComparisonProgram]


def snapshot_unavailable():
    return HTTPException(503, 'Сравнение временно недоступно. Повторите запрос.', headers={'Retry-After': '5'})


def install(app, database):
    @app.get('/api/v1/catalog/compare', response_model=ProgramComparison)
    def compare_programs(
        public_ids: Annotated[list[PublicProgramId], Query(alias='programId', min_length=2, max_length=4)],
        db: Session = Depends(database),
    ):
        if len(set(public_ids)) != len(public_ids):
            raise HTTPException(422, 'Выберите от двух до четырёх разных программ.')
        catalogue_snapshot(db)
        keys = published_keys(db, public_ids)
        if {key.id for key in keys} != set(public_ids):
            raise HTTPException(404, 'Одна или несколько программ недоступны.')
        revision = ProgramCatalogRevision
        revision_ids = {key.rid for key in keys}
        completeness = dict(db.execute(select(revision.id, revision.completeness).where(
            revision.id.in_(revision_ids), revision.verification_status == 'verified',
        )).all())
        if len(keys) != len(public_ids) or completeness.keys() != revision_ids:
            raise snapshot_unavailable()
        try:
            published = hydrate_programs(db, keys, {})
        except KeyError:
            raise snapshot_unavailable() from None
        programs = {
            program.id: ComparisonProgram(
                id=program.id, university_name=program.university_name, title=program.title, year=program.year,
                code=program.code, study_form=program.study_form, funding=program.funding, seats=program.seats,
                region=program.region if program.region and program.region != 'Регион не указан' else None,
                exam_requirements=program.exam_requirements, provenance=program.provenance,
                source_completeness=completeness[key.rid], verification_status='verified',
            )
            for key, program in zip(keys, published, strict=True)
        }
        return ProgramComparison(items=[programs[public_id] for public_id in public_ids])

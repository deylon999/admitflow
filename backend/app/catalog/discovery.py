"""SQL filtering and stable relevance over the catalogue's verified identity keys."""
from dataclasses import dataclass, field

from sqlalchemy import and_, case, exists, false, func, literal, null, or_, select, true

from app.admissions import Campaign
from .discovery_types import DiscoveryPage, DiscoveryQuery, DiscoveryRank, universities_by_region
from .exam_matching import STATUS_ORDER
from .product_catalog import hydrate_programs, program_index
from .program_catalog_models import ProgramCatalogFact as Fact, ProgramCatalogGroupFact as GroupFact, ProgramCatalogRevision as Revision

STATUSES = {value: key for key, value in STATUS_ORDER.items()}


@dataclass(frozen=True)
class DiscoveryContext:
    scores: dict[str, int] = field(default_factory=dict)
    target_year: int | None = None
    region: str = ''
    study_form: str | None = None
    funding: str | None = None


def sql_any(expressions):
    return or_(false(), *expressions)


def sql_all(expressions):
    return and_(true(), *expressions)


def eligibility(requirements, scores):
    """Compile the reviewed alternatives with the same three states as exam matching."""
    if not requirements or not requirements.tests or not scores:
        return literal(STATUS_ORDER['unknown'])
    tests = [*requirements.tests, *(requirements.additional_tests or ())]
    passed, failed = [], []
    for test in tests:
        comparable = [literal(scores[option.subject]) >= option.min_score for option in test.options
                      if option.min_score is not None and option.subject in scores]
        passed.append(sql_any(comparable))
        failed.append(sql_all(~value for value in comparable) if comparable and len(comparable) == len(test.options)
                      else false())
    return case(
        (sql_any(failed), STATUS_ORDER['ineligible']),
        (sql_all(passed) if requirements.additional_tests is not None else false(), STATUS_ORDER['eligible']),
        else_=STATUS_ORDER['unknown'],
    )


def requirement_quality(requirements):
    if not requirements or not requirements.tests:
        return 0
    return 2 if requirements.additional_tests is not None and all(
        option.min_score is not None for test in (*requirements.tests, *requirements.additional_tests)
        for option in test.options
    ) else 1


def reviewed_subjects(program):
    rules = program.exam_requirements
    return {option.subject for test in (*rules.tests, *(rules.additional_tests or ())) for option in test.options} if rules else set()


def group_fact(predicate):
    return exists(select(1).where(
        GroupFact.revision_id == Fact.revision_id, GroupFact.program_id == Fact.program_id, predicate,
    ))


def discovery_statements(index, archive, query: DiscoveryQuery, context: DiscoveryContext):
    """Build bounded SQL page, exact count and campaign facet statements."""
    cohort = select(index)
    if query.university_id:
        cohort = cohort.where(index.c.university_id == query.university_id)
    cohort = cohort.cte('discovery_cohort')

    def archive_value(values, default=None):
        return case(values, value=cohort.c.id, else_=default) if values else literal(default)

    def column(attribute, published):
        return func.coalesce(published, archive_value({p.id: getattr(p, attribute) for p in archive.values()}))

    form = column('study_form', Fact.study_form)
    code = column('code', Fact.code)
    level = column('level', Campaign.level)
    funding = column('funding', Fact.funding)
    category = column('category', Fact.category)
    seats = column('seats', Fact.seats)
    form_scope = form == query.study_form if query.study_form else true()
    group_form = GroupFact.facts['study_form'].as_string()
    group_scope = group_form == query.study_form if query.study_form else true()
    budget_total = Fact.admission_totals['budget_total'].as_integer()
    scoped_budget_total = case((form_scope, budget_total))
    direct_budget = and_(form_scope, funding == 'budget', seats.is_not(None))
    budget_group = GroupFact.facts['funding'].as_string() == 'budget'
    budget = case((scoped_budget_total > 0, true()), (scoped_budget_total == 0, false()),
                  (direct_budget, seats > 0),
                  (group_fact(and_(group_scope, budget_group, GroupFact.facts['seats'].as_integer() > 0)), true()),
                  else_=null())
    group_funding = GroupFact.facts['funding'].as_string()

    def funding_match(preference):
        if preference == 'target':
            direct = or_(category == 'target-quota', Fact.admission_totals['target_quota'].as_integer() > 0)
            group = GroupFact.facts['category'].as_string() == 'target-quota'
        elif preference == 'budget':
            direct = or_(funding == 'budget', budget_total > 0)
            group = budget_group
        else:
            direct = or_(funding.in_(('paid', 'contract')), Fact.admission_totals['paid_total'].as_integer() > 0)
            group = group_funding.in_(('paid', 'contract'))
        return or_(and_(form_scope, direct), group_fact(and_(group_scope, group)))

    def form_match(preference):
        return or_(form == preference, and_(form.is_(None), group_fact(group_form == preference)))

    regions = universities_by_region()
    terms = query.q.casefold().split()
    text_query = ' '.join(terms)
    text_rank = case((or_(cohort.c.sort_text == text_query, code == text_query), 0),
                     (cohort.c.sort_text.startswith(text_query, autoescape=True), 1),
                     (cohort.c.sort_text.contains(text_query, autoescape=True), 2), else_=3) if terms else null()
    status = archive_value({
        p.id: eligibility(p.exam_requirements, context.scores)
        for p in archive.values() if context.target_year is None or p.year == context.target_year
    }, STATUS_ORDER['unknown'])
    quality = archive_value({p.id: requirement_quality(p.exam_requirements) for p in archive.values()}, 0)
    population = select(
        cohort.c.id, cohort.c.pid, cohort.c.rid, cohort.c.sort_text,
        status.label('status'),
        (cohort.c.university_id.in_(regions.get(context.region, ())) if context.region else false()).label('region_match'),
        func.coalesce(form_match(context.study_form), false()).label('form_match') if context.study_form else false().label('form_match'),
        func.coalesce(funding_match(context.funding), false()).label('funding_match') if context.funding else false().label('funding_match'),
        budget.label('budget'), quality.label('quality'), text_rank.label('text_rank'),
        Revision.completeness.label('completeness'),
    ).select_from(cohort).outerjoin(Fact, and_(Fact.revision_id == cohort.c.rid, Fact.program_id == cohort.c.pid))
    population = population.outerjoin(Campaign, Campaign.id == Fact.campaign_id).outerjoin(Revision, Revision.id == cohort.c.rid)
    filters = [cohort.c.search_text.contains(token, autoescape=True) for token in terms]
    subjects = {*query.subjects, *([query.subject] if query.subject else [])}
    if subjects:
        filters.append(cohort.c.id.in_([p.id for p in archive.values() if subjects <= reviewed_subjects(p)]))
    for value, condition in (
        (query.year, cohort.c.year == query.year),
        (query.region, cohort.c.university_id.in_(regions.get(query.region, ()))),
        (query.study_form, form_match(query.study_form)),
        (query.level, level == query.level),
        (query.source_kind, cohort.c.rid.is_(None) if query.source_kind == 'archive' else cohort.c.rid.is_not(None)),
        (query.exclude_ineligible, status != STATUS_ORDER['ineligible']),
    ):
        if value:
            filters.append(condition)
    if query.funding:
        filters.append(funding_match(query.funding))
    if query.has_budget_seats is not None:
        filters.append(budget.is_(query.has_budget_seats))
    if query.min_budget_seats is not None:
        filters.append(func.coalesce(scoped_budget_total, case((direct_budget, seats))) >= query.min_budget_seats)
    matches = population.where(*filters).subquery()
    c = matches.c
    order = (c.sort_text, c.id)
    if query.sort == 'name-desc':
        order = (c.sort_text.desc(), c.id.desc())
    elif query.sort == 'relevance':
        order = (c.status, c.region_match.desc(), c.form_match.desc(), c.funding_match.desc(),
                 c.budget.is_(True).desc(), c.quality.desc(), c.text_rank, *order)
    return (select(matches).order_by(*order).offset(query.offset).limit(query.limit),
            select(func.count()).select_from(matches), select(cohort.c.year).distinct().order_by(cohort.c.year.desc()))


def discovery_page(db, query: DiscoveryQuery, context: DiscoveryContext | None = None):
    index, archive = program_index(db)
    if context is None:
        context = DiscoveryContext(region=query.region, study_form=query.study_form, funding=query.funding)
    page, count, years = discovery_statements(index, archive, query, context)
    total = db.scalar(count)
    keys = db.execute(page).all() if query.offset < total else []
    return DiscoveryPage(
        items=hydrate_programs(db, keys, archive), total=total,
        next_offset=query.offset + query.limit if query.offset + query.limit < total else None,
        years=list(db.scalars(years)), regions=sorted(universities_by_region()),
        subjects=sorted(set().union(*(reviewed_subjects(p) for p in archive.values()))),
        ranking=[DiscoveryRank(
            id=row.id, status=STATUSES[row.status], matched_region=row.region_match,
            matched_study_form=row.form_match, matched_funding=row.funding_match,
            has_budget_seats=row.budget, requirements=('missing', 'partial', 'complete')[row.quality],
            text_match=('exact', 'prefix', 'title', 'other')[row.text_rank] if row.text_rank is not None else None,
            source_completeness=row.completeness,
        ) for row in keys],
    )

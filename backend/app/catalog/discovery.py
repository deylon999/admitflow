"""SQL filtering and stable relevance over the catalogue's verified identity keys."""
from dataclasses import dataclass, field

from sqlalchemy import and_, case, distinct, exists, false, func, literal, null, or_, select, true

from app.admissions import Campaign
from .discovery_group_rules import SUBJECT_BITS, group_eligible_status, reviewed_rules
from .discovery_types import DiscoveryPage, DiscoveryQuery, DiscoveryRank, GroupRequirementSource, SubjectFacet, universities_by_region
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


def group_matches(funding, category, preference):
    if preference == 'target':
        return category == 'target-quota'
    if preference == 'budget':
        return funding == 'budget'
    return funding.in_(('paid', 'contract'))


def discovery_population(index, archive, query, context):
    cohort = select(index)
    if query.university_id:
        cohort = cohort.where(index.c.university_id == query.university_id)
    cohort = cohort.cte('discovery_cohort')

    def archive_value(attribute):
        values = {p.id: getattr(p, attribute) for p in archive.values()}
        return case(values, value=cohort.c.id) if values else null()

    form = func.coalesce(Fact.study_form, archive_value('study_form'))
    code = func.coalesce(Fact.code, archive_value('code'))
    level = func.coalesce(Campaign.level, archive_value('level'))
    funding = func.coalesce(Fact.funding, archive_value('funding'))
    category = func.coalesce(Fact.category, archive_value('category'))
    seats = func.coalesce(Fact.seats, archive_value('seats'))
    form_scope = form == query.study_form if query.study_form else true()

    group = GroupFact.facts
    group_form = group['study_form'].as_string()
    group_funding = group['funding'].as_string()
    group_category = group['category'].as_string()
    group_seats = group['seats'].as_integer()
    group_scope = group_form == query.study_form if query.study_form else true()
    group_link = and_(GroupFact.revision_id == Fact.revision_id, GroupFact.program_id == Fact.program_id)

    def has_group(predicate):
        return exists(select(1).where(group_link, predicate).correlate(Fact))

    def admission_total(key):
        return Fact.admission_totals[key].as_integer()

    plan = case((form_scope, admission_total('budget_total')))
    direct = case((and_(form_scope, funding == 'budget'), seats))
    # A single group's value is a proven lower bound, even when quotas overlap.
    # A zero in a group alone does not establish a zero for the whole programme.
    group_budget = select(
        GroupFact.revision_id, GroupFact.program_id, func.max(group_seats).label('minimum_seats'),
    ).where(group_scope, group_funding == 'budget', group_seats > 0
    ).group_by(GroupFact.revision_id, GroupFact.program_id).subquery()
    group_minimum = group_budget.c.minimum_seats
    budget_seats = func.coalesce(plan, direct)
    budget_bound = func.coalesce(budget_seats, group_minimum)
    budget_basis = case((plan.is_not(None), 'plan'), (direct.is_not(None), 'direct'),
                        (group_minimum.is_not(None), 'group-minimum'))

    def funding_filter(preference):
        fact_match = group_matches(funding, category, preference)
        total_key = {'target': 'target_quota', 'budget': 'budget_total'}.get(preference, 'paid_total')
        return or_(and_(form_scope, or_(fact_match, admission_total(total_key) > 0)),
                   has_group(and_(group_scope, group_matches(group_funding, group_category, preference))))

    terms = query.q.casefold().split()
    text_query = ' '.join(terms)
    text_rank = case((or_(cohort.c.sort_text == text_query, code == text_query), 0),
                     (cohort.c.sort_text.startswith(text_query, autoescape=True), 1),
                     (cohort.c.sort_text.contains(text_query, autoescape=True), 2), else_=3) if terms else null()
    regions = universities_by_region()
    filters = [cohort.c.search_text.contains(token, autoescape=True) for token in terms]
    if query.year:
        filters.append(cohort.c.year == query.year)
    if query.region:
        filters.append(cohort.c.university_id.in_(regions[query.region]))
    if query.study_form:
        filters.append(or_(form_scope, and_(form.is_(None), has_group(group_scope))))
    if query.level:
        filters.append(level == query.level)
    if query.source_kind:
        filters.append(cohort.c.rid.is_(None) if query.source_kind == 'archive' else cohort.c.rid.is_not(None))
    if query.funding:
        filters.append(funding_filter(query.funding))
    if query.has_budget_seats is not None:
        filters.append((budget_bound > 0).is_(query.has_budget_seats))
    if query.min_budget_seats is not None:
        filters.append(budget_bound >= query.min_budget_seats)

    population = select(
        cohort.c.id, cohort.c.pid, cohort.c.rid, cohort.c.sort_text, cohort.c.university_id, cohort.c.year,
        code.label('code'), level.label('level'), form.label('form'), funding.label('funding'),
        category.label('category'), archive_value('title').label('archive_title'),
        (cohort.c.university_id.in_(regions.get(context.region, ())) if context.region else false()).label('region_match'),
        budget_seats.label('budget_seats'), budget_bound.label('budget_bound'), budget_basis.label('budget_basis'),
        text_rank.label('text_rank'), Revision.completeness.label('completeness'),
    ).select_from(cohort).outerjoin(Fact, and_(Fact.revision_id == cohort.c.rid, Fact.program_id == cohort.c.pid))
    population = population.outerjoin(group_budget, and_(
        group_budget.c.revision_id == cohort.c.rid, group_budget.c.program_id == cohort.c.pid,
    ))
    return population.outerjoin(Campaign, Campaign.id == Fact.campaign_id).outerjoin(
        Revision, Revision.id == cohort.c.rid,
    ).where(*filters).cte('discovery_population'), cohort


def discovery_candidates(population, query, context, subject_mask):
    p = population.c
    facts = GroupFact.facts
    group_form = facts['study_form'].as_string()
    group_funding = facts['funding'].as_string()
    group_category = facts['category'].as_string()
    group_seats = facts['seats'].as_integer()
    group_link = and_(GroupFact.revision_id == p.rid, GroupFact.program_id == p.pid)
    if query.study_form:
        group_link = and_(group_link, group_form == query.study_form)
    if query.funding:
        group_link = and_(group_link, group_matches(group_funding, group_category, query.funding))
    group_id = case((p.rid.is_(None), p.id), else_=GroupFact.group_id)
    title = case((p.rid.is_(None), p.archive_title), else_=facts['title'].as_string())
    study_form = case((p.rid.is_(None), p.form), else_=group_form)
    funding = case((GroupFact.group_id.is_(None), p.funding), else_=group_funding)
    category = case((GroupFact.group_id.is_(None), p.category), else_=group_category)
    rules = reviewed_rules()
    value = rules.c.value
    proof_scope = and_(
        rules.c.key == group_id, value['year'].as_integer() == p.year, value['level'].as_string() == p.level,
        value['code'].as_string() == p.code, value['form'].as_string() == study_form,
        value['university'].as_string() == p.university_id,
    )
    mask = func.coalesce(value['mask'].as_integer(), 0)
    incomplete = func.coalesce(value['incomplete'].as_boolean(), true())
    bucket = case((mask.op('&')(subject_mask) == subject_mask, 0), (incomplete, 1), else_=2)
    status = group_eligible_status(rules, p.year, context.scores, context.target_year)
    return select(
        population, group_id.label('group_id'), title.label('group_title'), mask.label('subjects_mask'),
        bucket.label('bucket'), status.label('group_status'),
        func.coalesce(study_form == context.study_form, false()).label('form_match') if context.study_form else false().label('form_match'),
        func.coalesce(group_matches(funding, category, context.funding), false()).label('funding_match')
        if context.funding else false().label('funding_match'),
        func.coalesce(and_(group_funding == 'budget', group_seats > 0), false()).label('group_budget'),
        func.coalesce(value['quality'].as_integer(), 0).label('quality'),
        value['url'].as_string().label('rules_url'), value['sha'].as_string().label('rules_sha'),
        value['checked'].as_string().label('rules_checked'),
    ).select_from(population.outerjoin(GroupFact, group_link).outerjoin(rules, proof_scope)).cte('discovery_groups')


def discovery_statements(index, archive, query: DiscoveryQuery, context: DiscoveryContext):
    """Build bounded SQL pages, an exact hidden count, and self-excluding subject facets."""
    subjects = {*query.subjects, *([query.subject] if query.subject else [])}
    subject_mask = sum(SUBJECT_BITS[subject] for subject in subjects)
    population, cohort = discovery_population(index, archive, query, context)
    candidates = discovery_candidates(population, query, context, subject_mask)
    g = candidates.c
    status = case((g.bucket == 1, STATUS_ORDER['unknown']), else_=g.group_status)
    position = func.row_number().over(partition_by=g.id, order_by=(
        status, g.bucket, g.form_match.desc(), g.funding_match.desc(),
        g.group_budget.desc(), g.quality.desc(), g.group_id,
    ))
    numbered = select(candidates, status.label('status'), position.label('group_position')
                      ).where(g.bucket <= int(query.include_unverified)).subquery()
    best = select(numbered).where(numbered.c.group_position == 1)
    if query.exclude_ineligible:
        best = best.where(numbered.c.status != STATUS_ORDER['ineligible'])
    best = best.subquery()
    c = best.c
    order = (c.sort_text, c.id)
    if query.sort == 'name-desc':
        order = (c.sort_text.desc(), c.id.desc())
    elif query.sort == 'relevance':
        order = (c.status, c.region_match.desc(), c.form_match.desc(), c.funding_match.desc(),
                 (c.budget_bound > 0).is_(True).desc(), c.quality.desc(), c.text_rank, *order)
    page = select(best).order_by(*order).offset(query.offset).limit(query.limit)
    eligible_facet = g.group_status != STATUS_ORDER['ineligible'] if query.exclude_ineligible else true()
    counted_bucket = case((eligible_facet, g.bucket), (g.bucket == 1, 1), else_=2)
    classifications = select(func.min(counted_bucket).label('bucket')).group_by(g.id).subquery()
    bucket = classifications.c.bucket
    totals = select(
        func.count(case((bucket <= int(query.include_unverified), 1))).label('total'),
        func.count(case((and_(bucket == 1, not query.include_unverified), 1))).label('hidden'),
    ).select_from(classifications)
    facets = select(*(func.count(distinct(case((and_(eligible_facet, g.subjects_mask.op('&')(bit) > 0), g.id)))).label(subject)
                      for subject, bit in SUBJECT_BITS.items())).select_from(candidates)
    years = select(cohort.c.year).distinct().order_by(cohort.c.year.desc())
    return page, totals, years, facets


def discovery_rank(row):
    confirmed = row.quality > 0 and row.bucket == 0
    source = GroupRequirementSource(url=row.rules_url, sha256=row.rules_sha, checked_at=row.rules_checked) if confirmed else None
    reason = (
        'below-minimum' if row.status == STATUS_ORDER['ineligible'] else
        'meets-minimums' if row.status == STATUS_ORDER['eligible'] else
        'insufficient-data' if confirmed else 'unverified-requirements'
    )
    return DiscoveryRank(
        id=row.id, status=STATUSES[row.status], matched_region=row.region_match,
        matched_study_form=row.form_match, matched_funding=row.funding_match,
        has_budget_seats=row.budget_bound > 0 if row.budget_bound is not None else None,
        budget_seats=row.budget_seats, budget_seats_minimum=row.budget_bound if row.budget_seats is None else None,
        budget_seats_basis=row.budget_basis,
        requirements=('missing', 'partial', 'complete')[row.quality] if confirmed else 'missing',
        requirements_known=confirmed, requirements_source=source,
        matched_group_id=row.group_id, matched_group_title=row.group_title, matched_group_reason=reason,
        text_match=('exact', 'prefix', 'title', 'other')[row.text_rank] if row.text_rank is not None else None,
        source_completeness=row.completeness,
    )


def discovery_page(db, query: DiscoveryQuery, context: DiscoveryContext | None = None):
    index, archive = program_index(db)
    if context is None:
        context = DiscoveryContext(region=query.region, study_form=query.study_form, funding=query.funding)
    page, totals, years, facets = discovery_statements(index, archive, query, context)
    total, hidden = db.execute(totals).one()
    keys = db.execute(page).all() if query.offset < total else []
    counts = db.execute(facets).one()._mapping
    return DiscoveryPage(
        items=hydrate_programs(db, keys, archive), total=total,
        next_offset=query.offset + query.limit if query.offset + query.limit < total else None,
        years=list(db.scalars(years)), regions=sorted(universities_by_region()),
        subjects=sorted(subject for subject, count in counts.items() if count),
        subject_facets=[SubjectFacet(subject=subject, count=count) for subject, count in counts.items()],
        hidden_without_requirements=hidden, ranking=[discovery_rank(row) for row in keys],
    )

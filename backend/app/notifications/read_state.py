"""Read receipts are independent from the shared event journal."""
from sqlalchemy import and_, exists, literal, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .delivery_models import NotificationReadState as Read
from .models import NotificationEvent as Event


def read_join(user_id):
    return and_(Read.event_id == Event.id, Read.user_id == user_id)


def unread_for(user_id):
    return ~exists(select(1).where(read_join(user_id)).correlate(Event))


def mark_read(db, user_id, visibility, now):
    insert = sqlite_insert if db.get_bind().dialect.name == 'sqlite' else pg_insert
    rows = select(literal(user_id), Event.id, literal(now)).where(visibility, unread_for(user_id))
    db.execute(insert(Read).from_select(['user_id', 'event_id', 'read_at'], rows)
               .on_conflict_do_nothing(index_elements=['user_id', 'event_id']))

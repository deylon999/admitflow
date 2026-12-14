"""An email capability can only disable delivery for its own account."""
import base64
import binascii
import hashlib
import hmac
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from fastapi.responses import HTMLResponse
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.account_api import account_write_lock_timeout, AuthProblem, AuthRoute
from app.auth.accounts import AccountUser
from app.core.schema_base import CamelModel
from .delivery_models import NotificationMailBatch
from .preferences import revoke_email

TOKEN_TTL = timedelta(days=14)
CAPABILITY = b'admitflow/notification-unsubscribe/v1:'
SCRIPT = """
const fragment = new URLSearchParams(location.hash.slice(1));
const token = fragment.get('token') || '';
history.replaceState(null, '', location.pathname);
const button = document.querySelector('button');
const status = document.querySelector('[role=status]');
button.addEventListener('click', async () => {
    button.disabled = true;
    try {
        const response = await fetch('/api/v1/notification-unsubscribe', {
          method: 'POST', credentials: 'omit',
          headers: {'Content-Type': 'application/json', 'X-Requested-With': 'abiturient'},
          body: JSON.stringify({token}),
        });
        if (response.status === 204) status.textContent = 'Email-уведомления отключены.';
        else if (response.status === 503) {
            status.textContent = 'Повторите через секунду.';
            button.disabled = false;
        }
        else status.textContent = 'Ссылка недоступна или срок её действия истёк.';
    } catch {
        status.textContent = 'Не удалось отключить уведомления. Повторите попытку.';
        button.disabled = false;
    }
});
"""
CSP_HASH = base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()


class UnsubscribeRequest(CamelModel):
    token: str = Field(min_length=1, max_length=80)


def signature(body, key):
    return hmac.digest(key.encode(), CAPABILITY + body, 'sha256')


def unsubscribe_link(config, batch_id, now):
    expiry = int((now + TOKEN_TTL).timestamp())
    body = UUID(batch_id).bytes + expiry.to_bytes(8, 'big')
    token = base64.urlsafe_b64encode(body + signature(body, config.auth_rate_key)).decode().rstrip('=')
    return config.public_origin + '/api/notification-unsubscribe#token=' + token


def batch_from_token(token, key, now):
    if not key:
        return None
    try:
        raw = base64.b64decode(token + '=' * (-len(token) % 4), altchars=b'-_', validate=True)
    except (ValueError, binascii.Error):
        return None
    if len(raw) != 56 or not hmac.compare_digest(raw[24:], signature(raw[:24], key)):
        return None
    if int.from_bytes(raw[16:24], 'big') <= int(now.timestamp()):
        return None
    return str(UUID(bytes=raw[:16]))


def install(app, database, config, clock):
    router = APIRouter(route_class=AuthRoute)

    @router.get('/api/notification-unsubscribe', response_class=HTMLResponse, include_in_schema=False)
    def confirmation():
        return HTMLResponse(
            '<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            '<title>Уведомления AdmitFlow</title><h1>Отписка от писем AdmitFlow</h1>'
            '<p>Подтвердите отключение email-уведомлений о конкурсах.</p>'
            '<button type="button">Отключить email-уведомления</button><p role="status"></p>'
            f'<script>{SCRIPT}</script></html>',
            headers={'Content-Security-Policy': f"default-src 'none'; script-src 'sha256-{CSP_HASH}'; connect-src 'self'; frame-ancestors 'none'",
                     'Referrer-Policy': 'no-referrer'},
        )

    @router.post('/api/v1/notification-unsubscribe', status_code=204)
    def unsubscribe(body: UnsubscribeRequest, db: Session = Depends(database)):
        batch_id = batch_from_token(body.token, config.auth_rate_key, clock())
        batch = db.get(NotificationMailBatch, batch_id) if batch_id else None
        if not batch:
            raise AuthProblem(404, 'not_found', 'Ссылка недоступна.')
        with account_write_lock_timeout(db, config):
            user_id = db.scalar(select(AccountUser.id).where(AccountUser.id == batch.user_id).with_for_update())
        if not user_id:
            raise AuthProblem(404, 'not_found', 'Ссылка недоступна.')
        revoke_email(db, user_id)
        db.commit()
        return Response(status_code=204)

    app.include_router(router)

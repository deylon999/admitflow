"""Build notification mail from public fields and send through the account TLS transport."""
from collections import Counter
from email.message import EmailMessage
from email.utils import formatdate
from urllib.parse import quote

from app.auth.account_mail import deliver_smtp
from app.auth.account_security import normalize_email
from .unsubscribe import unsubscribe_link

LABELS = {'snapshot_added': 'Опубликованы конкурсные данные',
          'seats_changed': 'Изменилось подтверждённое количество мест',
          'source_error': 'Подтверждена ошибка источника'}


class NotificationMailer:
    def __init__(self, config):
        self.config = config
        self.available = bool(config.auth_enabled and config.smtp_host)

    def send(self, recipient, batch, events, now):
        message = EmailMessage()
        message['From'] = normalize_email(self.config.smtp_from)
        message['To'] = normalize_email(recipient)
        message['Subject'] = ('AdmitFlow · ежедневные изменения конкурсов' if batch.frequency == 'daily'
                              else 'AdmitFlow · изменение конкурса')
        message['Date'] = formatdate(localtime=False)
        message['Message-ID'] = f"<admitflow-notification-{batch.id}@{message['From'].split('@', 1)[1]}>"
        link = unsubscribe_link(self.config, batch.id, now)
        message['List-Unsubscribe'] = f'<{link}>'
        counts = Counter(event.event_type for event in events)
        lines = [f'{LABELS[kind]} · {count}' for kind, count in sorted(counts.items())]
        lines.append('')
        for event in events[:20]:
            section = 'competitions' if event.object_type == 'competition_group' else 'programs'
            prefix = '/app/' if section == 'competitions' else '/'
            object_link = self.config.public_origin + prefix + section + '/' + quote(event.object_id, safe='')
            lines.append(f'{LABELS[event.event_type]} · {object_link}')
        lines.extend(('', 'Отключить email-уведомления', link))
        message.set_content('\n'.join(lines), cte='quoted-printable')
        deliver_smtp(self.config, message, recipient)

import { useState, type FormEvent } from 'react';
import { useSubmission } from '../auth/useSubmission';
import { ApiError } from '../../shared/api';
import { useResource } from '../../shared/resource';
import { ResourceState } from '../../shared/ResourceState';
import { Surface } from '../../shared/UI';
import { useAccount } from '../../shared/useAccount';
import { eventLabels, frequencies, preferences, preferencesPath, publicTypes, resetPreferences, savePreferences,
    subscribe, subscriptions, subscriptionsPath, unsubscribe, type PreferenceForm, type Preferences } from './notificationApi';

const button = 'af-action af-action--outline';

function Editor({ current, reload, consent }: { current: Preferences; reload: () => void; consent: boolean }) {
    const [form, set] = useState<PreferenceForm>(current);
    const submission = useSubmission();
    const available = !!consent && current.smtpConfigured;
    function save(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        void submission.run(async signal => {
            try {
                const saved = await savePreferences({ inApp: form.inApp, eventTypes: form.eventTypes,
                    emailEnabled: form.emailEnabled, frequency: form.frequency }, signal);
                set(saved);
                reload();
            } catch (error) {
                if (error instanceof ApiError && error.code === 'smtp_unavailable') reload();
                throw error;
            }
        }, 'Параметры уведомлений сохранены.');
    }
    function reset() {
        void submission.run(async signal => {
            const saved = await resetPreferences(signal);
            set(saved);
            reload();
        }, 'Параметры уведомлений сброшены.');
    }
    return <form onSubmit={save} aria-busy={submission.busy} className="af-notice-settings">
        <fieldset disabled={submission.busy}>
            <legend>В приложении</legend>
            <label className="af-check"><input type="checkbox" checked={form.inApp} onChange={event => set({ ...form, inApp: event.target.checked })} />
                Показывать уведомления в приложении</label>
            {form.eventTypes.length === 0 && <p>Типы не выбраны. Уведомления для этого аккаунта будут скрыты.</p>}
            {publicTypes.map(type => <label className="af-check" key={type}>
                <input type="checkbox" checked={form.eventTypes.includes(type)} onChange={event =>
                    set({ ...form, eventTypes: event.target.checked ? [...form.eventTypes, type] : form.eventTypes.filter(value => value !== type) })} />
                {eventLabels[type]}</label>)}
        </fieldset>
        <fieldset disabled={submission.busy}>
            <legend>По email</legend>
            <p>Почта подтверждена. Согласие на рассылку {consent ? 'выдано' : 'не выдано'}.</p>
            {!consent && <p>Дайте согласие в настройках приватности ниже и сохраните его, чтобы включить email.</p>}
            {!current.smtpConfigured && <p>Почтовый сервис сейчас недоступен. Включить доставку можно после настройки сервиса.</p>}
            <label className="af-field"><span>Частота email</span>
                <select value={form.frequency} onChange={event => {
                    const value = frequencies.find(value => value === event.target.value);
                    if (value) set({ ...form, frequency: value, emailEnabled: value !== 'off' });
                }}>
                    <option value="off">Выключено</option>
                    <option value="instant" disabled={!available}>Сразу</option>
                    <option value="daily" disabled={!available}>Раз в день</option>
                    <option value="weekly" disabled>Раз в неделю — недоступно</option>
                </select>
            </label>
            <p className="af-caption">Еженедельная отправка пока не поддерживается.</p>
        </fieldset>
        <div className="af-notice-actions"><button type="submit" className="af-action af-action--primary"
            disabled={submission.busy || (form.emailEnabled && !available)}>Сохранить параметры уведомлений</button>
            <button type="button" className={button} disabled={submission.busy} onClick={reset}>Сбросить параметры уведомлений</button></div>
        {submission.notices}
    </form>;
}

export function NotificationSettings({ accountId, consent }: { accountId: string; consent: boolean }) {
    const resource = useResource(preferencesPath, preferences, accountId + (consent ? ":consent" : ":no-consent"));
    return <Surface title="Уведомления">
        <ResourceState {...resource} hasData={!!resource.data && !resource.error}>
            {resource.data && <Editor current={resource.data} reload={resource.retry} consent={consent} />}
        </ResourceState>
    </Surface>;
}

export function SubscriptionAction({ objectType, objectId }: { objectType: 'program' | 'competition_group'; objectId: string }) {
    const account = useAccount();
    if (account.status !== 'authenticated') return null;
    return <SubscriptionEditor key={account.session.account.id} scope={account.session.account.id} objectType={objectType} objectId={objectId} />;
}
function SubscriptionEditor({ scope, objectType, objectId }: { scope: string; objectType: 'program' | 'competition_group'; objectId: string }) {
    const resource = useResource(subscriptionsPath, subscriptions, scope);
    const submission = useSubmission();
    const existing = resource.data?.find(row => row.objectType === objectType && row.objectId === objectId);
    return <div className="af-notice-actions">
        <ResourceState {...resource} hasData={!!resource.data && !resource.error}>
            <button type="button" className={button} disabled={resource.loading || submission.busy}
                onClick={() => void submission.run(async signal => {
                    if (existing) await unsubscribe(existing.id, signal);
                    else await subscribe({ objectId, objectType, eventTypes: [...publicTypes] }, signal);
                    resource.retry();
                }, existing ? 'Подписка отключена.' : 'Подписка включена.')}>
                {existing ? 'Отключить уведомления' : 'Подписаться на уведомления'}
            </button>
        </ResourceState>{submission.notices}
    </div>;
}

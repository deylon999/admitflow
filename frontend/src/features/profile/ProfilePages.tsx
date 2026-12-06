import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { Action, EmptyMessage, PageTitle, Surface } from '../../shared/UI';
import { logout, retryAccount } from '../../shared/account';
import { EXAM_SUBJECTS, subjectTitle, type ExamSubject } from '../../shared/examSubjects';
import { deleteAccountProfile, saveAccountProfile } from '../../shared/profile';
import { accountProfile, type AccountProfile, type AccountProfileWrite, type NotificationRefresh, type ProfileTheme } from '../../shared/profileDto';
import { useResource } from '../../shared/resource';
import { useAccount } from '../../shared/useAccount';
import { useSubmission } from '../auth/useSubmission';

type ExamRow = { key: number; subject: ExamSubject; score: string };
type ProfileForm = { displayName: string; city: string; targetYear: string; personalData: boolean; exams: ExamRow[] };
type SettingsForm = { theme: ProfileTheme; notifications: boolean; notificationRefresh: NotificationRefresh; notificationsConsent: boolean };

const THEMES: { value: ProfileTheme; title: string }[] = [
    { value: 'system', title: 'Системная' },
    { value: 'light', title: 'Светлая' },
    { value: 'dark', title: 'Тёмная' },
];

function emptyProfileForm(): ProfileForm {
    return { displayName: '', city: '', targetYear: '', personalData: false, exams: [] };
}

function profileForm(profile: AccountProfile, nextKey: { current: number }): ProfileForm {
    const order = new Map(EXAM_SUBJECTS.map(([subject], index) => [subject, index]));
    return {
        displayName: profile.displayName ?? '',
        city: profile.city ?? '',
        targetYear: profile.targetYear === null ? '' : String(profile.targetYear),
        personalData: profile.consents.personalData,
        exams: [...profile.exams].sort((left, right) => (order.get(left.subject) ?? 0) - (order.get(right.subject) ?? 0))
            .map(exam => ({ key: nextKey.current++, subject: exam.subject, score: String(exam.score) })),
    };
}

function settingsForm(profile: AccountProfile): SettingsForm {
    return {
        theme: profile.preferences.theme,
        notifications: profile.preferences.notifications,
        notificationRefresh: profile.preferences.notificationRefresh ?? 'manual',
        notificationsConsent: profile.consents.notifications,
    };
}

function when(value: string) {
    return new Intl.DateTimeFormat('ru-RU', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value));
}

function AccountGate({ children }: { children: (email: string) => ReactNode }) {
    const account = useAccount();
    if (account.status === 'idle' || account.status === 'checking')
        return <div role="status"><EmptyMessage title="Проверяем аккаунт" description="Подтверждаем доступ на сервере." /></div>;
    if (account.status === 'error')
        return <div role="alert"><EmptyMessage title="Не удалось проверить аккаунт" description={account.error.message} action={<><button type="button" className="af-action af-action--primary" onClick={retryAccount}>Повторить</button><Action to="/auth/login" variant="outline">Войти</Action></>} /></div>;
    if (account.status !== 'authenticated')
        return <EmptyMessage title="Войдите в аккаунт" description="Профиль и баллы ЕГЭ доступны только владельцу аккаунта." action={<Action to="/auth/login">Войти ↗</Action>} />;
    return <>{children(account.session.account.email)}</>;
}

function AccountCard({ email }: { email: string }) {
    const submission = useSubmission();
    return <Surface title="Аккаунт" description="Email подтверждён сервером. Профиль доступен только этому аккаунту.">
        <p style={{ overflowWrap: 'anywhere' }}>{email}</p>
        <button type="button" className="af-action af-action--outline" disabled={submission.busy}
            onClick={() => void submission.run(() => logout(), '')}>{submission.busy ? 'Выходим…' : 'Выйти из аккаунта'}</button>
        {submission.notices}
    </Surface>;
}

function ProfileEditor({ email }: { email: string }) {
    const resource = useResource('account/profile', accountProfile);
    const submission = useSubmission();
    const [form, setForm] = useState<ProfileForm>(emptyProfileForm);
    const [loaded, setLoaded] = useState(false);
    const nextKey = useRef(1);
    const used = new Set(form.exams.map(exam => exam.subject));

    useEffect(() => {
        if (!resource.data || loaded) return;
        setForm(profileForm(resource.data, nextKey));
        setLoaded(true);
    }, [resource.data, loaded]);

    function addExam() {
        const unused = EXAM_SUBJECTS.find(([subject]) => !used.has(subject));
        if (!unused) return;
        setForm(current => ({ ...current, exams: [...current.exams, { key: nextKey.current++, subject: unused[0], score: '' }] }));
    }

    function changeExam(key: number, patch: Partial<ExamRow>) {
        setForm(current => ({ ...current, exams: current.exams.map(exam => exam.key === key ? { ...exam, ...patch } : exam) }));
    }

    function removeExam(key: number) {
        setForm(current => ({ ...current, exams: current.exams.filter(exam => exam.key !== key) }));
    }

    function submittedExams(rows: ExamRow[]) {
        const values = rows.filter(row => row.score.trim() !== '');
        const exams = values.map(row => {
            const value = row.score.trim();
            if (!/^\d{1,3}$/.test(value) || Number(value) > 100)
                throw new Error('Баллы должны быть целыми числами от 0 до 100.');
            return { subject: row.subject, score: Number(value) };
        });
        if (new Set(exams.map(exam => exam.subject)).size !== exams.length)
            throw new Error('Предметы не должны повторяться.');
        return exams;
    }

    function submit(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        let exams: AccountProfileWrite['exams'];
        try {
            exams = submittedExams(form.exams);
            if (form.targetYear.trim() && !/^\d{4}$/.test(form.targetYear.trim()))
                throw new Error('Укажите год поступления четырьмя цифрами.');
        } catch (error) {
            submission.fail(error instanceof Error ? error.message : 'Проверьте профиль.');
            return;
        }
        const hasPersonalData = form.displayName.trim() !== '' || form.city.trim() !== ''
            || form.targetYear.trim() !== '' || exams.length > 0;
        if (hasPersonalData && !form.personalData) {
            submission.fail('Для хранения профиля и баллов нужно согласие на обработку персональных данных.');
            return;
        }
        const payload: AccountProfileWrite = {
            displayName: form.personalData ? form.displayName.trim() || null : null,
            city: form.personalData ? form.city.trim() || null : null,
            targetYear: form.personalData && form.targetYear.trim() ? Number(form.targetYear.trim()) : null,
            exams: form.personalData ? exams : [],
            preferences: resource.data?.preferences ?? { theme: 'system', notifications: false },
            consents: {
                personalData: form.personalData,
                notifications: resource.data?.consents.notifications ?? false,
            },
        };
        void submission.run(async signal => {
            const saved = await saveAccountProfile(payload, signal);
            signal.throwIfAborted();
            setForm(profileForm(saved, nextKey));
            resource.retry();
        }, 'Профиль сохранён на сервере.');
    }

    return <>
        <PageTitle kicker="ПРОФИЛЬ" title="Мой аккаунт" description="Личные данные, баллы ЕГЭ и согласия хранятся только для вашего аккаунта."
            action={<Action to="/app/settings" variant="outline">Настройки ↗</Action>} />
        <AccountCard email={email} />
        {resource.loading && !resource.data && <div role="status"><EmptyMessage title="Загружаем профиль" description="Получаем сохранённые данные с сервера." /></div>}
        {resource.error && !resource.data && <div role="alert"><EmptyMessage title="Не удалось загрузить профиль" description={resource.error.message} action={<button type="button" className="af-action af-action--primary" onClick={resource.retry}>Повторить</button>} /></div>}
        {resource.data && <form onSubmit={submit} aria-busy={submission.busy}>
            <div className="af-split-grid af-split-grid--form">
                <Surface title="Основная информация" description="Необязательные поля. Пустой профиль остаётся пустым — сервер не подставляет демонстрационные значения.">
                    <div className="af-form-grid">
                        <label className="af-field"><span>ИМЯ</span><input value={form.displayName} maxLength={80} autoComplete="name"
                            onChange={event => setForm(current => ({ ...current, displayName: event.target.value }))} /></label>
                        <label className="af-field"><span>ГОРОД</span><input value={form.city} maxLength={120} autoComplete="address-level2"
                            onChange={event => setForm(current => ({ ...current, city: event.target.value }))} /></label>
                        <label className="af-field"><span>ГОД ПОСТУПЛЕНИЯ</span><input value={form.targetYear} inputMode="numeric" maxLength={4}
                            placeholder="2027" onChange={event => setForm(current => ({ ...current, targetYear: event.target.value }))} /></label>
                    </div>
                    <label className="af-check"><input type="checkbox" checked={form.personalData}
                        onChange={event => setForm(current => ({ ...current, personalData: event.target.checked }))} />
                        <span>Согласен на обработку персональных данных</span></label>
                    <p className="af-caption">Без согласия профиль и баллы не сохраняются. Отозвать согласие и удалить данные можно в настройках.</p>
                    <div className="af-form-footer">
                        <span>{resource.data.updatedAt ? <>Сохранено: <b>{when(resource.data.updatedAt)}</b></> : 'Профиль ещё не сохранён'}</span>
                        <button className="af-action af-action--primary" type="submit" disabled={submission.busy}>{submission.busy ? 'Сохраняем…' : 'Сохранить профиль'}</button>
                    </div>
                    {submission.notices}
                </Surface>
                <Surface tone="lime" title="Твои баллы — твой выбор." description="Добавь результаты, чтобы не вводить их заново. Баллы не превращаются в прогноз и не гарантируют зачисление.">
                    <p className="af-caption">Баллы ЕГЭ — персональные данные. Они доступны только после входа в этот аккаунт.</p>
                </Surface>
            </div>
            <Surface title="Баллы ЕГЭ" description="Укажи предметы и баллы от 0 до 100. Незаполненный предмет остаётся неизвестным.">
                {form.exams.length > 0
                    ? <div className="af-form-grid">{form.exams.map((exam, index) => <div className="af-score-row" key={exam.key}>
                        <label className="af-field"><span>ПРЕДМЕТ</span>
                            <select aria-label={`Предмет ${index + 1}`} value={exam.subject}
                                onChange={event => changeExam(exam.key, { subject: event.target.value as ExamSubject })}>
                                {EXAM_SUBJECTS.map(([subject, title]) => <option key={subject} value={subject}
                                    disabled={subject !== exam.subject && used.has(subject)}>{title}</option>)}
                            </select>
                        </label>
                        <label className="af-field"><span>БАЛЛ</span>
                            <input aria-label={`Балл: ${subjectTitle(exam.subject)}`} type="text" inputMode="numeric" maxLength={3}
                                placeholder="—" value={exam.score} onChange={event => changeExam(exam.key, { score: event.target.value })} />
                        </label>
                        <button type="button" className="af-score-remove" aria-label={`Удалить ${subjectTitle(exam.subject)}`}
                            onClick={() => removeExam(exam.key)}>×</button>
                    </div>)}</div>
                    : <p className="af-caption">Баллы пока не добавлены.</p>}
                <button type="button" className="af-action af-action--outline af-add-score"
                    disabled={form.exams.length >= EXAM_SUBJECTS.length} onClick={addExam}>+ Добавить предмет</button>
            </Surface>
        </form>}
    </>;
}

function SettingsEditor({ email }: { email: string }) {
    const resource = useResource('account/profile', accountProfile);
    const submission = useSubmission(), deletion = useSubmission();
    const [form, setForm] = useState<SettingsForm>({ theme: 'system', notifications: false, notificationRefresh: 'manual', notificationsConsent: false });
    const [loaded, setLoaded] = useState(false);
    const [confirm, setConfirm] = useState(false);
    const cancel = useRef<HTMLButtonElement>(null);

    useEffect(() => {
        if (!resource.data || loaded) return;
        setForm(settingsForm(resource.data));
        setLoaded(true);
    }, [resource.data, loaded]);

    useEffect(() => {
        if (!confirm) return;
        cancel.current?.focus();
        const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') setConfirm(false); };
        window.addEventListener('keydown', escape);
        return () => window.removeEventListener('keydown', escape);
    }, [confirm]);

    function submit(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        if (!resource.data) return;
        const payload: AccountProfileWrite = {
            displayName: resource.data.displayName,
            city: resource.data.city,
            targetYear: resource.data.targetYear,
            exams: resource.data.exams,
            preferences: { theme: form.theme, notifications: form.notifications, notificationRefresh: form.notificationRefresh },
            consents: { personalData: resource.data.consents.personalData, notifications: form.notificationsConsent },
        };
        void submission.run(async signal => {
            const saved = await saveAccountProfile(payload, signal);
            signal.throwIfAborted();
            setForm(settingsForm(saved));
            resource.retry();
        }, 'Настройки сохранены на сервере.');
    }

    function remove() {
        setConfirm(false);
        void deletion.run(async signal => {
            await deleteAccountProfile(signal);
            signal.throwIfAborted();
            setForm({ theme: 'system', notifications: false, notificationRefresh: 'manual', notificationsConsent: false });
            resource.retry();
        }, 'Данные профиля, баллы и согласия удалены.');
    }

    return <>
        <PageTitle kicker="НАСТРОЙКИ" title="Управляй своим пространством." description="Внешний вид, уведомления и приватность аккаунта." />
        <AccountCard email={email} />
        {resource.loading && !resource.data && <div role="status"><EmptyMessage title="Загружаем настройки" description="Получаем сохранённые предпочтения с сервера." /></div>}
        {resource.error && !resource.data && <div role="alert"><EmptyMessage title="Не удалось загрузить настройки" description={resource.error.message} action={<button type="button" className="af-action af-action--primary" onClick={resource.retry}>Повторить</button>} /></div>}
        {resource.data && <form onSubmit={submit} aria-busy={submission.busy}>
            <div className="af-split-grid">
                <Surface title="Внешний вид и события">
                    <label className="af-field"><span>ТЕМА ИНТЕРФЕЙСА</span>
                        <select value={form.theme} onChange={event => setForm(current => ({ ...current, theme: event.target.value as ProfileTheme }))}>
                            {THEMES.map(theme => <option key={theme.value} value={theme.value}>{theme.title}</option>)}
                        </select>
                    </label>
                    <label className="af-check"><input type="checkbox" checked={form.notifications}
                        onChange={event => setForm(current => ({ ...current, notifications: event.target.checked }))} />
                        <span>Показывать изменения по выбранным программам</span></label>
                    <label className="af-field"><span>Проверять новые уведомления</span>
                        <select value={form.notificationRefresh} disabled={!form.notifications}
                            onChange={event => setForm(current => ({
                                ...current, notificationRefresh: event.target.value as NotificationRefresh,
                            }))}>
                            <option value="manual">При открытии ленты</option>
                            <option value="minute">Каждую минуту в открытой ленте</option>
                            <option value="five_minutes">Каждые 5 минут в открытой ленте</option>
                        </select>
                    </label>
                    <label className="af-check"><input type="checkbox" checked={form.notificationsConsent}
                        onChange={event => setForm(current => ({ ...current, notificationsConsent: event.target.checked }))} />
                        <span>Согласен получать уведомления по email</span></label>
                    <p className="af-caption">Тема и уведомления сохраняются на сервере для этого аккаунта. Согласие на email можно отозвать в любой момент.</p>
                    <button className="af-action af-action--primary" type="submit" disabled={submission.busy}>{submission.busy ? 'Сохраняем…' : 'Сохранить настройки'}</button>
                    {submission.notices}
                </Surface>
                <Surface title="Данные и приватность" description="Профиль, баллы ЕГЭ, предпочтения и согласия хранятся отдельно для каждого аккаунта.">
                    <p className="af-caption">Согласие на обработку персональных данных: <b>{resource.data.consents.personalData ? 'выдано' : 'не выдано'}</b>.</p>
                    <p>Удаление очистит профиль и баллы, но сохранит аккаунт и возможность войти.</p>
                    <button className="af-danger-button" type="button" onClick={() => setConfirm(true)}>Очистить мои данные</button>
                    {deletion.notices}
                </Surface>
            </div>
        </form>}
        {confirm && <div className="af-modal-backdrop"><div className="af-modal" role="dialog" aria-modal="true" aria-labelledby="profile-delete-title">
            <h2 id="profile-delete-title">Удалить данные профиля?</h2>
            <p>Профиль, баллы ЕГЭ, предпочтения и согласия будут удалены с сервера. Аккаунт и вход останутся.</p>
            <div><button ref={cancel} type="button" onClick={() => setConfirm(false)}>Отмена</button><button type="button" onClick={remove}>Удалить данные</button></div>
        </div></div>}
    </>;
}

export function LiveProfilePage() {
    return <AccountGate>{email => <ProfileEditor key={email} email={email} />}</AccountGate>;
}

export function LiveSettingsPage() {
    return <AccountGate>{email => <SettingsEditor key={email} email={email} />}</AccountGate>;
}

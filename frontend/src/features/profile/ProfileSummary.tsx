import { Action, Surface } from '../../shared/UI';
import { subjectTitle } from '../../shared/examSubjects';
import { accountProfile } from '../../shared/profileDto';
import { useResource } from '../../shared/resource';
import { useAccount } from '../../shared/useAccount';

function Summary({ email }: { email: string }) {
    const resource = useResource('account/profile', accountProfile);
    if (!resource.data) return <Surface tone="soft" title="Мой профиль">
        {resource.loading
            ? <p role="status">Загружаем профиль…</p>
            : <p role="alert">Профиль сейчас недоступен. <button type="button" className="af-action af-action--outline" onClick={resource.retry}>Повторить</button></p>}
    </Surface>;
    const profile = resource.data;
    const filled = Boolean(profile.displayName || profile.city || profile.targetYear || profile.exams.length);
    const details = [profile.city, profile.targetYear ? `Год поступления: ${profile.targetYear}` : null].filter(Boolean).join(' · ');
    return <Surface tone="soft" title="Мой профиль" description="Данные из профиля аккаунта, а не демонстрационные значения.">
        <p style={{ overflowWrap: 'anywhere' }}><b>{profile.displayName || email}</b>{details && <> · {details}</>}</p>
        <p>{profile.exams.length
            ? `Баллы ЕГЭ: ${profile.exams.map(exam => `${subjectTitle(exam.subject)} — ${exam.score}`).join(' · ')}`
            : 'Баллы ЕГЭ пока не добавлены.'}</p>
        {resource.error && <p role="alert">Не удалось обновить профиль. Показаны предыдущие сведения.</p>}
        <Action to="/app/profile" variant={filled ? 'outline' : 'primary'}>{filled ? 'Открыть профиль ↗' : 'Заполнить профиль ↗'}</Action>
    </Surface>;
}

export function ProfileSummary() {
    const account = useAccount();
    if (account.status !== 'authenticated') return null;
    return <Summary key={account.session.account.id} email={account.session.account.email} />;
}

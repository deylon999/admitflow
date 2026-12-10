import { useId, useRef, useState } from 'react';

type PasswordField = 'password' | 'confirmation';
type PasswordProblem = { field: PasswordField; message: string };

export function usePasswordValidation() {
    const [problem, setProblem] = useState<(PasswordProblem & { revision: number }) | null>(null);
    const revision = useRef(0);

    function validate(form: HTMLFormElement, password: string, confirmation: string, loginMode: boolean) {
        const length = Array.from(password).length;
        const tooLong = length > 128 || new TextEncoder().encode(password).length > 512;
        let next: PasswordProblem | null = null;
        if (loginMode ? tooLong : length < 15 || tooLong) {
            next = {
                field: 'password',
                message: loginMode ? 'Пароль слишком длинный.' : 'Пароль должен содержать от 15 до 128 символов. Можно использовать пробелы и длинные фразы.',
            };
        } else if (!loginMode && password !== confirmation) {
            next = { field: 'confirmation', message: 'Пароли не совпадают.' };
        }
        setProblem(next ? { ...next, revision: ++revision.current } : null);
        if (next) (form.elements.namedItem(next.field) as HTMLInputElement | null)?.focus();
        return !next;
    }

    return { problem, validate, clear: () => setProblem(null) };
}

export function PasswordFields({ password, setPassword, confirmation, setConfirmation, problem, clearProblem, busy, loginMode = false }: {
    password: string;
    setPassword: (value: string) => void;
    confirmation: string;
    setConfirmation: (value: string) => void;
    problem: (PasswordProblem & { revision: number }) | null;
    clearProblem: () => void;
    busy: boolean;
    loginMode?: boolean;
}) {
    const errorId = useId();
    const fields = [
        { name: 'password', label: 'ПАРОЛЬ', value: password, setValue: setPassword, placeholder: loginMode ? 'Твой пароль' : 'Не менее 15 символов' },
        { name: 'confirmation', label: 'ПОДТВЕРЖДЕНИЕ ПАРОЛЯ', value: confirmation, setValue: setConfirmation, placeholder: 'Повтори пароль' },
    ];
    return <>{fields.slice(0, loginMode ? 1 : fields.length).map(field => {
        const error = problem?.field === field.name ? problem : undefined;
        return <div key={field.name}>
            <label className="af-field">
                <span>{field.label}</span>
                <input type="password" name={field.name} value={field.value} autoComplete={loginMode ? 'current-password' : 'new-password'}
                    onChange={event => { field.setValue(event.target.value); clearProblem(); }}
                    aria-invalid={error ? true : undefined} aria-describedby={error ? errorId : undefined}
                    placeholder={field.placeholder} required disabled={busy}/>
            </label>
            {error && <p key={error.revision} id={errorId} role="alert" className="af-auth-notice--error af-form-error">{error.message}</p>}
        </div>;
    })}</>;
}

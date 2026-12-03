import { useEffect, type ReactNode } from 'react';
import { retryAccount } from '../shared/account';
import { useAccount } from '../shared/useAccount';
import { Action, EmptyMessage } from '../shared/UI';
import { loginHref } from './access';
import { navigate } from './navigation';

export function RequireAccount({ path, children }: { path: string; children: ReactNode }) {
  const account = useAccount();
  const target = loginHref(path, window.location.search);

  useEffect(() => {
    if (account.status === 'anonymous') navigate(target, { replace: true });
  }, [account.status, target]);

  if (account.status === 'idle' || account.status === 'checking')
    return <div role="status"><EmptyMessage title="Проверяем доступ" description="Подтверждаем аккаунт на сервере." /></div>;
  if (account.status === 'error')
    return <div role="alert"><EmptyMessage title="Не удалось проверить аккаунт" description={account.error.message}
      action={<><button type="button" className="af-action af-action--primary" onClick={retryAccount}>Повторить</button><Action to={target} variant="outline">Войти</Action></>} /></div>;
  if (account.status === 'anonymous')
    return <div role="status"><EmptyMessage title="Войдите в аккаунт" description="Перенаправляем на страницу входа."
      action={<Action to={target}>Войти ↗</Action>} /></div>;
  return <>{children}</>;
}

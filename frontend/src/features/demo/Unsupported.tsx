import type { ReactNode } from 'react';
import { Action, Surface } from '../../shared/UI';

export function Unsupported({ children, unavailable }: {
    children: ReactNode;
    unavailable?: string;
}) {
    const demo = new URLSearchParams(location.search).get('mode') === 'demo';
    const params = new URLSearchParams(location.search);
    params.set('mode', demo ? 'live' : 'demo');
    const description = demo
        ? 'Все цифры и действия ниже — примеры. Данные не сохраняются на сервере.'
        : unavailable ?? 'Экран доступен в демонстрационном режиме.';
    return <><Surface tone="soft" title={demo ? 'Демонстрация интерфейса' : 'Функция пока не подключена'} description={description}><Action to={location.pathname + '?' + params.toString() + location.hash}>{demo ? 'Выйти из демо' : 'Посмотреть демо интерфейса'}</Action><Action to="/programs" variant="outline">Реальный каталог ↗</Action></Surface>{demo && children}</>;
}

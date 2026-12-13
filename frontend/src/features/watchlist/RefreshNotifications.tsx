import { useEffect } from 'react';
import { accountProfile } from '../../shared/profileDto';
import { useResource } from '../../shared/resource';

export function RefreshNotifications({ refresh }: { refresh: () => void }) {
    const { data } = useResource('account/profile', accountProfile);
    const preference = data?.preferences.notifications ? data.preferences.notificationRefresh : 'manual';
    useEffect(() => {
        if (preference !== 'minute' && preference !== 'five_minutes') return;
        const timer = window.setInterval(() => {
            if (document.visibilityState === 'visible') refresh();
        }, preference === 'minute' ? 60_000 : 300_000);
        return () => window.clearInterval(timer);
    }, [preference, refresh]);
    return null;
}

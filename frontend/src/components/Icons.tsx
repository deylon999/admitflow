import type { ReactNode, SVGProps } from 'react';

type Name = 'profile' | 'filters' | 'next' | 'refresh' | 'search' | 'cap' | 'layers' | 'bolt' | 'help' | 'chart' | 'users' | 'list' | 'check' | 'arrow' | 'menu' | 'sparkle' | 'home' | 'compass' | 'star' | 'heart' | 'compare' | 'clock' | 'bell' | 'settings';
export function Icon({ name, size = 21, ...props }: SVGProps<SVGSVGElement> & { name: Name; size?: number }) {
  const common = { stroke: 'currentColor', strokeWidth: 1.9, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const };
  const content: Record<Name, ReactNode> = {
    profile: <><circle cx="12" cy="8" r="4"/><path d="M4 21a8 7 0 0 1 16 0"/></>,
    filters: <><path d="M3 7h3m5 0h10M3 17h10m5 0h3"/><circle cx="8.5" cy="7" r="2.5"/><circle cx="15.5" cy="17" r="2.5"/></>,
    next: <path d="m9 6 6 6-6 6"/>,
    refresh: <path d="M21 4v6h-6M21 10a9 9 0 1 0-1.6 7"/>,
    search: <><circle cx="10.5" cy="10.5" r="7"/><path d="m16 16 5 5"/></>,
    cap: <><path d="m2 10 10-6 10 6-10 6-10-6Z"/><path d="M6 12.5v5c3 3 9 3 12 0v-5M22 10v7"/></>,
    layers: <><path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 12 9 5 9-5M3 16l9 5 9-5"/></>,
    bolt: <path d="m13 2-9 11h7l-1 9 10-12h-7l0-8Z"/>,
    help: <><path d="M9.5 9a2.75 2.75 0 1 1 4.6 2c-1.2 1-2.1 1.4-2.1 3"/><path d="M12 18v.2"/><circle cx="12" cy="12" r="10"/></>,
    chart: <><rect x="3" y="14" width="4" height="7" rx="1"/><rect x="10" y="9" width="4" height="12" rx="1"/><rect x="17" y="3" width="4" height="18" rx="1"/></>,
    users: <><circle cx="9" cy="8" r="3"/><path d="M2 20v-2c0-4 14-4 14 0v2H2Z"/><circle cx="18" cy="8" r="2.5"/><path d="M18 15c3 0 4.5 2 4.5 4v1H19"/></>,
    list: <><path d="M8 5h13M8 12h13M8 19h13"/><circle cx="3.5" cy="5" r="1"/><circle cx="3.5" cy="12" r="1"/><circle cx="3.5" cy="19" r="1"/></>,
    check: <path d="m4 12 5 5 11-11"/>,
    arrow: <><path d="M3 12h17m-7-7 7 7-7 7"/></>,
    menu: <path d="M3 6h18M3 12h18M3 18h18"/>,
    sparkle: <><path d="m12 2 2.4 7.6L22 12l-7.6 2.4L12 22l-2.4-7.6L2 12l7.6-2.4L12 2Z"/></>,
    home: <><path d="m3 11 9-8 9 8"/><path d="M5 10v10h14V10"/><path d="M10 20v-6h4v6"/></>,
    compass: <><circle cx="12" cy="12" r="9"/><path d="m15.5 8.5-2 5-5 2 2-5 5-2Z"/></>,
    star: <path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2L12 17.3l-5.6 2.9 1.1-6.2L3 9.6l6.2-.9L12 3Z"/>,
    heart: <path d="M12 20.5S4 15.5 4 9.5A4.5 4.5 0 0 1 12 6.8a4.5 4.5 0 0 1 8 2.7c0 6-8 11-8 11Z"/>,
    compare: <><path d="M4 7h14m-4-4 4 4-4 4"/><path d="M20 17H6m4 4-4-4 4-4"/></>,
    clock: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
    bell: <><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9Z"/><path d="M10 21h4"/></>,
    settings: <><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1-2.8 2.8-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.6V21h-4v-.1a1.7 1.7 0 0 0-1-1.6 1.7 1.7 0 0 0-1.9.3l-.1.1L4.2 17l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.6-1H3v-4h.1a1.7 1.7 0 0 0 1.6-1 1.7 1.7 0 0 0-.3-1.9L4.2 7 7 4.2l.1.1a1.7 1.7 0 0 0 1.9.3 1.7 1.7 0 0 0 1-1.6V3h4v.1a1.7 1.7 0 0 0 1 1.6 1.7 1.7 0 0 0 1.9-.3l.1-.1L19.8 7l-.1.1a1.7 1.7 0 0 0-.3 1.9 1.7 1.7 0 0 0 1.6 1h.1v4H21a1.7 1.7 0 0 0-1.6 1Z"/></>,
  };
  return <svg {...common} width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true" {...props}>{content[name]}</svg>;
}

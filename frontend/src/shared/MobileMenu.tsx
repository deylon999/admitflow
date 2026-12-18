import { useId, type MouseEvent, type ReactNode } from 'react';
import { Icon } from '../components/Icons';

export function MobileMenu({ children }: { children: ReactNode }) {
  const id = useId();

  function closeAfterNavigation(event: MouseEvent<HTMLElement>) {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (event.target instanceof Element && event.target.closest('a[href]')) {
      event.currentTarget.hidePopover();
    }
  }

  return <>
    <button className="mobile-menu" type="button" popoverTarget={id} aria-label="Меню">
      <Icon name="menu" size={19} />
    </button>
    <nav id={id} popover="auto" className="mobile-menu-panel" aria-label="Меню" onClick={closeAfterNavigation}>
      {children}
    </nav>
  </>;
}

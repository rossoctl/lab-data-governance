import { useCallback, useRef, type MouseEvent } from 'react';

export function useCataloguePanel() {
  const selectedButton = useRef<HTMLButtonElement>(null);
  const listRegion = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLElement | null>(null);
  const focusOnOpen = useRef(false);
  const attachPanel = useCallback((element: HTMLElement | null) => {
    panel.current = element;
    if (element && focusOnOpen.current) {
      focusOnOpen.current = false;
      element.focus();
    }
  }, []);
  const focusList = useCallback(() => {
    (selectedButton.current ?? listRegion.current)?.focus();
  }, []);

  function selectRow(event: MouseEvent, active: boolean, select: () => void) {
    if (event.detail > 1) return;
    const native = event.nativeEvent;
    const moveFocus = event.detail === 0 || ('pointerType' in native && native.pointerType === 'touch');
    if (active) {
      if (moveFocus) panel.current?.focus();
      return;
    }
    focusOnOpen.current = moveFocus;
    select();
  }

  return { selectedButton, listRegion, attachPanel, focusList, selectRow };
}

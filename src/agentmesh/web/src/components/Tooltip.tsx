import { useId, useState } from 'react';
import type { ReactNode } from 'react';

export type TooltipPlacement = 'top' | 'bottom' | 'left' | 'right';

interface TooltipProps {
  /** Tooltip body. Strings are rendered on a single line. */
  content: ReactNode;
  children: ReactNode;
  placement?: TooltipPlacement;
  /** Delay before showing, ms. */
  delay?: number;
  disabled?: boolean;
  className?: string;
}

const placementClasses: Record<TooltipPlacement, string> = {
  top: 'bottom-full left-1/2 -translate-x-1/2 mb-2',
  bottom: 'top-full left-1/2 -translate-x-1/2 mt-2',
  left: 'right-full top-1/2 -translate-y-1/2 mr-2',
  right: 'left-full top-1/2 -translate-y-1/2 ml-2',
};

const arrowClasses: Record<TooltipPlacement, string> = {
  top: 'top-full left-1/2 -translate-x-1/2 -mt-1',
  bottom: 'bottom-full left-1/2 -translate-x-1/2 -mb-1',
  left: 'left-full top-1/2 -translate-y-1/2 -ml-1',
  right: 'right-full top-1/2 -translate-y-1/2 -mr-1',
};

export default function Tooltip({
  content,
  children,
  placement = 'top',
  delay = 150,
  disabled = false,
  className = '',
}: TooltipProps) {
  const [visible, setVisible] = useState(false);
  const [timer, setTimer] = useState<number | null>(null);
  const tooltipId = useId();

  function open() {
    if (disabled) return;
    const handle = window.setTimeout(() => setVisible(true), delay);
    setTimer(handle);
  }

  function close() {
    if (timer !== null) {
      window.clearTimeout(timer);
      setTimer(null);
    }
    setVisible(false);
  }

  return (
    <span
      className={`relative inline-flex ${className}`}
      onMouseEnter={open}
      onMouseLeave={close}
      onFocus={open}
      onBlur={close}
      aria-describedby={visible ? tooltipId : undefined}
    >
      {children}

      {visible && !disabled && (
        <span
          id={tooltipId}
          role="tooltip"
          className={`absolute z-50 whitespace-nowrap rounded-md bg-gray-900 dark:bg-gray-700 px-2.5 py-1.5 text-xs font-medium text-white shadow-lg pointer-events-none ${placementClasses[placement]}`}
        >
          {content}
          <span
            className={`absolute w-2 h-2 rotate-45 bg-gray-900 dark:bg-gray-700 ${arrowClasses[placement]}`}
          />
        </span>
      )}
    </span>
  );
}

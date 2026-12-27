import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Button } from "@openai/apps-sdk-ui/components/Button";
import { ArrowLeft, ArrowRight } from "@openai/apps-sdk-ui/components/Icon";
import { ShimmerText } from "@openai/apps-sdk-ui/components/ShimmerText";

export function WidgetHeader({ title, subtitle, actions }: {
  title: string; subtitle?: ReactNode; actions?: ReactNode;
}) {
  return (
    <header className="widget-header">
      <div className="min-w-0">
        <h2>{title}</h2>
        {subtitle && <div className="widget-muted mt-1 text-sm">{subtitle}</div>}
      </div>
      {actions && <div className="widget-actions">{actions}</div>}
    </header>
  );
}

export function WidgetStatus({ message, loading }: { message: string; loading?: boolean }) {
  return (
    <div className="widget-panel widget-status" role="status" aria-busy={loading}>
      {loading ? <ShimmerText>{message}</ShimmerText> : message}
    </div>
  );
}

export function usePaginatedListHeight(items: readonly unknown[], paginated: boolean) {
  const listRef = useRef<HTMLUListElement>(null);
  const [minHeight, setMinHeight] = useState(0);

  useLayoutEffect(() => {
    const list = listRef.current;
    if (!paginated || !list) {
      setMinHeight(0);
      return;
    }

    let width = 0;
    let tallest = 0;
    const measure = () => {
      const bounds = list.getBoundingClientRect();
      if (width !== bounds.width) {
        width = bounds.width;
        tallest = 0;
      }
      // Expanded details can grow the panel without increasing its minimum size.
      if (!list.querySelector("details[open]")) tallest = Math.max(tallest, bounds.height);
      setMinHeight(tallest);
    };

    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(list);
    return () => observer.disconnect();
  }, [items, paginated]);

  return { listRef, minHeight };
}

export function Pager({ index, total, onChange, label, count }: {
  index: number; total: number; onChange: (index: number) => void; label: string; count?: string;
}) {
  if (total < 2) return null;
  return (
    <nav className="widget-pager" aria-label={label}>
      <Button color="secondary" variant="ghost" className="widget-target" onClick={() => onChange(index - 1)}
        disabled={index === 0} aria-label={`Previous ${label.toLowerCase()}`}>
        <ArrowLeft aria-hidden="true" />
      </Button>
      <span className="widget-muted text-sm tabular-nums" aria-live="polite">
        {count ?? `${index + 1} of ${total}`}
      </span>
      <Button color="secondary" variant="ghost" className="widget-target" onClick={() => onChange(index + 1)}
        disabled={index >= total - 1} aria-label={`Next ${label.toLowerCase()}`}>
        <ArrowRight aria-hidden="true" />
      </Button>
    </nav>
  );
}

export function Metric({ label, children, className = "" }: { label: string; children: ReactNode; className?: string }) {
  return (
    <div className={`min-w-0 ${className}`}>
      <dt className="widget-muted text-sm">{label}</dt>
      <dd className="mt-1 font-medium tabular-nums">{children}</dd>
    </div>
  );
}

/// <reference types="vite/client" />

interface Window {
  openai?: {
    widgetState?: unknown;
    setWidgetState?: (state: Record<string, unknown>) => void;
  };
}

import { createRoot } from "react-dom/client";
import { RouteView, type Route } from "../route-view";
import { useWidget } from "../widget-bridge";
import { WidgetStatus } from "../widget-ui";

function App() {
  const { app, data, error, isLoading } = useWidget<{ routes: Route[] }>("Climbing Routes");
  if (error) return <WidgetStatus message={error} />;
  if (isLoading) return <WidgetStatus message="Loading routes…" loading />;
  return <RouteView routes={data?.routes ?? []} app={app} />;
}

createRoot(document.getElementById("routes-root")!).render(<App />);

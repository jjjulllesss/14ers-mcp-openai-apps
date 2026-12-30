import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { Button } from "@openai/apps-sdk-ui/components/Button";
import { ArrowLeft } from "@openai/apps-sdk-ui/components/Icon";
import { ForecastView } from "../forecast-view";
import { RouteView, type Route } from "../route-view";
import { withForecastDetails, type WeatherData } from "../weather-data";
import { openRoute, useWidget, type WidgetToolCaller } from "../widget-bridge";
import { Metric, WidgetHeader, WidgetStatus } from "../widget-ui";

interface Mountain {
  mountain_id?: number;
  name: string;
  rank: number | null;
  elevation: number | null;
  elevation_ft: string;
  mountain_range: string | null;
  county: string | null;
  nearby_towns: string | null;
  image_url: string | null;
}

type ToolOutput = { mountain: Mountain | null; route_count?: number };
type Section = "routes" | "weather";
type Detail = { section: "routes"; routes: Route[] } | { section: "weather"; weather: WeatherData };
type Bridge = Parameters<typeof openRoute>[0];

function Summit({ mountain, routeCount, app, callTool }: {
  mountain: Mountain;
  routeCount?: number;
  app: Bridge;
  callTool?: WidgetToolCaller;
}) {
  const [detail, setDetail] = useState<Detail>();
  const [pending, setPending] = useState<Section>();
  const [error, setError] = useState<string>();
  const [imageError, setImageError] = useState(false);
  const routesButton = useRef<HTMLButtonElement>(null);
  const forecastButton = useRef<HTMLButtonElement>(null);
  const backButton = useRef<HTMLButtonElement>(null);
  const restoreFocus = useRef<Section>(undefined);

  useEffect(() => {
    if (detail) backButton.current?.focus();
    else if (restoreFocus.current) {
      (restoreFocus.current === "routes" ? routesButton : forecastButton).current?.focus();
      restoreFocus.current = undefined;
    }
  }, [detail]);

  async function load(section: Section) {
    if (!callTool || pending) return;
    setPending(section);
    setError(undefined);
    try {
      const result = await callTool(
        section === "routes" ? "get_mountain_routes" : "get_mountain_weather",
        mountain.mountain_id != null ? { mountain_id: mountain.mountain_id } : { mountain_name: mountain.name },
      );
      const data = result.structuredContent as { routes?: Route[]; weather?: WeatherData } | undefined;
      if (section === "weather" && data?.weather) {
        setDetail({ section, weather: withForecastDetails(data.weather, result._meta) });
      }
      else if (section === "routes" && !result.isError && Array.isArray(data?.routes)) setDetail({ section, routes: data.routes });
      else throw new Error("Missing tool result.");
    } catch {
      setError(section === "routes" ? "Couldn't load routes. Try again." : "Couldn't load the forecast. Try again.");
    } finally {
      setPending(undefined);
    }
  }

  if (detail) {
    return (
      <section aria-label={detail.section === "routes" ? "Requested routes" : "Requested forecast"}>
        <Button ref={backButton} className="widget-target mb-1" variant="ghost" color="secondary" onClick={() => {
          restoreFocus.current = detail.section;
          setDetail(undefined);
        }}><ArrowLeft aria-hidden="true" /> Back to summit</Button>
        {detail.section === "routes" ? <RouteView routes={detail.routes} app={app} /> : <ForecastView weather={detail.weather} />}
      </section>
    );
  }

  return (
    <section className="widget-panel widget-peak" aria-label="Summit details">
      {mountain.image_url && !imageError && (
        <div className="widget-peak-photo">
          <img src={mountain.image_url} alt={mountain.name} onError={() => setImageError(true)} />
        </div>
      )}
      <div className="min-w-0">
        <WidgetHeader title={mountain.name} subtitle={[mountain.mountain_range, mountain.county].filter(Boolean).join(" · ")} />
        <div className="px-4 pb-4 sm:px-5 sm:pb-5">
          <dl className="widget-subtle grid grid-cols-2 gap-3 rounded-xl p-3 text-sm sm:grid-cols-3">
            {mountain.elevation_ft && <Metric label="Elevation">{mountain.elevation_ft}</Metric>}
            {mountain.rank != null && <Metric label="Colorado rank">#{mountain.rank}</Metric>}
            {routeCount != null && <Metric label="Routes">{routeCount}</Metric>}
            {mountain.nearby_towns && <Metric className="col-span-full" label="Nearby towns">{mountain.nearby_towns}</Metric>}
          </dl>
          <div className="widget-actions mt-4">
            <Button ref={routesButton} className="widget-target" color="primary" disabled={!callTool || !!pending || routeCount === 0}
              onClick={() => void load("routes")}>View routes</Button>
            <Button ref={forecastButton} className="widget-target" color="secondary" variant="outline" disabled={!callTool || !!pending}
              onClick={() => void load("weather")}>Check forecast</Button>
          </div>
          {pending && <p className="mt-2 text-sm" role="status"><span className="widget-loading-text">{pending === "routes" ? "Loading routes…" : "Loading forecast…"}</span></p>}
          {error && <p className="mt-2 text-sm" role="status">{error}</p>}
        </div>
      </div>
    </section>
  );
}

function App() {
  const { app, callTool, data, error, isLoading } = useWidget<ToolOutput>("Mountain Information");
  if (error) return <WidgetStatus message={error} />;
  if (isLoading) return <WidgetStatus message="Loading summit details…" loading />;
  if (!data?.mountain) return <WidgetStatus message="No summit matched this search." />;
  return <Summit key={data.mountain.mountain_id ?? data.mountain.name} mountain={data.mountain} routeCount={data.route_count} app={app} callTool={callTool} />;
}

createRoot(document.getElementById("mountain-info-root")!).render(<App />);

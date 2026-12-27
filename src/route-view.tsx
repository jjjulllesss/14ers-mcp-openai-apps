import { useState } from "react";
import { Button } from "@openai/apps-sdk-ui/components/Button";
import { openRoute } from "./widget-bridge";
import { Metric, Pager, usePaginatedListHeight, WidgetHeader, WidgetStatus } from "./widget-ui";

export interface Route {
  route_id?: number;
  mountain_name: string;
  route_name: string;
  route_difficulty: string | null;
  roundtrip_distance: number | null;
  elevation_gain: number | null;
  mountain_range: string | null;
  snow: boolean | null;
  snow_difficulty?: string | null;
  risk_factor_exposure: string | null;
  risk_factor_rockfall: string | null;
  risk_factor_route_finding: string | null;
  risk_factor_commitment: string | null;
  route_url: string | null;
  standard: boolean | null;
}

function RouteRow({ route, openLink }: { route: Route; openLink: (url: string) => Promise<void> }) {
  const [linkError, setLinkError] = useState(false);
  const source = route.route_url;
  const risks: [string, string | null][] = [
    ["Exposure", route.risk_factor_exposure], ["Rockfall", route.risk_factor_rockfall],
    ["Route finding", route.risk_factor_route_finding], ["Commitment", route.risk_factor_commitment],
  ];
  const knownRisks = risks.filter(([, value]) => value);
  const details = [route.route_difficulty, route.standard && "Standard route",
    route.snow && (route.snow_difficulty ?? "Snow route")].filter(Boolean).join(" · ");

  return (
    <li className="widget-divider border-t px-4 py-3 sm:px-5">
      <h3 className="font-semibold">{route.route_name}</h3>
      <p className="widget-muted mt-0.5 text-sm">{[route.mountain_name, route.mountain_range].filter(Boolean).join(" · ")}</p>
      {details && <p className="mt-1 text-sm">{details}</p>}
      <dl className="mt-2 grid grid-cols-2 gap-3 text-sm">
        {route.roundtrip_distance != null && <Metric label="Round trip">{route.roundtrip_distance.toFixed(1)} mi</Metric>}
        {route.elevation_gain != null && <Metric label="Elevation gain">{route.elevation_gain.toLocaleString("en-US")} ft</Metric>}
      </dl>
      {(knownRisks.length > 0 || source) && (
        <details className="mt-1">
          <summary className="widget-muted w-fit cursor-pointer py-3 text-sm">Route details</summary>
          {knownRisks.length > 0 && (
            <dl className="widget-subtle grid grid-cols-2 gap-3 rounded-xl p-3 text-sm">
              {knownRisks.map(([label, value]) => <Metric key={label} label={label}>{value}</Metric>)}
            </dl>
          )}
          {source && (
            <Button className="widget-target mt-2" color="secondary" variant="outline" onClick={async () => {
              setLinkError(false);
              try { await openLink(source); }
              catch { setLinkError(true); }
            }}>Open route source</Button>
          )}
          {linkError && <p className="mt-2 text-sm" role="status">Couldn't open the route source.</p>}
        </details>
      )}
    </li>
  );
}

const PAGE_SIZE = 3;

export function RouteView({ routes, app }: { routes: Route[]; app?: Parameters<typeof openRoute>[0] }) {
  const [page, setPage] = useState(0);
  const total = Math.ceil(routes.length / PAGE_SIZE);
  const { listRef, minHeight } = usePaginatedListHeight(routes, total > 1);
  const index = Math.max(0, Math.min(page, total - 1));
  const start = index * PAGE_SIZE;
  const end = Math.min(start + PAGE_SIZE, routes.length);

  if (!routes.length) return <WidgetStatus message="No routes match this search." />;

  return (
    <section className="widget-panel" aria-label="Climbing routes">
      <WidgetHeader title="Climbing routes" subtitle={`${routes.length} ${routes.length === 1 ? "route" : "routes"}`} />
      <div style={{ minHeight }}>
        <ul ref={listRef}>
          {routes.slice(start, end).map((route) => (
            <RouteRow key={route.route_id ?? `${route.mountain_name}-${route.route_name}`} route={route} openLink={(url) => openRoute(app, url)} />
          ))}
        </ul>
      </div>
      <Pager index={index} total={total} onChange={setPage} label="Route page" count={`${start + 1}–${end} of ${routes.length}`} />
    </section>
  );
}

import { useMemo, useState } from "react";
import { forecastDays, formatForecastTime, type WeatherData, type WeatherPeriod } from "./weather-data";
import { Metric, Pager, usePaginatedListHeight, WidgetHeader, WidgetStatus } from "./widget-ui";

const DAYS_PER_PAGE = 3;

function numberValue(value?: number | { value?: number }) {
  return typeof value === "number" ? value : value?.value;
}

function ForecastPeriod({ period, timeZone }: { period: WeatherPeriod; timeZone?: string }) {
  const temperature = numberValue(period.temperature);
  const unitCode = typeof period.temperature === "object" ? period.temperature?.unitCode : undefined;
  const unit = unitCode?.endsWith("degC") ? "C" : unitCode?.endsWith("degF") ? "F" : period.temperatureUnit ?? "F";
  const precipitation = numberValue(period.probabilityOfPrecipitation);
  const start = formatForecastTime(period.start_time, timeZone);
  const end = formatForecastTime(period.end_time, timeZone);

  return (
    <article className="widget-subtle min-w-0 rounded-lg p-3">
      <div className="flex items-start gap-3">
        {period.icon && <img src={period.icon} alt="" width="44" height="44" className="shrink-0 rounded-lg" />}
        <div className="min-w-0">
          <h4 className="text-sm font-semibold">{period.name ?? "Forecast period"}</h4>
          {(start || end) && <p className="widget-muted mt-0.5 text-sm">{[start, end].filter(Boolean).join(" – ")}</p>}
          {period.short_forecast && <p className="mt-1 text-sm">{period.short_forecast}</p>}
        </div>
      </div>
      <dl className="mt-3 flex flex-wrap gap-x-6 gap-y-2 text-sm">
        {temperature != null && <Metric label="Temperature">{temperature}°{unit}</Metric>}
        {precipitation != null && <Metric label="Precipitation">{precipitation}%</Metric>}
        {period.wind_speed && <Metric label="Wind">{[period.wind_speed, period.wind_direction].filter(Boolean).join(" ")}</Metric>}
      </dl>
      {period.detailed_forecast && period.detailed_forecast !== period.short_forecast && (
        <details className="mt-1 text-sm">
          <summary className="widget-muted w-fit cursor-pointer py-3">Forecast details</summary>
          <p className="pb-2">{period.detailed_forecast}</p>
        </details>
      )}
    </article>
  );
}

export function ForecastView({ weather }: { weather?: WeatherData | null }) {
  const [page, setPage] = useState(0);
  const days = useMemo(() => weather && weather.status !== "unavailable" ? forecastDays(weather) : [], [weather]);
  const total = Math.ceil(days.length / DAYS_PER_PAGE);
  const index = Math.max(0, Math.min(page, total - 1));
  const firstDay = index * DAYS_PER_PAGE;
  const lastDay = Math.min(firstDay + DAYS_PER_PAGE, days.length);
  const { listRef, minHeight } = usePaginatedListHeight(days, total > 1);
  if (!weather || !days.length) {
    return <WidgetStatus message="No National Weather Service forecast is available for this summit." />;
  }

  const updated = formatForecastTime(weather.updated_at, weather.time_zone);

  return (
    <section className="widget-panel" aria-label="Mountain forecast">
      <WidgetHeader title={`${weather.mountain_name} forecast`} subtitle={
        <>{weather.source ?? "National Weather Service"}{updated && <><br />Updated {updated}</>}</>
      } />
      {weather.status === "stale" && (
        <p role="status" className="widget-subtle px-4 py-2 text-sm sm:px-5">Forecast may be out of date. Check the latest forecast before leaving.</p>
      )}
      <div style={{ minHeight }}>
        <ul ref={listRef} aria-label="Forecast days">
          {days.slice(firstDay, lastDay).map(({ date, periods }) => (
            <li key={date} className="widget-divider border-t px-4 py-3 sm:px-5">
              <h3 className="mb-2 font-semibold">{date}</h3>
              <div className={periods.length > 1 ? "grid gap-2 sm:grid-cols-2" : undefined}>
                {periods.map((period, periodIndex) => (
                  <ForecastPeriod key={period.start_time ?? periodIndex} period={period} timeZone={weather.time_zone} />
                ))}
              </div>
            </li>
          ))}
        </ul>
      </div>
      <Pager index={index} total={total} onChange={setPage} label="Forecast page"
        count={`Days ${firstDay + 1}–${lastDay} of ${days.length}`} />
    </section>
  );
}

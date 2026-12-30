import { useMemo, useState } from "react";
import { ChevronRight } from "@openai/apps-sdk-ui/components/Icon";
import { forecastDays, formatForecastTime, type WeatherData, type WeatherPeriod } from "./weather-data";
import { Metric, Pager, usePaginatedListHeight, WidgetHeader, WidgetStatus } from "./widget-ui";

const DAYS_PER_PAGE = 3;

function numberValue(value?: number | { value?: number }) {
  return typeof value === "number" ? value : value?.value;
}

function formatTemperature(period: WeatherPeriod) {
  const temperature = numberValue(period.temperature);
  if (temperature == null) return null;
  const unitCode = typeof period.temperature === "object" ? period.temperature?.unitCode : undefined;
  const unit = unitCode?.endsWith("degC") ? "C" : unitCode?.endsWith("degF") ? "F" : period.temperatureUnit ?? "F";
  return `${temperature}°${unit}`;
}

function ForecastPeriod({ period, timeZone }: { period: WeatherPeriod; timeZone?: string }) {
  const temperature = formatTemperature(period);
  const precipitation = numberValue(period.probabilityOfPrecipitation);
  const start = formatForecastTime(period.start_time, timeZone);
  const end = formatForecastTime(period.end_time, timeZone);

  return (
    <article className="widget-subtle min-w-0 rounded-lg p-3">
      <div className="flex items-start gap-3">
        {period.icon && <img src={period.icon} alt="" width="44" height="44" className="shrink-0 rounded-lg" />}
        <div className="min-w-0">
          <h3 className="text-sm font-semibold">{period.name ?? "Forecast period"}</h3>
          {(start || end) && <p className="widget-muted mt-0.5 text-sm">{[start, end].filter(Boolean).join(" – ")}</p>}
          {period.short_forecast && <p className="mt-1 text-sm">{period.short_forecast}</p>}
        </div>
      </div>
      <dl className="mt-3 flex flex-wrap gap-x-6 gap-y-2 text-sm">
        {temperature && <Metric label="Temperature">{temperature}</Metric>}
        {precipitation != null && <Metric label="Precipitation">{precipitation}%</Metric>}
        {period.wind_speed && <Metric label="Wind">{[period.wind_speed, period.wind_direction].filter(Boolean).join(" ")}</Metric>}
      </dl>
      {period.detailed_forecast && period.detailed_forecast !== period.short_forecast && (
        <p className="widget-muted mt-2 text-sm">{period.detailed_forecast}</p>
      )}
    </article>
  );
}

function ForecastDay({ date, periods, timeZone }: { date: string; periods: WeatherPeriod[]; timeZone?: string }) {
  const temperatures = periods.slice(0, 2).flatMap((period) => {
    const value = formatTemperature(period);
    return value ? [{ name: period.name ?? "Forecast period", value }] : [];
  });
  const conditions = periods.find((period) => period.short_forecast)?.short_forecast;

  return (
    <li className="widget-divider border-t">
      <details className="group">
        <summary className="widget-forecast-row widget-target flex min-w-0 cursor-pointer items-center gap-2 px-3 text-sm sm:px-5">
          <span className="shrink-0 whitespace-nowrap font-semibold">{date}</span>
          <span className="widget-muted min-w-0 flex-1 truncate">{conditions}</span>
          {temperatures.length > 0 && (
            <span className="shrink-0 whitespace-nowrap font-medium tabular-nums">
              <span aria-hidden="true">{temperatures.map(({ value }) => value).join(" / ")}</span>
              <span className="sr-only">{temperatures.map(({ name, value }) => `${name}: ${value}`).join(", ")}</span>
            </span>
          )}
          <ChevronRight className="widget-muted size-4 shrink-0 group-open:rotate-90" aria-hidden="true" />
        </summary>
        <div className={`grid gap-2 px-3 pb-3 sm:px-5 ${periods.length > 1 ? "sm:grid-cols-2" : ""}`}>
          {periods.map((period, periodIndex) => (
            <ForecastPeriod key={period.start_time ?? periodIndex} period={period} timeZone={timeZone} />
          ))}
        </div>
      </details>
    </li>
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
            <ForecastDay key={date} date={date} periods={periods} timeZone={weather.time_zone} />
          ))}
        </ul>
      </div>
      <Pager index={index} total={total} onChange={setPage} label="Forecast page"
        count={`Days ${firstDay + 1}–${lastDay} of ${days.length}`} />
    </section>
  );
}

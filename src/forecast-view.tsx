import { useState } from "react";
import { forecastPeriods, formatForecastTime, type WeatherData } from "./weather-data";
import { Metric, Pager, WidgetHeader, WidgetStatus } from "./widget-ui";

function numberValue(value?: number | { value?: number }) {
  return typeof value === "number" ? value : value?.value;
}

export function ForecastView({ weather }: { weather?: WeatherData | null }) {
  const [selection, setSelection] = useState(0);
  const periods = weather ? forecastPeriods(weather) : [];
  const index = Math.max(0, Math.min(selection, periods.length - 1));
  const period = periods[index];
  if (!weather || !period || weather.status === "unavailable") {
    return <WidgetStatus message="No National Weather Service forecast is available for this summit." />;
  }

  const temperature = numberValue(period.temperature);
  const unitCode = typeof period.temperature === "object" ? period.temperature?.unitCode : undefined;
  const unit = unitCode?.endsWith("degC") ? "C" : unitCode?.endsWith("degF") ? "F" : period.temperatureUnit ?? "F";
  const precipitation = numberValue(period.probabilityOfPrecipitation);
  const start = formatForecastTime(period.start_time, weather.time_zone);
  const end = formatForecastTime(period.end_time, weather.time_zone);
  const updated = formatForecastTime(weather.updated_at, weather.time_zone);

  return (
    <section className="widget-panel" aria-label="Mountain forecast">
      <WidgetHeader title={`${weather.mountain_name} forecast`} subtitle={
        <>{weather.source ?? "National Weather Service"}{updated && <><br />Updated {updated}</>}</>
      } />
      {weather.status === "stale" && (
        <p role="status" className="widget-subtle px-4 py-2 text-sm sm:px-5">Forecast may be out of date. Check the latest forecast before leaving.</p>
      )}
      <article className="widget-divider border-t px-4 py-3 sm:px-5" aria-live="polite">
        <div className="flex items-start gap-3">
          {period.icon && <img src={period.icon} alt="" width="44" height="44" className="shrink-0 rounded-lg" />}
          <div className="min-w-0">
            <h3 className="font-semibold">{period.name ?? "Forecast period"}</h3>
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
          <details key={index} className="mt-1 text-sm">
            <summary className="widget-muted w-fit cursor-pointer py-3">Forecast details</summary>
            <p className="pb-2">{period.detailed_forecast}</p>
          </details>
        )}
      </article>
      <Pager index={index} total={periods.length} onChange={setSelection} label="Forecast period" />
    </section>
  );
}

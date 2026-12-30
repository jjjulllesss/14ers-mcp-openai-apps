export interface WeatherPeriod {
  name?: string;
  start_time?: string;
  end_time?: string;
  temperature?: number | { value?: number; unitCode?: string };
  temperatureUnit?: string;
  wind_speed?: string;
  wind_direction?: string;
  short_forecast?: string;
  detailed_forecast?: string;
  probabilityOfPrecipitation?: number | { value?: number; unitCode?: string };
  icon?: string;
}

export interface WeatherData {
  mountain_name: string;
  location: {
    latitude: number;
    longitude: number;
  };
  current_conditions?: WeatherPeriod;
  source?: string;
  updated_at?: string;
  status?: "fresh" | "stale" | "unavailable";
  time_zone?: string;
  forecast: WeatherPeriod[];
}

export function withForecastDetails(weather: WeatherData, meta?: Record<string, unknown>): WeatherData {
  const details = meta?.weather_period_details;
  if (!Array.isArray(details) || details.length !== weather.forecast.length) return weather;
  return {
    ...weather,
    forecast: weather.forecast.map((period, index) => {
      const { detailed_forecast, icon } = details[index] ?? {};
      return {
        ...period,
        detailed_forecast: typeof detailed_forecast === "string" ? detailed_forecast : period.detailed_forecast,
        icon: typeof icon === "string" ? icon : period.icon,
      };
    }),
  };
}

function forecastPeriods(weather: WeatherData) {
  // Earlier widget results stored the first forecast period in current_conditions.
  const first = weather.current_conditions;
  return first && Object.keys(first).length ? [first, ...weather.forecast] : weather.forecast;
}

export function forecastDays(weather: WeatherData) {
  const dateOptions = { weekday: "short", month: "short", day: "numeric" } as const;
  let dateFormat: Intl.DateTimeFormat;
  try {
    dateFormat = new Intl.DateTimeFormat("en-US", { ...dateOptions, timeZone: weather.time_zone ?? "UTC" });
  } catch {
    dateFormat = new Intl.DateTimeFormat("en-US", { ...dateOptions, timeZone: "UTC" });
  }
  const days = new Map<string, WeatherPeriod[]>();
  for (const period of forecastPeriods(weather)) {
    // Keep an overnight period with the local day on which it starts.
    const start = new Date(period.start_time ?? period.end_time ?? "");
    const day = Number.isNaN(start.getTime()) ? "Date unavailable" : dateFormat.format(start);
    const periods = days.get(day) ?? [];
    periods.push(period);
    days.set(day, periods);
  }
  return Array.from(days, ([date, periods]) => ({ date, periods }));
}

export function formatForecastTime(value?: string, timeZone?: string) {
  if (!value) return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;

  try {
    return new Intl.DateTimeFormat("en-US", {
      timeZone: timeZone ?? "UTC", weekday: "short", hour: "numeric", minute: "2-digit", timeZoneName: "short",
    }).format(date);
  } catch {
    return value;
  }
}

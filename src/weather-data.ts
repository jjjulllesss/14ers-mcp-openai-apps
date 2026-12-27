interface WeatherPeriod {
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

export function forecastPeriods(weather: WeatherData) {
  // Earlier widget results stored the first forecast period in current_conditions.
  const first = weather.current_conditions;
  return first && Object.keys(first).length ? [first, ...weather.forecast] : weather.forecast;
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

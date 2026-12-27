import { createRoot } from "react-dom/client";
import { ForecastView } from "../forecast-view";
import type { WeatherData } from "../weather-data";
import { useWidget } from "../widget-bridge";
import { WidgetStatus } from "../widget-ui";

function App() {
  const { data, error, isLoading } = useWidget<{ weather: WeatherData }>("Weather Forecast");
  if (data?.weather) return <ForecastView key={data.weather.mountain_name} weather={data.weather} />;
  if (error) return <WidgetStatus message={error} />;
  if (isLoading) return <WidgetStatus message="Loading forecast…" loading />;
  return <ForecastView />;
}

createRoot(document.getElementById("weather-root")!).render(<App />);

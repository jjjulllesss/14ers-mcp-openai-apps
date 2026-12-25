---
name: plan-a-14er
description: Help compare Colorado 14er routes and prepare for a potential outing using 14ers route data and the National Weather Service forecast. Use when someone asks which 14er to choose, compares routes, or plans a hike for a specific date.
---

# Prepare for a Colorado 14er outing

1. Use the user's stated experience, location, distance and elevation-gain limits, and intended date. Ask for the missing constraint only when it would materially change the shortlist. Use the selected summit from the 14ers widget when the user says “this one.” If the summit is ambiguous, ask which one they mean before looking up its weather.
2. Use `get_mountains` for geographic discovery, `get_mountain_info` for a named peak, and `get_mountain_routes` for route comparison. Pass any supported filters the user supplied. Compare up to three relevant routes using round-trip miles, elevation gain, difficulty class, exposure, route-finding and the route link when available. Mark unknown values explicitly.
3. For a selected summit and date, call `get_mountain_weather`. Match the date to forecast periods in the summit's local time zone. Describe the data as a National Weather Service forecast for the grid point and include its validity window and update time when available. Say when the requested date is outside the returned window or the forecast is unavailable.
4. Summarize the trade-offs and provide the available source links. Route descriptions and the forecast do not establish current trail, snow, avalanche, road or access conditions. Treat these as separate checks and avoid declaring a route safe from the forecast alone.

Reply in the user's language. Prefer a short comparison when several routes qualify. Keep the primary result readable in text as well as in the widget.

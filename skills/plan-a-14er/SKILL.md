---
name: plan-a-14er
description: Plan a Colorado 14er outing or compare routes using 14ers.com-linked peak and route records and National Weather Service forecasts. Use when someone names a summit, asks which route fits their experience or constraints, or wants to prepare for a specific date.
---

# Plan a Colorado 14er outing

Organize the answer around the summit, the route, current conditions and access, and the forecast. Keep the route comparison readable in text as well as in the widget. Use English unless the user asks for another language.

## 1. Identify the summit and the outing

- Use the user's experience, season or date, starting area, and limits for round-trip mileage and elevation gain. Ask a focused question only if the missing detail would change the shortlist.
- Use `get_mountains` for geographic discovery and `get_mountain_info` for a named summit. Resolve “this one” to the summit selected in the 14ers widget. If a name matches multiple peaks, ask which one before choosing an itinerary or obtaining a forecast.
- Keep the exact summit and route names returned by the tools. Link the 14ers.com peak page from `mountain_url` when available.

## 2. Compare the routes

- Call `get_mountain_routes` with the user's supported filters, such as range, difficulty class, maximum distance or gain, and snow or standard-route preference. Compare up to three routes that fit.
- Include **route name and link**, **class**, **round-trip miles**, and **elevation gain in feet**. When available, report **exposure**, **rockfall**, **route finding**, and **commitment** as separate ratings. Make missing values explicit.
- Label the standard route when the source identifies it. Explain alternate or snow-route trade-offs using the returned fields. A standard-route label describes the route option and does not establish how suitable it is for this outing. Treat class, mileage, elevation gain, and the four risk ratings as separate factors.
- Use `route_url` for the individual route description. Avoid inventing junctions, trailhead distances, or rating values that the tools did not return.

## 3. Check conditions and access

- Identify which details still need a dated source check for the chosen route and trailhead. Use the linked 14ers.com pages as starting points for recent peak conditions reports, trip reports, and trailhead access information. Treat user-supplied reports as observations specific to the reporter's date and route.
- Where relevant, verify road surface and vehicle access, parking or shuttle arrangements, seasonal gates, closures or permits, and recent snow or ice. Check the responsible land manager for current access restrictions and the Colorado Avalanche Information Center for avalanche information when relevant.
- The 14ers tools return route records and forecasts. If no current report or access source was consulted, label those items **unverified**. Keep the route's snow designation separate from an observation of snow on the ground.

## 4. Check the forecast and summarize

- For a selected summit and date, call `get_mountain_weather`. Match the date to the forecast periods in the summit's local time zone. Give the relevant validity window, forecast update time, and NWS source link when available.
- Describe the result as an NWS forecast for the grid point. State whether the requested date is outside the returned window or the forecast is unavailable. Use wind, precipitation and thunderstorms when they are relevant to the user's plan, without judging a route safe from the forecast alone.
- Finish with the main trade-off and the checks that could change the choice. Keep route facts, dated observations, and forecasts attributed to their own sources.

# Colorado 14ers MCP Server

An intelligent MCP server that provides comprehensive information about Colorado's 14,000+ foot peaks (14ers) through ChatGPT Apps. Built with React, TypeScript, and Python, this server offers interactive widgets and powerful search capabilities to help hikers explore and plan their mountain adventures.

## What It Does

The Colorado 14ers MCP Server is a specialized tool that connects ChatGPT to a rich database of Colorado mountain information. It enables natural language queries about mountains, routes, weather, and planning, with results displayed through beautiful, interactive visual widgets directly in the ChatGPT interface.

## Features

### 🗻 Mountain Search & Discovery

**Get Mountains** - Search and filter Colorado 14ers with powerful query capabilities:
- **Elevation filtering**: Find mountains by elevation range (e.g., all peaks above 14,000ft)
- **Geographic filtering**: Filter by mountain range (Elk, Front, Mosquito, San Juan, Sangre de Cristo, Sawatch, Tenmile), county, or nearby towns
- **Name search**: Case-insensitive partial matching (e.g., "Elbert" matches "Mt. Elbert")
- **Rank filtering**: Include or exclude unranked peaks, or search by specific rank
- **Flexible sorting**: Sort by elevation or rank, ascending or descending
- **Interactive map widget**: Results are displayed on an interactive Leaflet map showing all matching peaks with clickable markers and a results panel

### 📍 Detailed Mountain Information

**Get Mountain Information** - Get comprehensive details about any specific 14er:
- Complete mountain profile including elevation, rank, range, county, and nearby towns
- Geographic coordinates for navigation
- Mountain images and links to external resources
- Route count for the mountain
- **Visual widget**: Beautiful card-based display with mountain photo, key statistics, and quick access to routes and weather

### 🛤️ Route Planning & Analysis

**Get Routes** - Find climbing routes with detailed specifications:
- **Difficulty filtering**: Filter by class (Class 1-5, Difficult Class 2, Easy Class 3)
- **Distance & elevation**: Filter by roundtrip distance and elevation gain ranges
- **Route characteristics**: Filter by standard routes, snow routes, or both
- **Risk assessment**: View risk factors including exposure, rockfall, route finding, and commitment levels
- **Mountain & range filtering**: Find routes for specific mountains or ranges
- **Flexible sorting**: Sort by mountain name, distance, elevation gain, or difficulty
- Personalized recommendations based on experience level and preferences

### 🌤️ Weather Intelligence

**Get Weather** retrieves National Weather Service forecast periods for a 14er:
- Local validity windows, forecast update time, and source
- Temperature, wind speed and direction, and precipitation probability
- Forecast descriptions and a link to the source in the tool results

## Interactive Widgets

### Mountains Map Widget
An interactive Leaflet map that displays search results with:
- Clickable markers for each mountain
- Automatic bounds fitting to show all results
- Results panel with mountain details
- Smooth marker selection and highlighting
- Fully responsive design optimized for both desktop and mobile devices
- Compact mobile layout with scrollable results panel

### Mountain Info Widget
A beautiful card-based display featuring:
- High-quality mountain photography
- Key statistics (elevation, rank, range, county)
- Geographic information and nearby towns
- Quick access links to routes and weather
- Responsive grid layout (side-by-side on desktop, stacked on mobile)
- Optimized mobile layout with fixed image height and scrollable content

### Routes Widget
An interactive list widget displaying route information:
- Detailed route cards with difficulty badges
- Risk factor indicators (exposure, rockfall, route finding, commitment)
- Distance and elevation gain metrics
- Standard route and snow route indicators
- Fully responsive design with compact mobile layout
- Personalized route recommendations based on experience level

### Weather Widget
An interactive carousel widget for weather forecasts:
- Local validity windows for the available forecast periods
- Visual weather icons and emoji indicators
- Temperature, wind, and precipitation data
- Horizontal scrolling carousel interface
- Fully responsive design with optimized card sizes for mobile

## Technical Architecture

- **Backend**: MCP Python SDK 2.x server with PostgreSQL database
- **Frontend**: React + TypeScript widgets built with Vite
- **UI Components**: OpenAI Apps SDK UI components
- **Styling**: Tailwind CSS with mobile-first responsive design
- **Mapping**: Leaflet.js for interactive maps
- **Carousel**: Embla Carousel for weather forecast navigation
- **Deployment**: Alpic hosts the MCP server and packaged widget assets. Supabase serves the database and mountain images.
- **Build System**: Vite bundles named by content hash and verified by subresource integrity

## Data Sources

The server connects to a comprehensive PostgreSQL database containing:
- Complete 14er mountain data (names, elevations, ranks, locations)
- Detailed route information with difficulty ratings
- Geographic data (ranges, counties, coordinates, nearby towns)
- Mountain images and external resource links
- Real-time weather data integration

## Use Cases

- **Trip Planning**: "Show me all 14ers near Denver with routes under 10 miles"
- **Route Discovery**: "Find Class 2 routes in the Sawatch Range with low rockfall risk"
- **Weather Checking**: "What's the weather forecast for Mt. Elbert this weekend?"
- **Mountain Research**: "Tell me about Longs Peak and show me its routes"
- **Adventure Planning**: "Find the easiest routes for beginners in the Front Range"

## Build the widgets

Use Node.js 22.12 or later and pnpm. Run `pnpm install --frozen-lockfile` and
`pnpm run tsc`. The widgets use the [MCP Apps bridge](https://developers.openai.com/apps-sdk/build/chatgpt-ui)
for tool results, follow-up tool calls, and display modes.

The terminal deployment below builds and uploads the widgets with the server.
The Supabase uploader remains available for releases using the earlier
storage workflow. The HTML templates pin their JS and CSS to exact built
contents. Keep published bundles available while cached widgets or rollback
revisions reference them.

## Test the ChatGPT plugin

The portable package uses `plugin.json`, `mcp.json`, and `skills/plan-a-14er/SKILL.md`.
Zip those paths from the repository root, with the manifests at the top level.
For preview testing, build the package from a temporary copy and set the
server URL in that copy of `mcp.json` to the Alpic preview's HTTPS `/mcp`
endpoint. The checked-in manifest points to production.

In ChatGPT, compare a few routes, select a summit on the map and ask for
“its routes,” then check the selected summit's forecast. Verify the forecast
has local validity windows, distinguish an unavailable forecast from an empty
search, and check the map on mobile. Before public submission, add the app's
public privacy and support URLs and review the package in the OpenAI Plugins
dashboard.

## Deploy and verify from the terminal

Alpic's Git integration deploys the branch assigned to each environment. Use
this path for changes whose checked-in HTML already points to published
bundles. For a release with new widget assets, the CLI path below packages the
frontend and Python server together. MCP serves the JS and CSS inside each
widget's HTML so startup needs no separate asset requests. Each HTML revision
gets its own resource URI. Supabase still serves the database and mountain images.

With Node and the locked pnpm dependencies installed, run:

```bash
alpic whoami
bash scripts/deploy-alpic.sh
```

Sign in with `alpic login` once or supply `ALPIC_API_KEY` through your secret
store and set `ALPIC_PROJECT_ID` in your local deployment environment. The
script deploys the current Git commit to the existing 14ers
preview environment. Use `--stage /path/to/empty-directory` to prepare and
inspect its payload without an Alpic login or deployment. After review and
merge, `bash scripts/deploy-alpic.sh --production` requires the exact commit
on `origin/main` before it deploys. The same terminal check accepts the
production URL. Before switching versions, allow cached views that still use
the previous asset URLs to age out or retain those assets for rollback.

Verify the result:

```bash
uv run --frozen python scripts/check-preview.py \
  https://14ers-mcp-openai-app-0ed13284.alpic.live/mcp --alpic-assets --weather
```

The check exercises four MCP schemas and widgets, verifies their inline content
or external asset integrity and CORS, and calls the database and NWS. For a Git-triggered build that still
references Supabase bundles, omit `--alpic-assets`.

The MCP SDK 2.x migration branch supports both protocol revisions with
stateless HTTP. Run the same check with `--protocol legacy` to exercise the
client handshake and with `--protocol 2026-07-28` to exercise the new
request format. For the Alpic preview, add `--alpic-openai-client` to the
modern check. [Alpic's gateway](https://docs.alpic.ai/build-deploy/endpoints#supported-mcp-protocol-versions)
enables the new revision only for clients named with the `openai-mcp` prefix.
With `--protocol auto --alpic-openai-client`, the check verifies discovery
selects the new revision. For custom hosts outside Alpic, set
`MCP_ALLOWED_HOSTS` to the exact hostname.

### Skills over MCP

The stateless server advertises the Skills extension to compatible MCP
2026-07-28 clients. It exposes `skill://plan-a-14er/SKILL.md` from the same
source file included in the portable ChatGPT plugin. The terminal check can
verify discovery, file integrity, and parity with that packaged skill:

```bash
uv run --frozen python scripts/check-preview.py \
  https://14ers-mcp-openai-app-0ed13284.alpic.live/mcp \
  --alpic-assets --weather --alpic-openai-client --protocol auto --skills
```

The OpenAI client prefix exercises Alpic's modern gateway path. Whether the
skill loads automatically depends on the client. The plugin ZIP carries the
workflow for hosts that install skills from the package.

### Monitor server responses

Run the terminal check with `--ids --weather --skills --json` to validate
exact lookups, weather freshness, and the published skill. Pass
`--alpic-openai-client` for Alpic's modern gateway path. The probe exits
nonzero on failure and reports the failed component, including tool transport,
widget assets, database-backed lookups, weather, or skill discovery. Start it
from your monitoring system on the cadence you need.

### Alpic Insights

The existing mountain, route and forecast tools accept an optional
`user_intent` category when Alpic provides `ALPIC_INTENT_META_KEY`.
`send_feedback` is available when Alpic provides `ALPIC_FEEDBACK_META_KEY`.
It accepts a predefined issue, its source (`user` or `model`), and optionally
the affected 14ers tool. Both features send categories through MCP response
metadata. They require no new application credential and accept no free text
for Insights. Session replay and payload collection are controlled separately
in the [Alpic privacy settings](https://docs.alpic.ai/analytics/privacy.md).

The published Alpic Python Insights package requires MCP SDK 1.x. This server
uses the same Alpic response metadata contract with its MCP SDK 2.x handlers.
Alpic documents collection for production deployments. Add `--insights` to the
terminal check on an Insights-enabled deployment to verify both schemas
without writing analytics events. To verify ingestion after a test interaction,
inspect the target environment with
[`alpic insights intent list`](https://docs.alpic.ai/cli/insights-intent-list.md)
and [`alpic insights feedback list`](https://docs.alpic.ai/cli/insights-feedback-list.md).

Mountain and route IDs come from the catalog's existing database IDs.
Name-based queries and imports remain available. Apply
`supabase/migrations/20261227180153_add_route_mountain_id.sql` before deploying
the server version that queries `routes.mountain_id`. The migration retains the
original foreign key and keeps name-based imports synchronized during the
transition.

Weather provides `checked_at` and
`status` alongside the NWS update time and source. A forecast is `fresh`
when it has usable periods and the NWS update is at most six hours old.
A forecast with usable periods but an older or unverifiable source timestamp
is `stale`. A failed request or a response without usable periods is
`unavailable`. Expired periods are omitted.

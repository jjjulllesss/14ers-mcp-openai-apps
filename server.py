from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import cached_property, lru_cache
from hashlib import sha256
from pathlib import Path
from time import monotonic
from typing import Awaitable, Callable, Dict, List, Tuple, Optional, Any, Literal
import logging
import re

import mcp.types as types
from mcp import MCPError
from mcp.extensions.skills.server import Skills
from mcp.server import Server, ServerRequestContext, apply_extensions
from mcp.server.lowlevel.server import CacheHint
from mcp.server.transport_security import TransportSecuritySettings
from dotenv import load_dotenv
import os
import psycopg2
from contextlib import contextmanager
import httpx
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

import alpic_insights


@dataclass(frozen=True)
class MountainsWidget:
    identifier: str
    title: str
    template_uri: str
    invoking: str
    invoked: str
    component: str
    description: str
    extra_asset_origins: tuple[str, ...] = ()
    display_modes: tuple[str, ...] = ("inline",)
    callable_from_widget: bool = False

    @property
    def html(self) -> str:
        return _load_widget_html(self.component)

    @cached_property
    def resource_uri(self) -> str:
        if '<script type="module">' not in self.html:
            return self.template_uri
        version = sha256(self.html.encode("utf-8")).hexdigest()[:20]
        return f"{self.template_uri}?v={version}"

    @property
    def mime_type(self) -> str:
        if WIDGET_ASSET_ORIGIN.search(self.html):
            return MCP_APP_MIME_TYPE
        return LEGACY_WIDGET_MIME_TYPE


ASSETS_DIR = Path(__file__).resolve().parent / "assets"
MCP_APP_MIME_TYPE = "text/html;profile=mcp-app"
LEGACY_WIDGET_MIME_TYPE = "text/html+skybridge"
WIDGET_ASSET_ORIGIN = re.compile(r'<meta name="mcp-app-assets" content="([^"]+)">')
WIDGET_VERSION_QUERY = re.compile(r"v=[a-f0-9]{20}")
SUPABASE_ORIGIN = "https://kxvaohpqmhdtptwnaoyb.supabase.co"
LOGGER = logging.getLogger(__name__)

@lru_cache(maxsize=None)
def _load_widget_html(component_name: str) -> str:
    html_path = ASSETS_DIR / f"{component_name}.html"
    if html_path.exists():
        return html_path.read_text(encoding="utf8")

    fallback_candidates = sorted(ASSETS_DIR.glob(f"{component_name}-*.html"))
    if fallback_candidates:
        return fallback_candidates[-1].read_text(encoding="utf8")

    raise FileNotFoundError(
        f'Widget HTML for "{component_name}" not found in {ASSETS_DIR}. '
        f"Make sure the assets directory contains the {component_name}.html file."
    )


widget = MountainsWidget(
    identifier="mountains-map",
    title="Show Mountains Map",
    template_uri="ui://widget/mountains.html",
    invoking="Searching for mountains...",
    invoked="Found mountains",
    component="mountains",
    description="Browse Colorado 14ers on a topographic map and select a peak.",
    extra_asset_origins=("https://basemap.nationalmap.gov",),
    display_modes=("inline", "fullscreen"),
)

mountain_info_widget = MountainsWidget(
    identifier="mountain-info",
    title="Mountain Information",
    template_uri="ui://widget/mountain-info.html",
    invoking="Loading mountain information...",
    invoked="Mountain information loaded",
    component="mountain-info",
    description="Inspect a peak and open its routes or weather forecast.",
    extra_asset_origins=("https://api.weather.gov",),
)

routes_widget = MountainsWidget(
    identifier="routes-list",
    title="Routes List",
    template_uri="ui://widget/routes.html",
    invoking="Loading routes...",
    invoked="Routes loaded",
    component="routes",
    description="Compare climbing routes, distances, elevation gain, and difficulty.",
    callable_from_widget=True,
)

weather_widget = MountainsWidget(
    identifier="weather-carousel",
    title="Weather Forecast",
    template_uri="ui://widget/weather.html",
    invoking="Loading weather forecast...",
    invoked="Weather forecast loaded",
    component="weather",
    description="Browse National Weather Service forecast periods for a peak.",
    extra_asset_origins=("https://api.weather.gov",),
    callable_from_widget=True,
)


WIDGETS_BY_ID: Dict[str, MountainsWidget] = {
    widget.identifier: widget,
    mountain_info_widget.identifier: mountain_info_widget,
    routes_widget.identifier: routes_widget,
    weather_widget.identifier: weather_widget,
}
WIDGETS_BY_URI: Dict[str, MountainsWidget] = {
    widget.template_uri: widget,
    mountain_info_widget.template_uri: mountain_info_widget,
    routes_widget.template_uri: routes_widget,
    weather_widget.template_uri: weather_widget,
}





# Database connection management
def _get_db_config() -> Dict[str, str]:
    """Load and return database configuration from environment variables."""
    load_dotenv()
    # Default to "postgres" for Supabase if dbname is not set
    dbname = os.getenv("dbname") or "postgres"
    user = os.getenv("user")
    password = os.getenv("password")
    host = os.getenv("host")
    port = os.getenv("port")
    
    # Validate required environment variables
    if not user:
        raise ValueError("Environment variable 'user' is required but not set")
    if not password:
        raise ValueError("Environment variable 'password' is required but not set")
    if not host:
        raise ValueError("Environment variable 'host' is required but not set")
    if not port:
        raise ValueError("Environment variable 'port' is required but not set")
    
    return {
        "user": user,
        "password": password,
        "host": host,
        "port": port,
        "dbname": dbname,
    }


@contextmanager
def _get_db_connection():
    """Context manager for database connections. Ensures proper cleanup."""
    config = _get_db_config()
    connection = None
    try:
        connection = psycopg2.connect(
            user=config["user"],
            password=config["password"],
            host=config["host"],
            port=config["port"],
            dbname=config["dbname"],
            connect_timeout=5,
            sslmode="require",
        )
        yield connection
    finally:
        if connection:
            connection.close()


def _execute_query(query: str, params: Optional[List[Any]] = None) -> List[Tuple]:
    """Execute a SQL query and return the results. Handles connection management."""
    started = monotonic()
    try:
        with _get_db_connection() as connection, connection.cursor() as cursor:
            cursor.execute("SET LOCAL statement_timeout = '5s'")
            cursor.execute(query, params or [])
            return cursor.fetchall()
    except Exception as exc:
        LOGGER.warning(
            "dependency=postgres status=error duration_ms=%.0f error_type=%s",
            (monotonic() - started) * 1000, type(exc).__name__,
        )
        raise


# Constants for mountains query
_MOUNTAINS_SELECT_FIELDS = "mountain_name, rank, elevation, mountain_range, county, latitude, longitude, nearby_towns, image_filename, mountain_url, mountain_description, mountain_id"
_MOUNTAINS_IMAGE_BASE_URL = "https://kxvaohpqmhdtptwnaoyb.supabase.co/storage/v1/object/public/mountains/"
_MOUNTAINS_VALID_ORDER_BY = {"elevation", "rank"}
_MOUNTAINS_VALID_ORDER_DIRECTION = {"ASC", "DESC"}
_MOUNTAINS_MAX_LIMIT = 1000
_MOUNTAINS_RANK_FILTERS = {
    "exclude_unranked": " AND rank IS NOT NULL",
    "only_unranked": " AND rank IS NULL",
    "include_all": "",
}

# Constants for routes query
_ROUTES_SELECT_FIELDS = "mountain_name, route_name, route_difficulty, roundtrip_distance, elevation_gain, mountain_range, snow, snow_difficulty, risk_factor_exposure, risk_factor_rockfall, risk_factor_route_finding, risk_factor_commitment, route_url, standard, id, mountain_id"
_ROUTES_VALID_ORDER_BY = {"roundtrip_distance", "elevation_gain", "route_difficulty", "mountain_name"}
_ROUTES_VALID_ORDER_DIRECTION = {"ASC", "DESC"}
_ROUTES_DIFFICULTY_ORDER = """CASE lower(route_difficulty)
    WHEN 'class 1' THEN 1
    WHEN 'class 2' THEN 2
    WHEN 'difficult class 2' THEN 2.5
    WHEN 'easy class 3' THEN 2.75
    WHEN 'class 3' THEN 3
    WHEN 'class 4' THEN 4
    WHEN 'class 5' THEN 5
END"""

_ROUTES_MAX_LIMIT = 1000

# Constants for weather
FORECAST_PERIODS = 14
NWS_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36',
    'Accept': 'application/json',
}


# Pydantic models for input validation
class MountainsInput(BaseModel):
    """Schema for get_mountains tool."""
    limit: Optional[int] = Field(default=10, ge=1, le=1000)
    min_elevation: Optional[int] = None
    max_elevation: Optional[int] = None
    rank_filter: Optional[str] = None
    name_search: Optional[str] = None
    mountain_range: Optional[Literal["Elk", "Front", "Mosquito", "San Juan", "Sangre de Cristo", "Sawatch", "Tenmile"]] = None
    county: Optional[str] = None
    nearby_towns: Optional[str] = None
    order_by: Optional[str] = Field(default="elevation")
    order_direction: Optional[str] = Field(default="DESC")
    
    @field_validator("order_by")
    @classmethod
    def validate_order_by(cls, v: Optional[str]) -> str:
        if v is None or v not in _MOUNTAINS_VALID_ORDER_BY:
            return "elevation"
        return v
    
    @field_validator("order_direction")
    @classmethod
    def validate_order_direction(cls, v: Optional[str]) -> str:
        if v is None:
            return "DESC"
        v_upper = v.upper()
        if v_upper not in _MOUNTAINS_VALID_ORDER_DIRECTION:
            return "DESC"
        return v_upper


class RoutesInput(BaseModel):
    """Schema for get_mountain_routes tool."""
    mountain_id: int | None = Field(default=None, gt=0, le=2147483647, strict=True)
    route_id: int | None = Field(default=None, gt=0, le=2147483647, strict=True)
    limit: Optional[int] = Field(default=10, ge=1, le=1000)
    mountain_name: Optional[str] = None
    route_name: Optional[str] = None
    route_difficulty: Optional[List[str]] = None
    mountain_range: Optional[Literal["Elk", "Front", "Mosquito", "San Juan", "Sangre de Cristo", "Sawatch", "Tenmile"]] = None
    snow: Optional[bool] = None
    standard: Optional[bool] = None
    min_distance: Optional[float] = None
    max_distance: Optional[float] = None
    min_elevation_gain: Optional[int] = None
    max_elevation_gain: Optional[int] = None
    order_by: Optional[str] = Field(default="mountain_name")
    order_direction: Optional[str] = Field(default="ASC")
    
    @field_validator("order_by")
    @classmethod
    def validate_order_by(cls, v: Optional[str]) -> str:
        if v is None or v not in _ROUTES_VALID_ORDER_BY:
            return "mountain_name"
        return v
    
    @field_validator("order_direction")
    @classmethod
    def validate_order_direction(cls, v: Optional[str]) -> str:
        if v is None:
            return "ASC"
        v_upper = v.upper()
        if v_upper not in _ROUTES_VALID_ORDER_DIRECTION:
            return "ASC"
        return v_upper


class MountainLookupInput(BaseModel):
    mountain_name: str | None = None
    mountain_id: int | None = Field(default=None, gt=0, le=2147483647, strict=True)

    @model_validator(mode="after")
    def require_mountain(self):
        if self.mountain_id is None and not (self.mountain_name or "").strip():
            raise ValueError("Provide mountain_id or mountain_name.")
        return self


# Use the canonical database name to resolve exact matches before partial ones.
_MOUNTAIN_LOOKUP_NAME = "regexp_replace(lower(mountain_name), '^m(ount|t\\.?) +', 'mt. ')"


def _normalize_mountain_name(value: str) -> str:
    return re.sub(r"^m(?:ount|t\.?) +", "mt. ", value.strip(), flags=re.IGNORECASE).lower()


async def _find_mountain(name: str | None, mountain_id: int | None) -> Tuple[Optional[Tuple], Optional[str]]:
    if mountain_id is not None:
        query = f"SELECT {_MOUNTAINS_SELECT_FIELDS} FROM mountains WHERE mountain_id = %s"
        rows = await asyncio.to_thread(_execute_query, query, [mountain_id])
        return (rows[0], None) if rows else (None, "No mountain found for that ID.")
    normalized = _normalize_mountain_name(name or "")
    if not normalized:
        return None, "Enter a mountain name."
    query = (
        f"SELECT {_MOUNTAINS_SELECT_FIELDS} FROM mountains "
        f"WHERE strpos({_MOUNTAIN_LOOKUP_NAME}, %s) > 0 "
        f"ORDER BY ({_MOUNTAIN_LOOKUP_NAME} = %s) DESC, mountain_name LIMIT 4"
    )
    rows = await asyncio.to_thread(_execute_query, query, [normalized, normalized])
    if not rows:
        return None, f"No mountain found matching '{name}'."
    exact = [row for row in rows if _normalize_mountain_name(row[0]) == normalized]
    if len(exact) == 1 or len(rows) == 1:
        return (exact or rows)[0], None
    choices = ", ".join(row[0] for row in (exact or rows)[:3])
    return None, f"'{name}' matches multiple mountains. Specify a peak, for example: {choices}."


def _mountains_add_filter(query: str, params: List, condition: str, value: Any, use_like: bool = False) -> Tuple[str, List]:
    """Helper to add a filter condition to the mountains query if value is present."""
    if value is None or value == "":
        return query, params
    
    if use_like:
        return query + f" AND {condition} ILIKE %s", params + [f"%{value}%"]
    
    # Check if condition already contains an operator (>=, <=, >, <, =)
    if any(op in condition for op in [">=", "<=", ">", "<", "="]):
        # Condition already has operator, just add the parameter placeholder
        return query + f" AND {condition} %s", params + [value]
    else:
        # No operator in condition, use equality
        return query + f" AND {condition} = %s", params + [value]


def _mountains_format_row(row: Tuple) -> str:
    """Format a single mountain row into a readable string."""
    mountain_name, rank, elevation, mountain_range_val, county_val, latitude, longitude, nearby_towns_val, image_filename, mountain_url, mountain_description, mountain_id = row
    
    # Build fields dictionary with all available data
    fields = {
        "Name": mountain_name,
        "Elevation": f"{elevation}ft",
        "Rank": rank if rank is not None else None,
        "Range": mountain_range_val,
        "County": county_val,
        "Location": f"{latitude}, {longitude}" if latitude and longitude else None,
        "Nearby Towns": nearby_towns_val,
        "Description": mountain_description,
    }
    
    # Filter out None values and join
    return "\n".join(f"{k}: {v}" for k, v in fields.items() if v is not None)


def _mountains_row_to_dict(row: Tuple) -> Dict[str, Any]:
    """Convert a mountain row to a dictionary for structured content."""
    mountain_name, rank, elevation, mountain_range_val, county_val, latitude, longitude, nearby_towns_val, image_filename, mountain_url, mountain_description, mountain_id = row
    
    # Construct image URL if filename exists
    image_url = None
    if image_filename:
        image_url = f"{_MOUNTAINS_IMAGE_BASE_URL}{image_filename}"
    
    return {
        "mountain_id": mountain_id,
        "name": mountain_name,
        "rank": rank,
        "elevation": elevation,
        "elevation_ft": f"{elevation}ft",
        "mountain_range": mountain_range_val,
        "county": county_val,
        "latitude": float(latitude) if latitude is not None else None,
        "longitude": float(longitude) if longitude is not None else None,
        "nearby_towns": nearby_towns_val,
        "image_url": image_url,
        "mountain_url": mountain_url,
    }


def _mountain_info_row_to_dict(row: Tuple) -> Dict[str, Any]:
    """Include the description only in the detailed lookup."""
    return {**_mountains_row_to_dict(row), "description": row[-2]}


def _routes_add_filter(query: str, params: List, condition: str, value: Any, use_like: bool = False) -> Tuple[str, List]:
    """Helper to add a filter condition to the routes query if value is present."""
    if value is None or value == "":
        return query, params
    
    if use_like:
        return query + f" AND {condition} ILIKE %s", params + [f"%{value}%"]
    return query + f" AND {condition} = %s", params + [value]


def _routes_format_row(row: Tuple) -> str:
    """Format a single route row into a readable string."""
    mountain_name, route_name, route_difficulty, roundtrip_distance, elevation_gain, range_val, snow, snow_difficulty, risk_exposure, risk_rockfall, risk_route_finding, risk_commitment, route_url, standard, route_id, mountain_id = row
    
    # Build fields dictionary with all available data
    fields = {
        "Mountain": mountain_name,
        "Route Name": route_name,
        "Difficulty": route_difficulty,
        "Roundtrip Distance": f"{roundtrip_distance} miles" if roundtrip_distance else None,
        "Elevation Gain": f"{elevation_gain}ft" if elevation_gain else None,
        "Range": range_val,
        "Snow Route": "Yes" if snow else "No" if snow is not None else None,
        "Snow Difficulty": snow_difficulty if snow else None,
        "Risk - Exposure": risk_exposure,
        "Risk - Rockfall": risk_rockfall,
        "Risk - Route Finding": risk_route_finding,
        "Risk - Commitment": risk_commitment,
        "Standard Route": "Yes" if standard else "No" if standard is not None else None,
        "URL": route_url,
    }
    
    # Filter out None values and join
    return "\n".join(f"{k}: {v}" for k, v in fields.items() if v is not None)


def _routes_row_to_dict(row: Tuple) -> Dict[str, Any]:
    """Convert a route row to a dictionary for structured content."""
    mountain_name, route_name, route_difficulty, roundtrip_distance, elevation_gain, range_val, snow, snow_difficulty, risk_exposure, risk_rockfall, risk_route_finding, risk_commitment, route_url, standard, route_id, mountain_id = row
    
    result = {
        "route_id": route_id,
        "mountain_id": mountain_id,
        "mountain_name": mountain_name,
        "route_name": route_name,
        "route_difficulty": route_difficulty,
        "roundtrip_distance": float(roundtrip_distance) if roundtrip_distance else None,
        "elevation_gain": int(elevation_gain) if elevation_gain else None,
        "mountain_range": range_val,
        "snow": bool(snow) if snow is not None else None,
        "risk_factor_exposure": risk_exposure,
        "risk_factor_rockfall": risk_rockfall,
        "risk_factor_route_finding": risk_route_finding,
        "risk_factor_commitment": risk_commitment,
        "route_url": route_url,
        "standard": bool(standard) if standard is not None else None,
    }
    
    # Only include snow_difficulty if snow is True
    if snow:
        result["snow_difficulty"] = snow_difficulty
    
    return result


def _resource_description(widget: MountainsWidget) -> str:
    return f"{widget.title} widget markup"


def _tool_meta(widget: MountainsWidget) -> Dict[str, Any]:
    meta = {
        "openai/outputTemplate": widget.resource_uri,
        "openai/toolInvocation/invoking": widget.invoking,
        "openai/toolInvocation/invoked": widget.invoked,
    }
    if widget.callable_from_widget:
        meta["openai/widgetAccessible"] = True
    if widget.mime_type == MCP_APP_MIME_TYPE:
        audiences = ["model", "app"] if widget.callable_from_widget else ["model"]
        meta["ui"] = {"resourceUri": widget.resource_uri, "visibility": audiences}
    return meta


def _resource_meta(widget: MountainsWidget, html: str) -> Dict[str, Any]:
    asset_origin = WIDGET_ASSET_ORIGIN.search(html)
    origins = {SUPABASE_ORIGIN, *widget.extra_asset_origins}
    if asset_origin:
        origins.add(asset_origin[1])
    alpic_host = os.environ.get("ALPIC_HOST")
    domain = os.environ.get("MCP_WIDGET_DOMAIN") or (
        f"https://{alpic_host}" if alpic_host else "https://14ers.alpic.live"
    )
    return {
        "ui": {
            "domain": domain,
            "csp": {"connectDomains": [], "resourceDomains": sorted(origins)},
            "availableDisplayModes": list(widget.display_modes),
        },
        "openai/widgetDescription": widget.description,
        "openai/widgetDomain": domain,
        "openai/widgetCSP": {"connect_domains": [], "resource_domains": sorted(origins)},
        "openai/ui": {"availableDisplayModes": list(widget.display_modes)},
    }


def _tool_invocation_meta(widget: MountainsWidget) -> Dict[str, Any]:
    return {
        "openai/toolInvocation/invoking": widget.invoking,
        "openai/toolInvocation/invoked": widget.invoked,
    }


# Tool execution handlers - separate functions for each tool's logic
async def _query_mountains(arguments: Dict) -> types.CallToolResult:
    """Query the mountains table with optional filters and sorting."""
    
    # Extract arguments (already validated by Pydantic with defaults applied)
    limit = arguments.get("limit") or 10
    rank_filter = arguments.get("rank_filter")
    order_by = arguments.get("order_by", "elevation")
    order_direction = arguments.get("order_direction", "DESC")

    # Build the query dynamically
    query = f"SELECT {_MOUNTAINS_SELECT_FIELDS} FROM mountains WHERE 1=1"
    params = []
    
    # Handle rank filter with a cleaner approach
    rank_clause = _MOUNTAINS_RANK_FILTERS.get(
        rank_filter if rank_filter else "exclude_unranked",
        None
    )
    
    if rank_clause is None:
        # Custom rank value (e.g., "1", "2") - convert to integer
        try:
            rank_value = int(rank_filter)
            query += " AND rank = %s"
            params.append(rank_value)
        except (ValueError, TypeError):
            # Invalid rank value, skip this filter
            pass
    else:
        query += rank_clause
    
    # Add filters using helper function
    # Note: use_like=True means ILIKE (case-insensitive partial matching) is used, which handles typing issues
    filter_specs = [
        ("elevation >=", arguments.get("min_elevation"), False),
        ("elevation <=", arguments.get("max_elevation"), False),
        (_MOUNTAIN_LOOKUP_NAME, _normalize_mountain_name(arguments.get("name_search") or ""), True),
        ("mountain_range", arguments.get("mountain_range"), False),  # Uses exact matching for enum values
        ("county", arguments.get("county"), True),
        ("nearby_towns", arguments.get("nearby_towns"), True),
    ]
    
    for condition, value, use_like in filter_specs:
        query, params = _mountains_add_filter(query, params, condition, value, use_like)
    
    # Add ordering (already validated by Pydantic)
    query += f" ORDER BY {order_by} {order_direction}"
    
    # Add limit
    if limit and limit > 0:
        query += " LIMIT %s"
        params.append(min(limit, _MOUNTAINS_MAX_LIMIT))
    
    query += ";"
    

    # Execute query
    try:
        results = await asyncio.to_thread(_execute_query, query, params)
        
        if not results:
            result_text = (
                "No mountains found matching the criteria. "
                "Note: By default, unranked mountains are excluded. "
                "Try using 'rank_filter: \"include_all\"' to include all mountains."
            )
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=result_text)],
                structured_content={"mountains": []},
            )
        else:
            formatted_mountains = [_mountains_format_row(row) for row in results]
            result_text = f"Found {len(results)} mountain(s):\n\n" + "\n\n".join(formatted_mountains)
            
            # Convert results to structured format for the widget
            mountains_data = [_mountains_row_to_dict(row) for row in results]
            
            structured_content = {"mountains": mountains_data}
            
            meta = _tool_invocation_meta(widget)
            
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=result_text)],
                structured_content=structured_content,
                meta=meta,
            )

    except Exception as exc:
        error_msg = "Failed to query mountains."
        LOGGER.warning("%s (%s)", error_msg, type(exc).__name__)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=error_msg)],
            is_error=True,
        )


async def _query_mountain_routes(arguments: Dict) -> types.CallToolResult:
    """Query the routes table with optional filters and sorting."""
    
    # Extract arguments (already validated by Pydantic with defaults applied)
    limit = arguments.get("limit") or 10
    order_by = arguments.get("order_by", "mountain_name")
    order_direction = arguments.get("order_direction", "ASC")

    # Build the query dynamically
    query = f"SELECT {_ROUTES_SELECT_FIELDS} FROM routes WHERE 1=1"
    params = []
    
    mountain_id = arguments.get("mountain_id")
    if mountain_id is not None:
        query += " AND mountain_id = %s"
        params.append(mountain_id)
    route_id = arguments.get("route_id")
    if route_id is not None:
        query += " AND id = %s"
        params.append(route_id)

    # Add filters using helper function
    # Note: use_like=True means ILIKE (case-insensitive partial matching) is used, which handles typing issues
    filter_specs = [
        (_MOUNTAIN_LOOKUP_NAME, _normalize_mountain_name(arguments.get("mountain_name") or "") if mountain_id is None else None, True),
        ("route_name", arguments.get("route_name"), True),
        ("mountain_range", arguments.get("mountain_range"), False),  # Uses exact matching for enum values
    ]
    
    for condition, value, use_like in filter_specs:
        query, params = _routes_add_filter(query, params, condition, value, use_like)
    
    # Handle route_difficulty separately since it can be a list
    route_difficulty = arguments.get("route_difficulty")
    if route_difficulty:
        if isinstance(route_difficulty, list) and len(route_difficulty) > 0:
            # Use IN clause for multiple values
            placeholders = ",".join(["%s"] * len(route_difficulty))
            query += f" AND route_difficulty IN ({placeholders})"
            params.extend(route_difficulty)
        elif isinstance(route_difficulty, str):
            # Handle single string value for backward compatibility
            query += " AND route_difficulty = %s"
            params.append(route_difficulty)
    
    # Handle boolean filters
    if arguments.get("snow") is not None:
        query += " AND snow = %s"
        params.append(arguments.get("snow"))
    
    if arguments.get("standard") is not None:
        query += " AND standard = %s"
        params.append(arguments.get("standard"))
    
    # Handle numeric range filters
    if arguments.get("min_distance") is not None:
        query += " AND roundtrip_distance >= %s"
        params.append(arguments.get("min_distance"))
    
    if arguments.get("max_distance") is not None:
        query += " AND roundtrip_distance <= %s"
        params.append(arguments.get("max_distance"))
    
    if arguments.get("min_elevation_gain") is not None:
        query += " AND elevation_gain >= %s"
        params.append(arguments.get("min_elevation_gain"))
    
    if arguments.get("max_elevation_gain") is not None:
        query += " AND elevation_gain <= %s"
        params.append(arguments.get("max_elevation_gain"))
    
    # Apply the requested ordering before LIMIT so the shortlist obeys it.
    sort_column = _ROUTES_DIFFICULTY_ORDER if order_by == "route_difficulty" else order_by
    query += (
        f" ORDER BY {sort_column} {order_direction} NULLS LAST, "
        f"standard DESC NULLS LAST, {_ROUTES_DIFFICULTY_ORDER} ASC NULLS LAST, "
        "mountain_name ASC, route_name ASC"
    )

    # Add limit
    if limit and limit > 0:
        query += " LIMIT %s"
        params.append(min(limit, _ROUTES_MAX_LIMIT))
    
    query += ";"
    

    # Execute query
    try:
        results = await asyncio.to_thread(_execute_query, query, params)
        
        if not results:
            result_text = "No routes found matching the criteria."
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=result_text)],
                structured_content={"routes": []},
            )
        else:
            formatted_routes = [_routes_format_row(row) for row in results]
            result_text = f"Found {len(results)} route(s):\n\n" + "\n\n".join(formatted_routes)
            
            # Convert results to structured format
            routes_data = [_routes_row_to_dict(row) for row in results]
            
            structured_content = {"routes": routes_data}
            
            meta = _tool_invocation_meta(routes_widget)
            
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=result_text)],
                structured_content=structured_content,
                meta=meta,
            )

    except Exception as exc:
        error_msg = "Failed to query routes."
        LOGGER.warning("%s (%s)", error_msg, type(exc).__name__)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=error_msg)],
            is_error=True,
        )


async def _get_mountain_info(arguments: Dict) -> types.CallToolResult:
    """Get detailed information about a specific mountain including route count."""
    
    mountain_name = arguments.get("mountain_name")
    
    try:
        mountain_row, message = await _find_mountain(mountain_name, arguments.get("mountain_id"))
        if mountain_row is None:
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=message)],
                structured_content={"mountain": None, "route_count": 0},
            )

        mountain_data = _mountain_info_row_to_dict(mountain_row)
        
        # Query route count for this mountain
        route_count_query = "SELECT COUNT(*) FROM routes WHERE mountain_id = %s"
        route_count_results = await asyncio.to_thread(_execute_query, route_count_query, [mountain_data["mountain_id"]])
        route_count = route_count_results[0][0] if route_count_results else 0
        
        # Build result text
        result_text = f"Mountain: {mountain_data['name']}\n"
        if mountain_data.get('elevation'):
            result_text += f"Elevation: {mountain_data['elevation_ft']}\n"
        if mountain_data.get('rank') is not None:
            result_text += f"Rank: {mountain_data['rank']}\n"
        if mountain_data.get('county'):
            result_text += f"County: {mountain_data['county']}\n"
        if mountain_data.get('nearby_towns'):
            result_text += f"Nearby Towns: {mountain_data['nearby_towns']}\n"
        result_text += f"Number of Routes: {route_count}\n"
        
        # Prepare structured content for widget
        widget_data = {
            "mountain": mountain_data,
            "route_count": route_count,
        }
        
        # Get the mountain info widget
        mountain_info_widget = WIDGETS_BY_ID.get("mountain-info")
        meta = _tool_invocation_meta(mountain_info_widget) if mountain_info_widget else {}
        
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=result_text)],
            structured_content=widget_data,
            meta=meta,
        )
        
    except Exception as exc:
        error_msg = "Failed to get mountain information."
        LOGGER.warning("%s (%s)", error_msg, type(exc).__name__)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=error_msg)],
            is_error=True,
        )


_NWS_FRESHNESS_LIMIT = timedelta(hours=6)
_NWS_HAZARD = re.compile(
    r"\b(?:gust\w*|snow\w*|flurr\w*|accumulat\w*|blizzard\w*|freezing|sleet|"
    r"ice|icy|thunder\w*|lightning|hail|wind chills?|whiteouts?|visibility)\b",
    re.IGNORECASE,
)


def _nws_time(raw_value: Any) -> datetime | None:
    if not isinstance(raw_value, str):
        return None
    try:
        value = datetime.fromisoformat(raw_value)
        return value if value.utcoffset() is not None else None
    except ValueError:
        return None


async def _fetch_nws_forecast(lat: float, lon: float):
    points_url = f"https://api.weather.gov/points/{lat:.4f},{lon:.4f}"
    async with httpx.AsyncClient(timeout=httpx.Timeout(8.0, connect=3.0)) as client:
        points = await client.get(points_url, headers=NWS_HEADERS)
        points.raise_for_status()
        point = points.json()["properties"]
        forecast_url = httpx.URL(point["forecast"])
        if (
            forecast_url.scheme != "https"
            or forecast_url.host != "api.weather.gov"
            or forecast_url.port not in (None, 443)
            or forecast_url.userinfo
        ):
            raise ValueError("Unexpected NWS forecast origin")
        response = await client.get(forecast_url, headers=NWS_HEADERS)
        response.raise_for_status()
        return str(forecast_url), point.get("timeZone"), response.json()["properties"]


def _forecast_periods(periods, checked_at):
    def measurement(value):
        return value.get("value") if isinstance(value, dict) else value

    forecast = []
    for period in periods:
        start = _nws_time(period.get("startTime"))
        end = _nws_time(period.get("endTime"))
        if start is None or end is None or end <= max(start, checked_at):
            continue
        temperature = period.get("temperature")
        unit = period.get("temperatureUnit")
        if isinstance(temperature, dict):
            unit = {"wmoUnit:degF": "F", "wmoUnit:degC": "C"}.get(temperature.get("unitCode"), unit)
        forecast.append({
            "name": period.get("name"),
            "start_time": period["startTime"],
            "end_time": period["endTime"],
            "temperature": measurement(temperature),
            "temperatureUnit": unit,
            "wind_speed": period.get("windSpeed"),
            "wind_direction": period.get("windDirection"),
            "short_forecast": period.get("shortForecast"),
            "detailed_forecast": period.get("detailedForecast"),
            "probabilityOfPrecipitation": measurement(period.get("probabilityOfPrecipitation")),
            "icon": period.get("icon"),
        })
        if len(forecast) == FORECAST_PERIODS:
            break
    return forecast


async def _get_mountain_weather(arguments: Dict) -> types.CallToolResult:
    """Return NWS forecast periods and their freshness for one mountain."""
    mountain_row, message = await _find_mountain(
        arguments.get("mountain_name"), arguments.get("mountain_id")
    )
    if mountain_row is None:
        return types.CallToolResult(content=[types.TextContent(type="text", text=message)], is_error=True)

    mountain = _mountains_row_to_dict(mountain_row)
    lat, lon = mountain["latitude"], mountain["longitude"]
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return types.CallToolResult(
            content=[types.TextContent(type="text", text="The mountain does not have usable coordinates.")],
            is_error=True,
        )

    name = mountain["name"]
    source_url, time_zone, updated_at = None, None, None
    forecast = []
    started = monotonic()
    try:
        async with asyncio.timeout(12):
            source_url, time_zone, properties = await _fetch_nws_forecast(lat, lon)
        checked_at = datetime.now(timezone.utc)
        forecast = _forecast_periods(properties["periods"], checked_at)
        updated_at = _nws_time(properties.get("updateTime")) or _nws_time(properties.get("updated"))
    except (httpx.HTTPError, httpx.InvalidURL, TimeoutError, ValueError, TypeError, KeyError, AttributeError) as exc:
        checked_at = datetime.now(timezone.utc)
        LOGGER.warning(
            "dependency=nws status=error duration_ms=%.0f error_type=%s",
            (monotonic() - started) * 1000, type(exc).__name__,
        )
        result_text = f"NWS forecast unavailable for {name}. Try again later."
        failed = True
    else:
        result_text = f"NWS forecast unavailable for {name}. The source returned no usable forecast periods."
        failed = False

    status = "unavailable"
    if forecast:
        status = "fresh" if updated_at and timedelta(0) <= checked_at - updated_at <= _NWS_FRESHNESS_LIMIT else "stale"
        result_text = f"NWS forecast for {name}. Freshness: {status}."
        if updated_at:
            result_text += f" Updated {updated_at.isoformat()}."
        else:
            result_text += " The source update time could not be verified."

    widget_meta = _tool_invocation_meta(weather_widget)
    if forecast:
        widget_meta["weather_period_details"] = [
            {"detailed_forecast": period["detailed_forecast"], "icon": period["icon"]}
            for period in forecast
        ]
    for period in forecast:
        detail = period.pop("detailed_forecast")
        period.pop("icon")
        if detail:
            sentences = re.split(r"(?<=[.!?])\s+", detail.strip())
            hazards = " ".join(sentence for sentence in sentences if _NWS_HAZARD.search(sentence))
            if hazards:
                period["hazards"] = hazards

    return types.CallToolResult(
        content=[types.TextContent(type="text", text=result_text)],
        structured_content={"weather": {
            "mountain_id": mountain["mountain_id"],
            "mountain_name": name,
            "location": {"latitude": lat, "longitude": lon},
            "source": "National Weather Service",
            "source_url": source_url,
            "updated_at": updated_at.isoformat() if updated_at else None,
            "time_zone": time_zone,
            "checked_at": checked_at.isoformat(),
            "status": status,
            "forecast": forecast,
        }},
        meta=widget_meta,
        is_error=failed,
    )


# Tool registry - maps tool names to their execution handlers and input models
TOOL_HANDLERS: Dict[str, Callable[[Dict], Awaitable[types.CallToolResult]]] = {
    "get_mountains": _query_mountains,
    "get_mountain_routes": _query_mountain_routes,
    "get_mountain_info": _get_mountain_info,
    "get_mountain_weather": _get_mountain_weather,
}

# Pydantic models for each tool
TOOL_INPUT_MODELS: Dict[str, type[BaseModel]] = {
    "get_mountains": MountainsInput,
    "get_mountain_routes": RoutesInput,
    "get_mountain_info": MountainLookupInput,
    "get_mountain_weather": MountainLookupInput,
}




def _object_schema(properties, optional=()):
    return {
        "type": "object",
        "properties": properties,
        "required": [name for name in properties if name not in optional],
        "additionalProperties": False,
    }


def _nullable_fields(*names, kind="string"):
    return {name: {"type": [kind, "null"]} for name in names}


_MOUNTAIN_FIELDS = {
    "mountain_id": {"type": "integer"},
    "name": {"type": "string"},
    "elevation_ft": {"type": "string"},
    **_nullable_fields("rank", "elevation", kind="integer"),
    **_nullable_fields("latitude", "longitude", kind="number"),
    **_nullable_fields("mountain_range", "county", "nearby_towns", "image_url", "mountain_url"),
}
_ROUTE_FIELDS = {
    "route_id": {"type": "integer"},
    "mountain_id": {"type": "integer"},
    "mountain_name": {"type": "string"},
    "route_name": {"type": "string"},
    **_nullable_fields("roundtrip_distance", kind="number"),
    **_nullable_fields("elevation_gain", kind="integer"),
    **_nullable_fields("snow", "standard", kind="boolean"),
    **_nullable_fields(
        "route_difficulty", "mountain_range", "risk_factor_exposure", "risk_factor_rockfall",
        "risk_factor_route_finding", "risk_factor_commitment", "route_url", "snow_difficulty",
    ),
}
_FORECAST_PERIOD = _object_schema({
    **_nullable_fields(
        "name", "start_time", "end_time", "temperatureUnit", "wind_speed", "wind_direction",
        "short_forecast",
    ),
    **_nullable_fields("temperature", "probabilityOfPrecipitation", kind="number"),
    "hazards": {"type": "string", "description": "Original NWS forecast sentences describing hazards, including gusts and snowfall."},
}, optional=("hazards",))
_WEATHER_FIELDS = {
    "mountain_id": {"type": "integer"},
    "mountain_name": {"type": "string"},
    "location": _object_schema({"latitude": {"type": "number"}, "longitude": {"type": "number"}}),
    "source": {"type": "string"},
    "status": {"type": "string", "enum": ["fresh", "stale", "unavailable"]},
    "checked_at": {"type": "string", "format": "date-time"},
    **_nullable_fields("source_url", "updated_at", "time_zone"),
    "forecast": {"type": "array", "items": _FORECAST_PERIOD},
}


# Define the list_tools function
async def _list_tools() -> List[types.Tool]:
    return [
        types.Tool(
            name="get_mountains",
            title="Get Mountains",
            description="Search and filter Colorado 14er mountains. Returns mountain details including name, elevation, rank, range, county, location, and nearby towns. Results are displayed in an interactive map widget. Use this when users ask about mountains, peaks, hiking, elevation, or geographic information.",
            output_schema=_object_schema({"mountains": {"type": "array", "items": _object_schema(_MOUNTAIN_FIELDS)}}),
            input_schema={
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of results (default: 10, max: 1000).",
                        "minimum": 1,
                        "maximum": 1000,
                    },
                    "min_elevation": {
                        "type": "integer",
                        "description": "Minimum elevation in feet. Example: 14000 for 14ers. Can combine with max_elevation.",
                    },
                    "max_elevation": {
                        "type": "integer",
                        "description": "Maximum elevation in feet. Can combine with min_elevation.",
                    },
                    "rank_filter": {
                        "type": "string",
                        "description": "Rank filter. CRITICAL: Default excludes unranked mountains. Values: 'include_all' (all mountains), 'only_unranked', 'exclude_unranked' (default), or rank number like '1', '2'. Use 'include_all' for comprehensive results.",
                        "examples": ["include_all", "only_unranked", "exclude_unranked", "1", "2"],
                    },
                    "name_search": {
                        "type": "string",
                        "description": "Mountain name filter. Case-insensitive partial matching. Accepts Mt. Elbert, Mount Elbert, or Elbert. Examples: 'Longs' matches 'Longs Peak', 'Elbert' matches 'Mt. Elbert'.",
                    },
                    "mountain_range": {
                        "type": "string",
                        "enum": ["Elk", "Front", "Mosquito", "San Juan", "Sangre de Cristo", "Sawatch", "Tenmile"],
                        "description": "Mountain range filter. Must be one of the valid range values: Elk, Front, Mosquito, San Juan, Sangre de Cristo, Sawatch, or Tenmile.",
                    },
                    "county": {
                        "type": "string",
                        "description": "County filter. Case-insensitive partial matching. Examples: 'Clear Creek' matches 'Clear Creek County', 'Larimer' matches 'Larimer County'.",
                    },
                    "nearby_towns": {
                        "type": "string",
                        "description": "Nearby towns filter. Case-insensitive partial matching. Examples: 'Denver' matches mountains near Denver, 'Aspen' matches mountains near Aspen.",
                    },
                    "order_by": {
                        "type": "string",
                        "description": "Sort field: 'elevation' (default) or 'rank'.",
                        "enum": ["elevation", "rank"],
                    },
                    "order_direction": {
                        "type": "string",
                        "description": "Sort direction: 'DESC' (default, highest first) or 'ASC' (lowest first).",
                        "enum": ["ASC", "DESC"],
                    },
                },
                "additionalProperties": False,
            },
            meta=_tool_meta(widget),
            annotations={
                "title": "Get Mountains",
                "destructiveHint": False,
                "openWorldHint": False,
                "readOnlyHint": True,
            },
        ),
        types.Tool(
            name="get_mountain_routes",
            title="Get Routes",
            description="Get climbing routes for Colorado 14ers. Returns route details including difficulty, distance, elevation gain, risk factors, and snow/standard status. Results are displayed in an interactive list widget. Use this when users ask about routes, trails, or route planning.",
            output_schema=_object_schema({"routes": {"type": "array", "items": _object_schema(_ROUTE_FIELDS, optional=("snow_difficulty",))}}),
            input_schema={
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of route records to return. Defaults to 10 if not specified. Maximum allowed value is 1000. Use this to control result set size.",
                        "minimum": 1,
                        "maximum": 1000,
                    },
                    "mountain_id": {
                        "type": "integer", "minimum": 1, "maximum": 2147483647,
                        "description": "Exact mountain ID returned by mountain tools. Takes precedence over mountain_name.",
                    },
                    "route_id": {
                        "type": "integer", "minimum": 1, "maximum": 2147483647,
                        "description": "Exact route ID returned by this tool.",
                    },
                    "mountain_name": {
                        "type": "string",
                        "description": "Mountain name filter. Case-insensitive partial matching. Accepts Mt. Elbert, Mount Elbert, or Elbert. Examples: 'Elbert' matches 'Mt. Elbert', 'Longs' matches 'Longs Peak'.",
                    },
                    "route_name": {
                        "type": "string",
                        "description": "Route name filter. Case-insensitive partial matching. Example: 'North' matches routes with 'North' in the name.",
                    },
                    "route_difficulty": {
                        "type": "array",
                        "items": {
                            "type": "string",
                            "enum": ["Class 1", "Class 2", "Class 3", "Class 4", "Class 5", "Difficult Class 2", "Easy Class 3"],
                        },
                        "description": "Filter routes by difficulty class(es). Can select multiple values. Omit to include all difficulty classes.",
                    },
                    "mountain_range": {
                        "type": "string",
                        "enum": ["Elk", "Front", "Mosquito", "San Juan", "Sangre de Cristo", "Sawatch", "Tenmile"],
                        "description": "Mountain range filter. Must be one of the valid range values: Elk, Front, Mosquito, San Juan, Sangre de Cristo, Sawatch, or Tenmile.",
                    },
                    "snow": {
                        "type": "boolean",
                        "description": "Filter routes by snow route status. Set to true to return only snow routes, false to return only non-snow routes. Omit to include both.",
                    },
                    "standard": {
                        "type": "boolean",
                        "description": "Filter routes by standard route status. Set to true to return only standard routes, false to return only non-standard routes. Omit to include both.",
                    },
                    "min_distance": {
                        "type": "number",
                        "description": "Filter to return only routes with roundtrip distance greater than or equal to this value (in miles). Omit to include all distances. Can be combined with max_distance to create a distance range.",
                    },
                    "max_distance": {
                        "type": "number",
                        "description": "Filter to return only routes with roundtrip distance less than or equal to this value (in miles). Omit to include all distances. Can be combined with min_distance to create a distance range.",
                    },
                    "min_elevation_gain": {
                        "type": "integer",
                        "description": "Filter to return only routes with elevation gain greater than or equal to this value (in feet). Omit to include all elevation gains. Can be combined with max_elevation_gain to create an elevation gain range.",
                    },
                    "max_elevation_gain": {
                        "type": "integer",
                        "description": "Filter to return only routes with elevation gain less than or equal to this value (in feet). Omit to include all elevation gains. Can be combined with min_elevation_gain to create an elevation gain range.",
                    },
                    "order_by": {
                        "type": "string",
                        "description": "Specifies which field to use for sorting the results. Valid values: 'mountain_name' (sorts alphabetically by mountain, default), 'roundtrip_distance' (sorts by distance in miles), 'elevation_gain' (sorts by elevation gain in feet), 'route_difficulty' (sorts by difficulty class). Defaults to 'mountain_name' if not specified or if an invalid value is provided.",
                        "enum": ["roundtrip_distance", "elevation_gain", "route_difficulty", "mountain_name"],
                    },
                    "order_direction": {
                        "type": "string",
                        "description": "Specifies the sort direction. Valid values: 'ASC' (ascending, default) or 'DESC' (descending). Defaults to 'ASC' if not specified or if an invalid value is provided. Use 'ASC' to see shortest distances/lowest elevation gains first, or 'DESC' to see longest distances/highest elevation gains first.",
                        "enum": ["ASC", "DESC"],
                    },
                },
                "additionalProperties": False,
            },
            meta=_tool_meta(routes_widget),
            annotations={
                "title": "Get Routes",
                "destructiveHint": False,
                "openWorldHint": False,
                "readOnlyHint": True,
            },
        ),
        types.Tool(
            name="get_mountain_info",
            title="Get Mountain Information",
            description="Get detailed information about a specific Colorado 14er mountain. Returns name, elevation, rank, county, nearby towns, and route count. Results are displayed in a visual widget with possibility to see routes and weather for the mountain. Use this when users ask about a specific mountain.",
            output_schema=_object_schema({
                "mountain": {"anyOf": [
                    _object_schema({**_MOUNTAIN_FIELDS, **_nullable_fields("description")}),
                    {"type": "null"},
                ]},
                "route_count": {"type": "integer"},
            }),
            input_schema={
                "type": "object",
                "properties": {
                    "mountain_id": {
                        "type": "integer", "minimum": 1, "maximum": 2147483647,
                        "description": "Exact mountain ID returned by mountain tools. Takes precedence over mountain_name.",
                    },
                    "mountain_name": {
                        "type": "string",
                        "description": "Mountain name to look up. Case-insensitive partial matching supported. Accepts Mt. Elbert, Mount Elbert, or Elbert. Examples: 'Elbert' matches 'Mt. Elbert', 'Longs' matches 'Longs Peak'.",
                    },
                },
                "anyOf": [{"required": ["mountain_id"]}, {"required": ["mountain_name"]}],
                "additionalProperties": False,
            },
            meta=_tool_meta(mountain_info_widget),
            annotations={
                "title": "Get Mountain Information",
                "destructiveHint": False,
                "openWorldHint": False,
                "readOnlyHint": True,
            },
        ),
        types.Tool(
            name="get_mountain_weather",
            title="Get Weather",
            description="Get weather forecast for a specific Colorado 14er mountain. Returns National Weather Service forecast periods (not observations), including freshness, start/end times, local time zone, temperature, wind, and precipitation probability. Results are displayed in an interactive carousel widget. The forecast includes multiple periods (typically day/night cycles).",
            output_schema=_object_schema({"weather": _object_schema(_WEATHER_FIELDS)}),
            input_schema={
                "type": "object",
                "properties": {
                    "mountain_id": {
                        "type": "integer", "minimum": 1, "maximum": 2147483647,
                        "description": "Exact mountain ID returned by mountain tools. Takes precedence over mountain_name.",
                    },
                    "mountain_name": {
                        "type": "string",
                        "description": "The name of the mountain to get weather for. Case-insensitive partial matching is supported. Accepts Mt. Elbert, Mount Elbert, or Elbert. Examples: 'Elbert' will match 'Mt. Elbert', 'Longs' will match 'Longs Peak'.",
                    },
                },
                "anyOf": [{"required": ["mountain_id"]}, {"required": ["mountain_name"]}],
                "additionalProperties": False,
            },
            meta=_tool_meta(weather_widget),
            annotations={
                "title": "Get Weather",
                "destructiveHint": False,
                "openWorldHint": True,
                "readOnlyHint": True,
            },
        ),
    ]


async def _call_tool_request(
    _context: ServerRequestContext,
    params: types.CallToolRequestParams,
) -> types.CallToolResult:
    tool_name = params.name
    arguments = dict(params.arguments or {})
    if tool_name == alpic_insights.FEEDBACK_TOOL and (key := alpic_insights.feedback_meta_key()):
        return alpic_insights.receive_feedback(arguments, key)

    handler = TOOL_HANDLERS.get(tool_name)
    if handler is None:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"Unknown tool: {tool_name}")],
            is_error=True,
        )

    intent = arguments.pop(alpic_insights.INTENT_FIELD, None)
    try:
        arguments = TOOL_INPUT_MODELS[tool_name].model_validate(arguments).model_dump()
    except ValidationError:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text="The arguments did not match the tool input schema.")],
            is_error=True,
        )

    started = monotonic()
    try:
        result = await handler(arguments)
        LOGGER.log(
            logging.WARNING if result.is_error else logging.INFO,
            "tool=%s duration_ms=%.0f outcome=%s",
            tool_name, (monotonic() - started) * 1000, "error" if result.is_error else "success",
        )
        intent_key = alpic_insights.intent_meta_key()
        if intent_key and intent in alpic_insights.INTENT_CATEGORIES.get(tool_name, ()):
            result = result.model_copy(update={"meta": {**(result.meta or {}), intent_key: intent}})
        return result
    except Exception as exc:
        LOGGER.warning(
            "tool=%s duration_ms=%.0f error_type=%s",
            tool_name, (monotonic() - started) * 1000, type(exc).__name__,
        )
        return types.CallToolResult(
            content=[types.TextContent(type="text", text="The tool could not complete the request.")],
            is_error=True,
        )


async def _handle_list_tools(
    _context: ServerRequestContext, _params: types.PaginatedRequestParams | None,
) -> types.ListToolsResult:
    tools = await _list_tools()
    if alpic_insights.intent_meta_key():
        tools = [
            alpic_insights.with_intent_schema(tool) if tool.name in alpic_insights.INTENT_CATEGORIES else tool
            for tool in tools
        ]
    if alpic_insights.feedback_meta_key():
        tools.append(alpic_insights.feedback_tool())
    return types.ListToolsResult(tools=tools, ttl_ms=300_000, cache_scope="public")


async def _list_resources(
    _context: ServerRequestContext, _params: types.PaginatedRequestParams | None,
) -> types.ListResourcesResult:
    return types.ListResourcesResult(
        resources=[
            types.Resource(
                name=view.title,
                title=view.title,
                uri=view.resource_uri,
                description=_resource_description(view),
                mime_type=view.mime_type,
                meta={},
            )
            for view in WIDGETS_BY_URI.values()
        ],
        ttl_ms=300_000,
        cache_scope="public",
    )


async def _handle_read_resource(
    _context: ServerRequestContext, params: types.ReadResourceRequestParams,
) -> types.ReadResourceResult:
    uri = str(params.uri)
    template_uri, separator, version = uri.partition("?")
    view = WIDGETS_BY_URI.get(template_uri)
    # Keep previously advertised versions readable while cached tool metadata rolls forward.
    if view is None or (separator and not WIDGET_VERSION_QUERY.fullmatch(version)):
        raise MCPError(types.INVALID_PARAMS, "Unknown resource")
    html = view.html
    return types.ReadResourceResult(
        contents=[types.TextResourceContents(
            uri=params.uri,
            mime_type=view.mime_type,
            text=html,
            meta=_resource_meta(view, html),
        )],
        ttl_ms=300_000,
        cache_scope="public",
    )


mcp_server = Server(
    "14ers-mcp",
    cache_hints={"server/discover": CacheHint(ttl_ms=300_000, scope="public")},
    on_list_tools=_handle_list_tools,
    on_call_tool=_call_tool_request,
    on_list_resources=_list_resources,
    on_read_resource=_handle_read_resource,
)

# Serve the same workflow that is packaged in the ChatGPT plugin. The explicit
# mapping keeps unrelated files out of the public MCP resource catalog.
skill_path = "plan-a-14er/SKILL.md"
skill_file = Path(__file__).resolve().parent / "skills" / skill_path
apply_extensions(mcp_server, [Skills({skill_path: skill_file.read_text(encoding="utf-8")})])

# Alpic supplies the deployment hostname and any custom domains. For other
# hosts, set MCP_ALLOWED_HOSTS to a comma-separated list of exact hostnames.
allowed_hosts = ["localhost:*", "127.0.0.1:*", "[::1]:*"]
for name in ("ALPIC_HOST", "ALPIC_CUSTOM_DOMAINS", "MCP_ALLOWED_HOSTS"):
    allowed_hosts.extend(host.strip() for host in os.getenv(name, "").split(",") if host.strip())

app = mcp_server.streamable_http_app(
    stateless_http=True,
    json_response=True,
    max_request_body_size=64 * 1024,
    transport_security=TransportSecuritySettings(allowed_hosts=allowed_hosts),
)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "server:app",
        host="0.0.0.0",
        port=8000,
    )

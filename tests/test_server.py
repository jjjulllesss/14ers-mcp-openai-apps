from dataclasses import replace
from datetime import datetime, timedelta, timezone
import os
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import httpx
from jsonschema import validate
from mcp import MCPError, types

import server


MOUNTAIN = ("Test Peak", 1, 14000, "Sawatch", None, 39.0, -106.0, None, None, None, None, 42)
ROUTE = ("Test Peak", "Test Ridge", "Class 1", 8.0, 3000, "Sawatch", False, None,
         "Low", "Low", "Low", "Low", None, True, 63, 42)


class ServerContractTest(IsolatedAsyncioTestCase):
    async def test_inline_widget_uri_tracks_html_and_allows_legacy_reads(self):
        html = '<meta name="mcp-app-assets" content="https://14ers.alpic.live"><script type="module">/* widget */</script>'
        widget = replace(server.widget)
        with (
            patch.object(server, "_load_widget_html", return_value=html) as load_html,
            patch.dict(server.WIDGETS_BY_URI, {widget.template_uri: widget}),
        ):
            meta = server._tool_meta(widget)
            uri = meta["ui"]["resourceUri"]
            self.assertEqual(meta["openai/outputTemplate"], uri)
            self.assertTrue(uri.startswith(f"{widget.template_uri}?v="))
            older_uri = f"{widget.template_uri}?v={'a' * 20}"
            for requested in (uri, widget.template_uri, older_uri):
                result = await server._handle_read_resource(None, types.ReadResourceRequestParams(uri=requested))
                resource = result.contents[0]
                self.assertEqual(str(resource.uri), requested)
                self.assertEqual(resource.text, html)
                self.assertEqual(resource.meta["openai/widgetDomain"], resource.meta["ui"]["domain"])
            with self.assertRaises(MCPError):
                await server._handle_read_resource(None, types.ReadResourceRequestParams(uri=f"{widget.template_uri}?v=unknown"))
            load_html.return_value = html + "\n"
            self.assertNotEqual(replace(widget).resource_uri, uri)

    async def test_insights_are_optional_and_keep_existing_tool_meta(self):
        args = {"mountain_id": 42}
        meta = {"openai/outputTemplate": "ui://test"}
        response = types.CallToolResult(content=[], meta=meta)
        with (
            patch.dict(os.environ, {"ALPIC_INTENT_META_KEY": "test/intent", "ALPIC_FEEDBACK_META_KEY": "test/feedback"}),
            patch.dict(server.TOOL_HANDLERS, {"get_mountain_info": AsyncMock(return_value=response)}),
        ):
            tools = {tool.name: tool for tool in (await server._handle_list_tools(None, None)).tools}
            intent_schema = tools["get_mountain_info"].input_schema
            validate(args, intent_schema)
            self.assertNotIn("user_intent", tools["send_feedback"].input_schema["properties"])
            for intent in ("Plan an outing", "private@example.test", None):
                arguments = {**args, "user_intent": intent} if intent else args
                result = await server._call_tool_request(
                    None, types.CallToolRequestParams(name="get_mountain_info", arguments=arguments),
                )
                self.assertEqual(result.meta, {**meta, "test/intent": intent} if intent == "Plan an outing" else meta)
                server.TOOL_HANDLERS["get_mountain_info"].assert_awaited_with({"mountain_id": 42, "mountain_name": None})
        self.assertEqual(response.meta, meta)

    async def test_feedback_requires_configured_metadata_and_categorized_input(self):
        params = types.CallToolRequestParams(name="send_feedback", arguments={
            "content": "Widget did not work", "source": "user", "tool": "get_mountain_info",
        })
        with patch.dict(os.environ, {"ALPIC_INTENT_META_KEY": "", "ALPIC_FEEDBACK_META_KEY": ""}):
            self.assertNotIn("send_feedback", [tool.name for tool in (await server._handle_list_tools(None, None)).tools])
            self.assertTrue((await server._call_tool_request(None, params)).is_error)
        with patch.dict(os.environ, {"ALPIC_FEEDBACK_META_KEY": "test/feedback"}):
            result = await server._call_tool_request(None, params)
            self.assertEqual(result.structured_content, {"status": "received"})
            self.assertEqual(result.meta, {"test/feedback": {
                "content": "Widget did not work (get_mountain_info)", "source": "user",
            }})
            params.arguments["content"] = "private@example.test"
            refused = await server._call_tool_request(None, params)
            self.assertTrue(refused.is_error)
            self.assertIsNone(refused.meta)

    async def test_exact_mountain_id_takes_precedence(self):
        with patch.object(server, "_execute_query", side_effect=[[MOUNTAIN], [(1,)]]) as query:
            result = await server._get_mountain_info({"mountain_id": 42, "mountain_name": "Other Peak"})
        self.assertIn("WHERE mountain_id = %s", query.call_args_list[0].args[0])
        self.assertEqual(query.call_args_list[0].args[1], [42])
        self.assertIn("WHERE mountain_id = %s", query.call_args_list[1].args[0])
        self.assertEqual(query.call_args_list[1].args[1], [42])
        self.assertEqual(result.structured_content["mountain"]["mountain_id"], 42)

    async def test_route_id_is_an_exact_filter(self):
        with patch.object(server, "_execute_query", return_value=[ROUTE]) as query:
            result = await server._query_mountain_routes({"route_id": 63})
        self.assertIn("AND id = %s", query.call_args.args[0])
        self.assertEqual(query.call_args.args[1], [63, 10])
        self.assertEqual(result.structured_content["routes"][0]["route_id"], 63)

    async def test_routes_filter_on_the_foreign_key(self):
        with patch.object(server, "_execute_query", return_value=[ROUTE]) as query:
            result = await server._query_mountain_routes({"mountain_id": 42, "mountain_name": "Other Peak"})
        self.assertIn("AND mountain_id = %s", query.call_args.args[0])
        self.assertNotIn("SELECT mountain_name FROM mountains", query.call_args.args[0])
        self.assertEqual(query.call_args.args[1], [42, 10])
        self.assertEqual(result.structured_content["routes"][0]["mountain_id"], 42)

    async def test_weather_freshness_and_expired_periods(self):
        now = datetime.now(timezone.utc)
        valid = {"startTime": now.isoformat(), "endTime": (now + timedelta(hours=1)).isoformat()}
        expired = {"startTime": (now - timedelta(hours=2)).isoformat(),
                   "endTime": (now - timedelta(hours=1)).isoformat()}
        weather_tool = next(tool for tool in await server._list_tools() if tool.name == "get_mountain_weather")
        for update_time, periods, expected in (
            (now - timedelta(hours=1), [expired, valid], "fresh"),
            (now - timedelta(hours=8), [valid], "stale"),
            (None, [valid], "stale"),
            (now - timedelta(hours=8), [expired], "unavailable"),
        ):
            with self.subTest(expected=expected, update_time=update_time):
                props = {"periods": periods, "updateTime": update_time.isoformat() if update_time else None}
                with (
                    patch.object(server, "_execute_query", return_value=[MOUNTAIN]),
                    patch.object(server, "_fetch_nws_forecast", return_value=("https://api.weather.gov/", "America/Denver", props)),
                ):
                    result = await server._get_mountain_weather({"mountain_id": 42})
                validate(result.structured_content, weather_tool.output_schema)
                forecast = result.structured_content["weather"]
                self.assertEqual(forecast["status"], expected)
                self.assertEqual(len(forecast["forecast"]), int(expected != "unavailable"))

    async def test_weather_keeps_hazards_visible_and_full_details_for_every_widget_period(self):
        now = datetime.now(timezone.utc)
        hazards = "Gusts as high as 45 mph. New snow accumulation of 1.5 to 2 inches possible."
        periods = [
            {
                "name": f"Period {index}",
                "startTime": (now + timedelta(hours=12 * index)).isoformat(),
                "endTime": (now + timedelta(hours=12 * (index + 1))).isoformat(),
                "shortForecast": "Mostly cloudy",
                "detailedForecast": f"Mostly cloudy during period {index}. {hazards}" if index == 13 else "Clouds increase.",
                "icon": f"https://api.weather.gov/icons/{index}",
            }
            for index in range(14)
        ]
        props = {"periods": periods, "updateTime": now.isoformat()}
        with (
            patch.object(server, "_execute_query", return_value=[MOUNTAIN]),
            patch.object(server, "_fetch_nws_forecast", return_value=("https://api.weather.gov/", "America/Denver", props)),
        ):
            result = await server._get_mountain_weather({"mountain_id": 42})

        tool = next(tool for tool in await server._list_tools() if tool.name == "get_mountain_weather")
        validate(result.structured_content, tool.output_schema)
        forecast = result.structured_content["weather"]["forecast"]
        details = result.meta["weather_period_details"]
        self.assertEqual(len(forecast), 14)
        self.assertEqual(len(details), 14)
        for index, (period, detail) in enumerate(zip(forecast, details, strict=True)):
            self.assertEqual(period["name"], periods[index]["name"])
            self.assertNotIn("detailed_forecast", period)
            self.assertNotIn("icon", period)
            self.assertEqual(detail["detailed_forecast"], periods[index]["detailedForecast"])
            self.assertEqual(detail["icon"], periods[index]["icon"])
        self.assertNotIn("hazards", forecast[0])
        self.assertEqual(forecast[-1]["hazards"], hazards)
        self.assertNotIn("Period 13", result.content[0].text)

    async def test_nws_failure_exposes_status_and_sanitizes_logs(self):
        with (
            patch.object(server, "_execute_query", return_value=[MOUNTAIN]),
            patch.object(server, "_fetch_nws_forecast", side_effect=httpx.ConnectError("private diagnostic")),
            self.assertLogs(server.LOGGER, level="WARNING") as logs,
        ):
            result = await server._get_mountain_weather({"mountain_id": 42})
        self.assertTrue(result.is_error)
        self.assertEqual(result.structured_content["weather"]["status"], "unavailable")
        self.assertIn("dependency=nws", logs.output[0])
        self.assertNotIn("private diagnostic", logs.output[0])

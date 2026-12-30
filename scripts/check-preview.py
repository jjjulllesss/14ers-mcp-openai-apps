"""Verify the deployed MCP protocol, widgets, and tools without dashboard access."""

import argparse
import asyncio
import base64
import hashlib
import json
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from mcp import Client
from mcp.extensions.skills.client import SkillsClientExtension
from mcp.types import Implementation


class WidgetAssets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.entries = {}
        self.inline = {}
        self.inline_tag = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script" and "src" in attrs:
            self.entries[attrs["src"]] = attrs.get("integrity")
        if tag == "link" and attrs.get("rel") == "stylesheet":
            self.entries[attrs["href"]] = attrs.get("integrity")
        if tag == "style" or (tag == "script" and attrs.get("type") == "module" and "src" not in attrs):
            self.inline_tag = tag

    def handle_data(self, data):
        if self.inline_tag:
            self.inline.setdefault(self.inline_tag, []).append(data)

    def handle_endtag(self, tag):
        if self.inline_tag == tag:
            self.inline_tag = None


class CheckReport:
    def __init__(self, as_json):
        self.as_json = as_json
        self.component = "mcp"
        self.completed = []

    def passed(self, message):
        self.completed.append(message)
        if not self.as_json:
            print(message)

    def finish(self, success):
        if self.as_json:
            print(json.dumps({
                "status": "ok" if success else "failed",
                "failed_component": None if success else self.component,
                "completed": self.completed,
            }))
        elif not success:
            print(f"Check failed in {self.component}.")


async def check(endpoint, require_alpic_assets, check_weather, protocol, alpic_openai_client, check_skills,
                check_ids, check_insights, report):
    client_info = (
        Implementation(name="openai-mcp-14ers-preview-check", version="1.0")
        if alpic_openai_client else None
    )
    async with httpx.AsyncClient(timeout=20, follow_redirects=False) as http:
        extensions = [SkillsClientExtension()] if check_skills else None
        async with Client(
            endpoint, mode=protocol, read_timeout_seconds=20, client_info=client_info, extensions=extensions
        ) as mcp:
            if alpic_openai_client and protocol == "auto":
                assert mcp.protocol_version == "2026-07-28", "Modern discovery fell back to legacy MCP."
            tools = {tool.name: tool for tool in (await mcp.list_tools()).tools}
            cases = {
                "get_mountains": ({"name_search": "Mount Elbert"}, "mountains"),
                "get_mountain_info": ({"mountain_name": "Mount Elbert"}, "mountain"),
                "get_mountain_routes": ({"mountain_name": "Mount Elbert"}, "routes"),
                "get_mountain_weather": ({"mountain_name": "Mount Elbert"}, "weather"),
            }
            feedback = tools.pop("send_feedback", None)
            assert tools.keys() == cases.keys(), "Unexpected MCP tools."
            if check_insights:
                report.component = "insights"
                assert feedback and feedback.annotations.read_only_hint is False, "Feedback tool not advertised."
                assert "user_intent" not in feedback.input_schema["properties"], "Feedback requests an intent."
                for tool in tools.values():
                    schema = tool.input_schema
                    assert schema["properties"]["user_intent"]["enum"], "Missing intent categories."
                    assert "user_intent" not in schema.get("required", []), "Intent must be optional."
                report.passed("Alpic Insights tool schemas: verified.")
            for name, tool in tools.items():
                report.component = f"assets:{name}"
                assert tool.output_schema, f"{name} has no output schema."
                widget = (await mcp.read_resource(tool.meta["ui"]["resourceUri"])).contents[0]
                assert widget.mime_type == "text/html;profile=mcp-app", name
                parser = WidgetAssets()
                parser.feed(widget.text)
                if parser.inline:
                    assert not parser.entries, f"{name} has external bootstrap assets."
                    assert parser.inline.keys() == {"script", "style"}, f"{name} missing inline JS/CSS."
                    assert all("".join(parts).strip() for parts in parser.inline.values()), name
                    digest = hashlib.sha256(widget.text.encode("utf-8")).hexdigest()[:20]
                    assert str(widget.uri).endswith(f"?v={digest}"), f"{name} stale widget URI."
                    assert tool.meta["openai/outputTemplate"] == str(widget.uri), name
                else:
                    assert len(parser.entries) == 2, f"{name} missing JS/CSS."
                for url, integrity in parser.entries.items():
                    asset_url = urlsplit(url)
                    assert asset_url.scheme == "https" and not asset_url.username, name
                    allowed_hosts = {urlsplit(endpoint).netloc, "kxvaohpqmhdtptwnaoyb.supabase.co"}
                    assert asset_url.netloc in allowed_hosts, f"{name} unexpected asset host"
                    if require_alpic_assets:
                        assert asset_url.netloc == urlsplit(endpoint).netloc, name
                        assert asset_url.path.startswith("/assets/"), name
                    asset = await http.get(url, headers={"Origin": "https://chatgpt.com"})
                    assert asset.status_code == 200, f"{name} asset HTTP {asset.status_code}"
                    allow_origin = asset.headers.get("access-control-allow-origin")
                    assert allow_origin in ("*", "https://chatgpt.com"), f"{name} asset CORS"
                    content_type = asset.headers.get("content-type", "").split(";")[0]
                    if asset_url.path.endswith(".css"):
                        assert content_type == "text/css", f"{name} CSS MIME type"
                    else:
                        assert content_type in ("text/javascript", "application/javascript"), f"{name} JS MIME type"
                    digest = base64.b64encode(hashlib.sha256(asset.content).digest()).decode()
                    assert integrity == f"sha256-{digest}", f"{name} asset integrity"
                if name != "get_mountain_weather" or check_weather:
                    report.component = "nws" if name == "get_mountain_weather" else f"postgres:{name}"
                    args, key = cases[name]
                    result = await mcp.call_tool(name, args)
                    assert not result.is_error and result.structured_content, f"{name} failed."
                    value = result.structured_content.get(key)
                    assert value, f"{name} returned no {key} for Mount Elbert."
                    if name == "get_mountain_weather":
                        assert value["forecast"] and value["forecast"][0]["start_time"], name
                        assert value["source"] == "National Weather Service", name
                        if check_ids:
                            assert value["status"] in ("fresh", "stale") and value["checked_at"], name
                report.passed(f"{name}: verified")
            report.component = "postgres:route_filters"
            shortlist = await mcp.call_tool("get_mountain_routes", {
                "mountain_range": "Sawatch",
                "max_distance": 10,
                "order_by": "roundtrip_distance",
                "order_direction": "DESC",
                "limit": 5,
            })
            assert not shortlist.is_error and shortlist.structured_content, "Route shortlist failed."
            miles = [route["roundtrip_distance"] for route in shortlist.structured_content["routes"]]
            assert len(miles) >= 2 and max(miles) <= 10, "Route shortlist filter"
            assert miles == sorted(miles, reverse=True), "Route shortlist ordering"
            empty = await mcp.call_tool("get_mountains", {"name_search": "14ers-fixture-no-summit"})
            assert not empty.is_error and empty.structured_content == {"mountains": []}, "Empty search"
            report.passed("Route filtering, route ordering, and empty search: verified.")
            if check_ids:
                report.component = "postgres:stable_ids"
                await verify_ids(mcp)
                report.passed("Mountain and route lookups by ID: verified.")
            if check_skills:
                report.component = "skills"
                assert mcp.protocol_version == "2026-07-28", "Skills check requires modern MCP."
                await verify_skill(mcp)
                report.passed("Skills discovery, manifest integrity, and SKILL.md: verified.")
            report.passed(f"MCP {mcp.protocol_version} verified.")


async def verify_skill(client):
    assert SkillsClientExtension.identifier in (client.server_capabilities.extensions or {}), "Skills not advertised."
    skills = client.extension(SkillsClientExtension)
    uri = "skill://plan-a-14er/SKILL.md"
    catalog = await skills.list_skills()
    assert [skill.uri for skill in catalog.skills] == [uri], "Unexpected Skills catalog."
    skill = (await skills.get_skill(uri)).skill
    resource = await skills.read_file(skill, "SKILL.md")
    packaged_skill = Path(__file__).resolve().parents[1] / "skills" / "plan-a-14er" / "SKILL.md"
    assert resource.text == packaged_skill.read_text(encoding="utf-8"), "The published skill differs from the plugin."



async def verify_ids(client):
    search = await client.call_tool("get_mountains", {"name_search": "Elbert", "limit": 1})
    mountain = search.structured_content["mountains"][0]
    mountain_id = mountain["mountain_id"]
    detail = await client.call_tool("get_mountain_info", {"mountain_id": mountain_id})
    assert not detail.is_error and detail.structured_content["mountain"]["mountain_id"] == mountain_id
    routes = await client.call_tool("get_mountain_routes", {"mountain_id": mountain_id, "limit": 1})
    route = routes.structured_content["routes"][0]
    assert route["mountain_id"] == mountain_id, "Route mountain ID does not match the filter."
    found = await client.call_tool("get_mountain_routes", {"route_id": route["route_id"]})
    assert not found.is_error and found.structured_content["routes"] == [route]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("endpoint", help="HTTPS /mcp endpoint")
    parser.add_argument("--alpic-assets", action="store_true", help="Require inline widgets or same-host /assets URLs")
    parser.add_argument("--weather", action="store_true", help="Also make a live NWS forecast call")
    parser.add_argument("--protocol", choices=("auto", "legacy", "2026-07-28"), default="auto")
    parser.add_argument(
        "--alpic-openai-client", action="store_true",
        help="Exercise Alpic's documented openai-mcp-prefixed client path",
    )
    parser.add_argument("--skills", action="store_true", help="Check discovery and verified reading of the MCP skill")
    parser.add_argument("--ids", action="store_true", help="Check exact mountain and route lookups")
    parser.add_argument("--insights", action="store_true", help="Require Insights schemas without submitting events")
    parser.add_argument("--json", action="store_true", help="Emit a JSON health report for monitoring")
    args = parser.parse_args()
    report = CheckReport(args.json)
    try:
        asyncio.run(check(
            args.endpoint, args.alpic_assets, args.weather, args.protocol,
            args.alpic_openai_client, args.skills, args.ids, args.insights, report,
        ))
    except Exception:
        report.finish(False)
        raise SystemExit(1) from None
    report.finish(True)

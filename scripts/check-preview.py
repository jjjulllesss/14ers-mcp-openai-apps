"""Verify the deployed MCP protocol, widgets, and tools without dashboard access."""

import argparse
import asyncio
import base64
import hashlib
from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


class WidgetAssets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.entries = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script" and "src" in attrs:
            self.entries[attrs["src"]] = attrs.get("integrity")
        if tag == "link" and attrs.get("rel") == "stylesheet":
            self.entries[attrs["href"]] = attrs.get("integrity")


async def check(endpoint, require_alpic_assets, check_weather):
    async with httpx.AsyncClient(timeout=20, follow_redirects=False) as http:
        async with streamablehttp_client(endpoint, timeout=20) as (read, write, _):
            async with ClientSession(read, write) as mcp:
                server = await mcp.initialize()
                tools = {tool.name: tool for tool in (await mcp.list_tools()).tools}
                cases = {
                    "get_mountains": ({"name_search": "Mount Elbert"}, "mountains"),
                    "get_mountain_info": ({"mountain_name": "Mount Elbert"}, "mountain"),
                    "get_mountain_routes": ({"mountain_name": "Mount Elbert"}, "routes"),
                    "get_mountain_weather": ({"mountain_name": "Mount Elbert"}, "weather"),
                }
                assert tools.keys() == cases.keys(), "Unexpected MCP tools."
                for name, tool in tools.items():
                    assert tool.outputSchema, f"{name} has no output schema."
                    widget = (await mcp.read_resource(tool.meta["ui"]["resourceUri"])).contents[0]
                    assert widget.mimeType == "text/html;profile=mcp-app", name
                    parser = WidgetAssets()
                    parser.feed(widget.text)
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
                        args, key = cases[name]
                        result = await mcp.call_tool(name, args)
                        assert not result.isError and result.structuredContent, f"{name} failed."
                        value = result.structuredContent.get(key)
                        assert value, f"{name} returned no {key} for Mount Elbert."
                        if name == "get_mountain_weather":
                            assert value["forecast"] and value["forecast"][0]["start_time"], name
                            assert value["source"] == "National Weather Service", name
                    print(f"{name}: verified")
                shortlist = await mcp.call_tool("get_mountain_routes", {
                    "mountain_range": "Sawatch",
                    "max_distance": 10,
                    "order_by": "roundtrip_distance",
                    "order_direction": "DESC",
                    "limit": 5,
                })
                assert not shortlist.isError and shortlist.structuredContent, "Route shortlist failed."
                miles = [route["roundtrip_distance"] for route in shortlist.structuredContent["routes"]]
                assert len(miles) >= 2 and max(miles) <= 10, "Route shortlist filter"
                assert miles == sorted(miles, reverse=True), "Route shortlist ordering"
                empty = await mcp.call_tool("get_mountains", {"name_search": "14ers-fixture-no-summit"})
                assert not empty.isError and empty.structuredContent == {"mountains": []}, "Empty search"
                print("Route filtering, route ordering, and empty search: verified.")
                print(f"MCP {server.protocolVersion} verified.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("endpoint", help="HTTPS /mcp endpoint")
    parser.add_argument("--alpic-assets", action="store_true", help="Require same-host /assets URLs")
    parser.add_argument("--weather", action="store_true", help="Also make a live NWS forecast call")
    args = parser.parse_args()
    asyncio.run(check(args.endpoint, args.alpic_assets, args.weather))

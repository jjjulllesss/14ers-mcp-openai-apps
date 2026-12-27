import { App } from "@modelcontextprotocol/ext-apps/app-with-deps";
import { useEffect, useState } from "react";

export function useWidget<T>(name: string, fullscreen = false) {
  const [app, setApp] = useState<App>();
  const [result, setResult] = useState<{ data?: T; meta?: Record<string, unknown>; error?: string }>();
  const [displayMode, setDisplayMode] = useState<"inline" | "fullscreen" | "pip">("inline");
  const [canFullscreen, setCanFullscreen] = useState(false);

  useEffect(() => {
    let active = true;
    const bridge = new App(
      { name, version: "2.0.0" },
      { availableDisplayModes: fullscreen ? ["inline", "fullscreen"] : ["inline"] },
    );

    const syncDisplay = () => {
      if (!active) return;
      const context = bridge.getHostContext();
      const root = document.documentElement;
      if (context?.theme) root.dataset.theme = context.theme;
      for (const [name, value] of Object.entries(context?.styles?.variables ?? {})) {
        if (typeof value === "string" && /^--(?:color|font|border|shadow|ring)-/.test(name)) {
          root.style.setProperty(name, value);
        }
      }
      for (const [edge, inset] of Object.entries(context?.safeAreaInsets ?? {})) {
        if (typeof inset === "number" && Number.isFinite(inset)) {
          root.style.setProperty(`--widget-safe-${edge}`, `${Math.max(0, inset)}px`);
        }
      }
      setDisplayMode(context?.displayMode ?? "inline");
      setCanFullscreen(fullscreen && (context?.availableDisplayModes?.includes("fullscreen") ?? false));
    };

    // Register before connecting. The host can deliver the result immediately after initialization.
    bridge.ontoolresult = ({ structuredContent, _meta, isError }) => {
      if (!active) return;
      setResult(isError || !structuredContent
        ? { data: structuredContent as T | undefined, meta: _meta, error: "The app couldn't load these results." }
        : { data: structuredContent as T, meta: _meta });
    };
    bridge.ontoolcancelled = () => {
      if (active) setResult({ error: "This request was cancelled." });
    };
    bridge.onhostcontextchanged = syncDisplay;

    void bridge.connect().then(() => {
      if (!active) return;
      syncDisplay();
      setApp(bridge);
    }).catch(() => {
      if (active) setResult({ error: "Couldn't connect to the app host." });
    });

    return () => {
      active = false;
      void bridge.close().catch(() => {});
    };
  }, [name, fullscreen]);

  return { app, data: result?.data, meta: result?.meta, error: result?.error, isLoading: !result, displayMode, canFullscreen, setDisplayMode };
}

export async function openRoute(app: App | undefined, routeUrl: string) {
  const url = new URL(routeUrl);
  if (url.protocol !== "https:" || url.username || url.password) throw new Error("Invalid source link.");
  if (app?.getHostCapabilities()?.openLinks) {
    await app.openLink({ url: url.href });
  } else {
    window.open(url.href, "_blank", "noopener,noreferrer");
  }
}

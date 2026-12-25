import { App } from "@modelcontextprotocol/ext-apps/app-with-deps";
import { useEffect, useState } from "react";

export function useWidget<T>(name: string, fullscreen = false) {
  const [app, setApp] = useState<App>();
  const [result, setResult] = useState<{ data?: T; error?: string }>();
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
      setDisplayMode(context?.displayMode ?? "inline");
      setCanFullscreen(fullscreen && (context?.availableDisplayModes?.includes("fullscreen") ?? false));
    };

    // Register before connecting. The host can deliver the result immediately after initialization.
    bridge.ontoolresult = ({ structuredContent, isError }) => {
      if (!active) return;
      setResult(isError || !structuredContent
        ? { error: "The app couldn't load these results." }
        : { data: structuredContent as T });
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

  return { app, data: result?.data, error: result?.error, isLoading: !result, displayMode, canFullscreen, setDisplayMode };
}

export async function openRoute(app: App | undefined, routeUrl: string) {
  const url = new URL(routeUrl);
  if (url.protocol !== "https:" || url.username || url.password) return;
  if (app?.getHostCapabilities()?.openLinks) {
    await app.openLink({ url: url.href });
  } else {
    window.open(url.href, "_blank", "noopener,noreferrer");
  }
}

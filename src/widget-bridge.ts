import { App } from "@modelcontextprotocol/ext-apps/app-with-deps";
import { useEffect, useState } from "react";

type WidgetToolResult = {
  structuredContent?: unknown;
  _meta?: Record<string, unknown>;
  isError?: boolean;
};

type ChatGptGlobals = {
  toolOutput?: Record<string, unknown> | null;
  toolResponseMetadata?: { mcp_tool_result?: WidgetToolResult } | null;
  theme?: "light" | "dark";
};

type ChatGptBridge = ChatGptGlobals & {
  callTool?: (name: string, args: Record<string, unknown>) => Promise<WidgetToolResult>;
  notifyIntrinsicHeight?: (height: number) => void;
};

function getChatGptBridge() {
  return (window as Window & { openai?: ChatGptBridge }).openai;
}

type WidgetResult<T> = { data?: T; meta?: Record<string, unknown>; error?: string };

function readResult<T>({ structuredContent, _meta, isError }: WidgetToolResult): WidgetResult<T> {
  return {
    data: structuredContent as T | undefined,
    meta: _meta,
    error: isError || !structuredContent ? "The app couldn't load these results." : undefined,
  };
}

export function useWidget<T>(name: string, fullscreen = false) {
  const [app, setApp] = useState<App>();
  const [mcpResult, setMcpResult] = useState<WidgetResult<T>>();
  const [fallbackResult, setFallbackResult] = useState<WidgetResult<T>>();
  const [connectionError, setConnectionError] = useState<string>();
  const [displayMode, setDisplayMode] = useState<"inline" | "fullscreen" | "pip">("inline");
  const [canFullscreen, setCanFullscreen] = useState(false);

  useEffect(() => {
    if (mcpResult) return;
    const syncGlobals = (event?: Event) => {
      const updates = (event as CustomEvent<{ globals?: ChatGptGlobals }> | undefined)?.detail?.globals;
      const globals = getChatGptBridge();
      const theme = updates?.theme ?? globals?.theme;
      if (theme) document.documentElement.dataset.theme = theme;
      const output = updates?.toolOutput === undefined ? globals?.toolOutput : updates.toolOutput;
      const metadata = updates?.toolResponseMetadata === undefined
        ? globals?.toolResponseMetadata : updates.toolResponseMetadata;
      const envelope = metadata?.mcp_tool_result;
      setFallbackResult(output || envelope?.isError
        ? readResult<T>({ structuredContent: output ?? undefined, _meta: envelope?._meta, isError: envelope?.isError })
        : undefined);
    };
    let lastHeight: number | undefined;
    const notifyHeight = () => {
      // Measure the rendered body, which can grow from an initially collapsed iframe.
      const bridge = getChatGptBridge();
      const height = Math.ceil(document.body.getBoundingClientRect().height);
      if (bridge?.notifyIntrinsicHeight && height > 0 && height !== lastHeight) {
        lastHeight = height;
        bridge.notifyIntrinsicHeight(height);
      }
    };
    const handleGlobals = (event: Event) => {
      syncGlobals(event);
      notifyHeight();
    };
    window.addEventListener("openai:set_globals", handleGlobals);
    syncGlobals();
    const observer = new ResizeObserver(notifyHeight);
    observer.observe(document.body);
    return () => {
      observer.disconnect();
      window.removeEventListener("openai:set_globals", handleGlobals);
    };
  }, [mcpResult]);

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
    bridge.ontoolresult = (result) => {
      if (active) setMcpResult(readResult<T>(result));
    };
    bridge.ontoolcancelled = () => {
      if (active) setMcpResult({ error: "This request was cancelled." });
    };
    bridge.onhostcontextchanged = syncDisplay;

    void bridge.connect().then(() => {
      if (!active) return;
      syncDisplay();
      setApp(bridge);
    }).catch(() => {
      if (active) setConnectionError("Couldn't connect to the app host.");
    });

    return () => {
      active = false;
      void bridge.close().catch(() => {});
    };
  }, [name, fullscreen]);

  const result = mcpResult ?? fallbackResult;
  const chatGpt = getChatGptBridge();
  const callTool: WidgetToolCaller | undefined = app
    ? (name, args) => app.callServerTool({ name, arguments: args })
    : fallbackResult && chatGpt?.callTool?.bind(chatGpt);
  return {
    app, callTool, data: result?.data, meta: result?.meta,
    error: result ? result.error : connectionError,
    isLoading: !result && !connectionError, displayMode, canFullscreen, setDisplayMode,
  };
}

export type WidgetToolCaller = (name: string, args: Record<string, unknown>) => Promise<WidgetToolResult>;

export async function openRoute(app: App | undefined, routeUrl: string) {
  const url = new URL(routeUrl);
  if (url.protocol !== "https:" || url.username || url.password) throw new Error("Invalid source link.");
  if (app?.getHostCapabilities()?.openLinks) {
    await app.openLink({ url: url.href });
  } else {
    window.open(url.href, "_blank", "noopener,noreferrer");
  }
}

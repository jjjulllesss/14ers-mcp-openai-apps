import { useWidget } from "../widget-bridge";
import { useEffect, useMemo, useState, useRef } from "react";
import { createRoot } from "react-dom/client";
import { Pager, usePaginatedListHeight, WidgetHeader, WidgetStatus } from "../widget-ui";
import { Button } from "@openai/apps-sdk-ui/components/Button";
import L from "leaflet";
import "leaflet/dist/leaflet.css";

interface Mountain {
  mountain_id?: number;
  name: string;
  rank: number | null;
  elevation: number;
  elevation_ft: string;
  mountain_range: string | null;
  county: string | null;
  latitude: number | null;
  longitude: number | null;
  nearby_towns: string | null;
  image_url: string | null;
  mountain_url: string | null;
}

interface ToolOutput {
  mountains: Mountain[];
}

const PAGE_SIZE = 3;

function App() {
  const { app, data, error, isLoading, displayMode, canFullscreen, setDisplayMode } =
    useWidget<ToolOutput>("Mountains Map", true);
  const mountains = useMemo(
    () => (data?.mountains ?? []).filter(({ latitude, longitude }) => latitude != null && longitude != null),
    [data],
  );
  const pageCount = Math.ceil(mountains.length / PAGE_SIZE);
  const { listRef, minHeight } = usePaginatedListHeight(mountains, !isLoading && !error && pageCount > 1);
  const [page, setPage] = useState<number>();
  const [modeMessage, setModeMessage] = useState<string>();
  const [selection, setSelection] = useState<string | null>();
  const bridgeRef = useRef(app);
  useEffect(() => { bridgeRef.current = app; }, [app]);
  const savedMountain = app?.getHostContext()?.viewState?.mountainName;
  const selectedName = selection === undefined ? savedMountain : selection;
  const selectedMountain = mountains.find((mountain) => mountain.name === selectedName);

  function selectMountain(mountain: Mountain | null) {
    setSelection(mountain?.name ?? null);
    setPage(undefined);
    const app = bridgeRef.current;
    const capabilities = app?.getHostCapabilities();
    if (app && capabilities?.updateModelContext?.text) {
      void app.updateModelContext({
        content: mountain ? [{
          type: "text",
          text: `Selected summit in 14ers: ${mountain.name}. ${mountain.mountain_id == null ? "Use this exact name for follow-up lookups." : `Mountain ID: ${mountain.mountain_id}.`}`,
        }] : [],
      }).catch(() => undefined);
    }
    if (app && capabilities?.viewState && !capabilities.viewState.readOnly) {
      void app.setViewState({ mountainName: mountain?.name ?? null }).catch(() => undefined);
    }
  }

  const mapRef = useRef<L.Map | null>(null);
  const markersRef = useRef<Map<string, L.Marker>>(new Map());
  const mapContainerRef = useRef<HTMLDivElement>(null);
  const boundsRef = useRef<L.LatLngBounds | null>(null);

  // Build Leaflet layers whenever the result changes.
  useEffect(() => {
    if (isLoading || error || mountains.length === 0 || !mapContainerRef.current) return;

    // Calculate bounds for all mountains first
    const bounds = L.latLngBounds([]);
    const validMountains = mountains.filter((m) => m.latitude !== null && m.longitude !== null);
    
    validMountains.forEach((mountain) => {
      if (mountain.latitude && mountain.longitude) {
        bounds.extend([mountain.latitude, mountain.longitude]);
      }
    });
    boundsRef.current = bounds;

    // Initialize map - fit to show all mountains
    if (!mapRef.current) {
      mapRef.current = L.map(mapContainerRef.current, {
        zoomControl: true,
        scrollWheelZoom: false,
      });

      const USGS_USTopo = L.tileLayer('https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/{z}/{y}/{x}', {
        maxZoom: 20,
        attribution: 'Tiles courtesy of the <a href="https://usgs.gov/">U.S. Geological Survey</a>'
      });
      
      USGS_USTopo.addTo(mapRef.current);

      // Fit map to show all mountains
      if (bounds.isValid()) {
        mapRef.current.fitBounds(bounds, {
          padding: [20, 20],
        });
      } else {
        // Fallback to Colorado center if no valid bounds
        mapRef.current.setView([39.0, -105.5], 7);
      }

    }

    // Clear existing markers
    markersRef.current.forEach((marker) => marker.remove());
    markersRef.current.clear();

    // Add markers for all mountains
    mountains.forEach((mountain) => {
      if (mountain.latitude && mountain.longitude) {
        const isSelected = selectedMountain?.name === mountain.name;
        
        const icon = L.divIcon({
          className: "custom-marker",
          html: `<div style="
            background: ${isSelected ? "#ea580c" : "#dc2626"};
            width: ${isSelected ? "30px" : "24px"};
            height: ${isSelected ? "30px" : "24px"};
            border-radius: 50%;
            border: ${isSelected ? "4px solid #fb923c" : "3px solid white"};
            box-shadow: ${isSelected ? "0 3px 8px rgba(234, 88, 12, 0.4)" : "0 2px 4px rgba(0,0,0,0.3)"};
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: ${isSelected ? "14px" : "12px"};
            color: white;
            font-weight: bold;
            transition: all 0.2s ease;
          ">${Number.isFinite(mountain.rank) ? mountain.rank : ""}</div>`,
          iconSize: isSelected ? [30, 30] : [24, 24],
          iconAnchor: isSelected ? [15, 15] : [12, 12],
        });

        const popup = document.createElement("div");
        popup.className = "text-center";
        const title = document.createElement("strong");
        title.textContent = mountain.name;
        popup.append(title, document.createElement("br"), mountain.elevation_ft || `${mountain.elevation}ft`);
        if (mountain.mountain_range) {
          popup.append(document.createElement("br"), `Range: ${mountain.mountain_range}`);
        }

        const marker = L.marker([mountain.latitude, mountain.longitude], { icon, alt: mountain.name, title: mountain.name })
          .addTo(mapRef.current!)
          .bindPopup(popup)
          .on("click", () => {
            // Close all other popups first
            markersRef.current.forEach((m) => m.closePopup());
            selectMountain(mountain);
            // Just show the information card, don't zoom
          });

        // Set z-index so selected markers appear on top
        if (isSelected) {
          marker.setZIndexOffset(1000);
        } else {
          marker.setZIndexOffset(0);
        }

        markersRef.current.set(mountain.name, marker);
      }
    });

    return () => {
      // Cleanup on unmount
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
      }
      markersRef.current.clear();
    };
  }, [mountains, isLoading, error]);

  // Update marker icons when selectedMountain changes (without re-initializing map)
  useEffect(() => {
    if (!mapRef.current || markersRef.current.size === 0) return;

    mountains.forEach((mountain) => {
      const marker = markersRef.current.get(mountain.name);
      if (!marker) return;

      const isSelected = selectedMountain?.name === mountain.name;
      
      const icon = L.divIcon({
        className: "custom-marker",
        html: `<div style="
          background: ${isSelected ? "#ea580c" : "#dc2626"};
          width: ${isSelected ? "30px" : "24px"};
          height: ${isSelected ? "30px" : "24px"};
          border-radius: 50%;
          border: ${isSelected ? "4px solid #fb923c" : "3px solid white"};
          box-shadow: ${isSelected ? "0 3px 8px rgba(234, 88, 12, 0.4)" : "0 2px 4px rgba(0,0,0,0.3)"};
          display: flex;
          align-items: center;
          justify-content: center;
          font-size: ${isSelected ? "14px" : "12px"};
          color: white;
          font-weight: bold;
          transition: all 0.2s ease;
        ">${Number.isFinite(mountain.rank) ? mountain.rank : ""}</div>`,
        iconSize: isSelected ? [30, 30] : [24, 24],
        iconAnchor: isSelected ? [15, 15] : [12, 12],
      });

      marker.setIcon(icon);
      
      // Update z-index so selected markers appear on top
      if (isSelected) {
        marker.setZIndexOffset(1000);
      } else {
        marker.setZIndexOffset(0);
      }
    });
    
  }, [selectedMountain, mountains]);

  // Handle display mode changes - toggle between fullscreen and inline
  const toggleDisplayMode = async () => {
    const newMode = displayMode === "fullscreen" ? "inline" : "fullscreen";
    setModeMessage(undefined);
    try {
      if (app) {
        const { mode } = await app.requestDisplayMode({ mode: newMode });
        setDisplayMode(mode);
        if (mode !== newMode) setModeMessage("This host kept the current map size.");
      }
    } catch {
      setModeMessage("This host couldn't change the map size.");
    }
  };

  // Invalidate map size when display mode changes
  useEffect(() => {
    const container = mapContainerRef.current;
    if (!container) return;
    const observer = new ResizeObserver(() => mapRef.current?.invalidateSize());
    observer.observe(container);
    return () => observer.disconnect();
  }, [isLoading, error, mountains]);

  if (error) return <WidgetStatus message={error} />;
  if (isLoading) return <WidgetStatus message="Loading peaks…" loading />;
  if (!mountains.length) {
    return <WidgetStatus message={data?.mountains.length ? "No coordinates are available for these peaks." : "No peaks match this search."} />;
  }

  const fullscreen = displayMode === "fullscreen";
  const selectedIndex = mountains.findIndex((mountain) => mountain.name === selectedName);
  const visiblePage = Math.max(0, Math.min(page ?? Math.floor(selectedIndex / PAGE_SIZE), pageCount - 1));
  const start = visiblePage * PAGE_SIZE;
  const end = Math.min(start + PAGE_SIZE, mountains.length);
  const peakCount = `${mountains.length} ${mountains.length === 1 ? "peak" : "peaks"}`;

  return (
    <section className={`widget-panel ${fullscreen ? "widget-fullscreen" : ""}`} aria-label="Colorado 14ers map">
      <WidgetHeader title="Colorado 14ers" subtitle={`${peakCount} on the map`} actions={
        <>
          <Button className="widget-target" color="secondary" variant="ghost" onClick={() => {
            selectMountain(null);
            if (boundsRef.current?.isValid()) mapRef.current?.fitBounds(boundsRef.current, { padding: [20, 20], animate: false });
          }}>Reset map</Button>
          {(canFullscreen || fullscreen) && (
            <Button className="widget-target" color="secondary" variant="outline" onClick={toggleDisplayMode}>
              {fullscreen ? "Exit fullscreen" : "Expand map"}
            </Button>
          )}
        </>
      } />
      {modeMessage && <p className="widget-muted px-4 pb-2 text-sm" role="status">{modeMessage}</p>}
      <div className="widget-map widget-divider border-y" ref={mapContainerRef} aria-label="Interactive topographic map" role="region" />
      {selectedMountain && <p className="px-4 pt-3 text-sm" role="status">Selected peak: {selectedMountain.name}</p>}
      <div style={{ minHeight }}>
        <ul ref={listRef} className="px-2 py-1">
          {mountains.slice(start, end).map((mountain) => (
            <li key={mountain.name}>
              <button type="button" aria-pressed={selectedMountain?.name === mountain.name} onClick={() => {
                selectMountain(mountain);
                if (mountain.latitude != null && mountain.longitude != null) {
                  mapRef.current?.setView([mountain.latitude, mountain.longitude], 11, { animate: false });
                }
              }} className="widget-target flex w-full items-center justify-between gap-3 rounded-lg px-3 py-2 text-left text-sm hover:bg-[var(--widget-subtle)] aria-pressed:bg-[var(--widget-subtle)]">
                <span className="font-medium">{mountain.name}</span>
                <span className="widget-muted text-right tabular-nums">{mountain.elevation_ft || `${mountain.elevation} ft`}</span>
              </button>
            </li>
          ))}
        </ul>
      </div>
      <Pager index={visiblePage} total={pageCount} onChange={setPage} label="Peak page" count={`${start + 1}–${end} of ${mountains.length}`} />
    </section>
  );
}

createRoot(document.getElementById("mountains-root")!).render(<App />);

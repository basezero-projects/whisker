import { useEffect, useRef, useState } from "react";
import { Volume2, Pencil, Check, X } from "lucide-react";

const SINK_KEY = "whisker:audio-sink-id";
const ALIAS_KEY = "whisker:audio-sink-aliases";

interface Device {
  deviceId: string;
  label: string;
}

function loadAliases(): Record<string, string> {
  try {
    return JSON.parse(localStorage.getItem(ALIAS_KEY) || "{}");
  } catch {
    return {};
  }
}

function saveAliases(aliases: Record<string, string>) {
  localStorage.setItem(ALIAS_KEY, JSON.stringify(aliases));
}

interface Props {
  audioEl: HTMLAudioElement | null;
}

export function AudioOutputPicker({ audioEl }: Props) {
  const [devices, setDevices] = useState<Device[]>([]);
  const [sinkId, setSinkId] = useState<string>(() => localStorage.getItem(SINK_KEY) || "");
  const [aliases, setAliases] = useState<Record<string, string>>(loadAliases);
  const [open, setOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editValue, setEditValue] = useState("");
  const wrapRef = useRef<HTMLDivElement>(null);
  const editInputRef = useRef<HTMLInputElement>(null);
  const [supported] = useState(
    () => typeof HTMLMediaElement !== "undefined" && "setSinkId" in HTMLMediaElement.prototype
  );

  const refresh = async () => {
    try {
      const list = await navigator.mediaDevices.enumerateDevices();
      setDevices(
        list
          .filter((d) => d.kind === "audiooutput")
          .map((d) => ({ deviceId: d.deviceId, label: d.label }))
      );
    } catch {
      setDevices([]);
    }
  };

  useEffect(() => {
    if (!supported) return;
    // Tauri's WebView2 auto-grants mic permission via our Rust handler, so this
    // getUserMedia call is silent — its only purpose is to unmask device labels.
    // In a regular browser (or if the user previously denied), this quietly fails
    // and we fall back to numbered "Output N" entries.
    (async () => {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        stream.getTracks().forEach((t) => t.stop());
      } catch {
        // no-op; labels just stay blank
      }
      refresh();
    })();
    const onChange = () => refresh();
    navigator.mediaDevices.addEventListener("devicechange", onChange);
    return () => navigator.mediaDevices.removeEventListener("devicechange", onChange);
  }, [supported]);

  useEffect(() => {
    if (!audioEl || !sinkId || !supported) return;
    (audioEl as HTMLAudioElement & { setSinkId: (id: string) => Promise<void> })
      .setSinkId(sinkId)
      .catch(() => {
        setSinkId("");
        localStorage.removeItem(SINK_KEY);
      });
  }, [audioEl, sinkId, supported]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) setOpen(false);
    };
    window.addEventListener("mousedown", onDown);
    return () => window.removeEventListener("mousedown", onDown);
  }, [open]);

  useEffect(() => {
    if (editingId) editInputRef.current?.focus();
  }, [editingId]);

  if (!supported) return null;

  const displayName = (d: Device, idx: number): string => {
    if (aliases[d.deviceId]) return aliases[d.deviceId];
    if (d.label) return d.label;
    return `Output ${idx + 1}`;
  };

  const select = (id: string) => {
    setSinkId(id);
    if (id) localStorage.setItem(SINK_KEY, id);
    else localStorage.removeItem(SINK_KEY);
    setOpen(false);
  };

  const startRename = (d: Device, idx: number) => {
    setEditingId(d.deviceId);
    setEditValue(aliases[d.deviceId] || d.label || `Output ${idx + 1}`);
  };

  const commitRename = () => {
    if (!editingId) return;
    const next = { ...aliases };
    const v = editValue.trim();
    if (v) next[editingId] = v;
    else delete next[editingId];
    setAliases(next);
    saveAliases(next);
    setEditingId(null);
  };

  const cancelRename = () => {
    setEditingId(null);
    setEditValue("");
  };

  const selectable = devices.filter((d) => d.deviceId !== "default");
  const current =
    sinkId === ""
      ? "System default"
      : (() => {
          const idx = selectable.findIndex((d) => d.deviceId === sinkId);
          return idx >= 0 ? displayName(selectable[idx], idx) : "Unknown device";
        })();
  const labelsMasked = selectable.length > 0 && selectable.every((d) => !d.label);

  return (
    <div ref={wrapRef} className="relative text-[12px]">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex items-center gap-1.5 h-7 px-2 rounded-md border border-border-hairline hover:border-border-strong bg-bg-elevated text-fg"
        aria-label="Audio output device"
      >
        <Volume2 className="w-3.5 h-3.5 text-fg-muted" />
        <span className="truncate max-w-[180px]">{current}</span>
      </button>

      {open && (
        <div className="absolute right-0 top-[calc(100%+4px)] z-50 w-[280px] rounded-md border border-border-strong bg-bg-elevated shadow-lg py-1">
          <div className="px-3 py-1 text-[11px] text-fg-muted uppercase tracking-wider">
            Audio output
          </div>
          <button
            type="button"
            onClick={() => select("")}
            className={`w-full text-left px-3 py-1.5 text-fg hover:bg-bg-elevated-2 ${
              sinkId === "" ? "bg-[var(--surface-active,rgba(255,255,255,0.06))]" : ""
            }`}
          >
            System default
          </button>
          <div className="my-1 border-t border-border-hairline" />
          {selectable.length === 0 ? (
            <div className="px-3 py-2 text-fg-muted text-[11px]">No devices found.</div>
          ) : (
            selectable.map((d, i) => {
              const active = sinkId === d.deviceId;
              const isEdit = editingId === d.deviceId;
              return (
                <div
                  key={d.deviceId}
                  className={`group flex items-center gap-1 px-2 py-1 ${
                    active ? "bg-[var(--surface-active,rgba(255,255,255,0.06))]" : "hover:bg-bg-elevated-2"
                  }`}
                >
                  {isEdit ? (
                    <>
                      <input
                        ref={editInputRef}
                        value={editValue}
                        onChange={(e) => setEditValue(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") commitRename();
                          if (e.key === "Escape") cancelRename();
                        }}
                        className="flex-1 min-w-0 bg-bg-base border border-border-strong rounded px-1.5 py-0.5 text-fg outline-none"
                      />
                      <button
                        type="button"
                        onClick={commitRename}
                        className="p-1 text-fg hover:text-fg-brightest"
                        aria-label="Save name"
                      >
                        <Check className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={cancelRename}
                        className="p-1 text-fg-muted hover:text-fg"
                        aria-label="Cancel"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </>
                  ) : (
                    <>
                      <button
                        type="button"
                        onClick={() => select(d.deviceId)}
                        className="flex-1 min-w-0 text-left px-1 py-0.5 text-fg truncate"
                        title={d.deviceId}
                      >
                        {displayName(d, i)}
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          startRename(d, i);
                        }}
                        className="p-1 text-fg-muted opacity-0 group-hover:opacity-100 hover:text-fg"
                        aria-label="Rename"
                      >
                        <Pencil className="w-3 h-3" />
                      </button>
                    </>
                  )}
                </div>
              );
            })
          )}
          {labelsMasked && (
            <>
              <div className="my-1 border-t border-border-hairline" />
              <div className="px-3 py-2 text-[11px] text-fg-muted leading-relaxed">
                Device names are hidden by the browser. Click each one to test — once
                you find the right output, use the pencil to rename it.
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}

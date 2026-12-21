import { useEffect, useState } from "react";
import { toast } from "sonner";
import { CheckCircle2, Download, KeyRound, LoaderCircle, RefreshCw, Trash2 } from "lucide-react";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { publishMediaKeyStatus, useMediaKeyStatus } from "@/hooks/useMediaKeyStatus";
import type { UpdaterHandle } from "@/hooks/useUpdater";
import { api } from "@/lib/api";
import { keyStorageLabel, localDeviceLabel } from "@/lib/platform";
import type { AppSettings } from "@/lib/types";

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  updater?: UpdaterHandle;
}

const DEVICE_LABEL = { mps: "Apple GPU (Metal)", cuda: "NVIDIA GPU (CUDA)", cpu: "CPU" };
const METAL_PRECISION = { bfloat16: "MLX · BF16", "8bit": "MLX · 8-bit" };

const SELECT_CLASS =
  "h-9 w-full bg-bg-elevated-2 border border-border-hairline rounded-md px-2.5 text-[13px] text-fg focus:outline-none focus:border-border-strong appearance-none cursor-pointer";

export function SettingsDialog({ open, onOpenChange, updater }: Props) {
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [model, setModel] = useState("");
  const [device, setDevice] = useState<AppSettings["device"]>("auto");
  const [compute, setCompute] = useState("");
  const [saving, setSaving] = useState(false);
  const [preloading, setPreloading] = useState(false);
  const [geminiKey, setGeminiKey] = useState("");
  const [savingKey, setSavingKey] = useState(false);
  const [removingKey, setRemovingKey] = useState(false);
  const [keyError, setKeyError] = useState<string | null>(null);
  const { configured, checkFailed, refresh: refreshMediaKey, retry: retryMediaKey } = useMediaKeyStatus();

  useEffect(() => {
    if (!open) return;
    setGeminiKey("");
    setKeyError(null);
    void refreshMediaKey();
    api.getSettings().then((s) => {
      setSettings(s);
      setModel(s.model);
      setDevice(s.device);
      setCompute(s.compute);
    }).catch((e) => toast.error(`Couldn't load settings: ${(e as Error).message}`));
  }, [open, refreshMediaKey]);

  const dirty =
    settings !== null &&
    (model !== settings.model || device !== settings.device || compute !== settings.compute);

  const save = async () => {
    if (!settings) return;
    setSaving(true);
    try {
      const updated = await api.updateSettings({ model, device, compute });
      setSettings(updated);
      setModel(updated.model);
      setDevice(updated.device);
      setCompute(updated.compute);
      toast.success("Settings saved for the next transcription.");
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  const preloadSelectedModel = async () => {
    if (!settings || preloading || saving) return;
    setPreloading(true);
    try {
      // Save unsaved dropdown changes first so the engine loads the chosen model.
      if (dirty) {
        const updated = await api.updateSettings({ model, device, compute });
        setSettings(updated);
        setModel(updated.model);
        setDevice(updated.device);
        setCompute(updated.compute);
      }
      await api.preloadModel();
      window.dispatchEvent(new CustomEvent("whisker:model-preload-started"));
      toast.success("Model download started. Watch the banner at the top of the window for progress.");
    } catch (e) {
      toast.error(`Couldn't start download: ${(e as Error).message}`);
    } finally {
      setPreloading(false);
    }
  };

  const saveGeminiKey = async () => {
    const value = geminiKey.trim();
    if (!value) return;
    setSavingKey(true);
    setKeyError(null);
    try {
      await api.saveMediaKey(value);
      setGeminiKey("");
      publishMediaKeyStatus(true);
      toast.success(`Gemini API key saved securely on ${localDeviceLabel}.`);
    } catch (caught) {
      setKeyError((caught as Error).message);
    } finally {
      setSavingKey(false);
    }
  };

  const removeGeminiKey = async () => {
    setRemovingKey(true);
    setKeyError(null);
    try {
      await api.clearMediaKey();
      const stillConfigured = await retryMediaKey();
      if (stillConfigured === null) {
        toast.success("Gemini API key removed. Could not check what is left.");
        return;
      }
      toast.success(stillConfigured
        ? "Saved key removed. The environment key is still active."
        : "Gemini API key removed.");
    } catch (caught) {
      setKeyError((caught as Error).message);
    } finally {
      setRemovingKey(false);
    }
  };

  const selectedModel = settings?.model_catalog.find((m) => m.id === model);
  const effectiveDevice = device === "auto" ? settings?.auto_device : device;
  const unavailable = !selectedModel ||
    (device !== "auto" && device !== "cpu" && device !== settings?.auto_device) ||
    (selectedModel.metal_compute && effectiveDevice !== "mps");
  const selectedCompute = settings?.compute_catalog.find((c) => c.id === compute);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="bg-bg-elevated border-border-hairline max-w-[480px]">
        <DialogHeader>
          <DialogTitle className="text-fg">Settings</DialogTitle>
          <DialogDescription className="text-fg-muted">
            Manage local transcription and Gemini media understanding.
          </DialogDescription>
        </DialogHeader>

        {!settings ? (
          <div className="py-6 text-fg-muted text-[13px]">Loading…</div>
        ) : (
          <div className="space-y-4 text-[13px]">
            <section>
              <label htmlFor="transcription-model" className="block mb-1.5 text-[11px] uppercase tracking-wider text-fg-muted">
                Model
              </label>
              <div className="flex flex-wrap items-stretch gap-2">
                <select
                  id="transcription-model"
                  value={model}
                  onChange={(e) => {
                    const next = settings.model_catalog.find((m) => m.id === e.target.value);
                    if (next?.metal_compute && device === "cpu") setDevice("auto");
                    setModel(e.target.value);
                  }}
                  className={SELECT_CLASS + " min-w-0 flex-[1_1_210px]"}
                >
                  {!selectedModel && <option value={model} disabled>{model} (unavailable)</option>}
                  {settings.model_catalog.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.label}{m.en_only ? " (English)" : ""}
                    </option>
                  ))}
                </select>
                <Button
                  variant="ghost"
                  onClick={() => void preloadSelectedModel()}
                  disabled={preloading || saving || unavailable}
                  className="border border-border-hairline hover:border-border-strong px-3 whitespace-nowrap"
                  title="Download the selected model now so the first transcription doesn't have to wait"
                >
                  {preloading && <LoaderCircle className="h-3.5 w-3.5 animate-spin" />}
                  {preloading ? "Starting..." : "Download now"}
                </Button>
              </div>
              {selectedModel && (
                <div className="mt-1.5 text-[11px] text-fg-muted leading-snug">
                  ~{selectedModel.size_gb.toFixed(1)} GB. {selectedModel.note}
                </div>
              )}
            </section>

            <section>
              <label htmlFor="transcription-device" className="block mb-1.5 text-[11px] uppercase tracking-wider text-fg-muted">
                Device
              </label>
              <select
                id="transcription-device"
                value={device}
                onChange={(e) => setDevice(e.target.value as AppSettings["device"])}
                className={SELECT_CLASS}
              >
                <option value="auto">Auto · {DEVICE_LABEL[settings.auto_device]}</option>
                {settings.auto_device !== "cpu" && (
                  <option value={settings.auto_device}>{DEVICE_LABEL[settings.auto_device]}</option>
                )}
                {device !== "auto" && device !== "cpu" && device !== settings.auto_device && (
                  <option value={device} disabled>{DEVICE_LABEL[device]} (unavailable)</option>
                )}
                <option value="cpu" disabled={!!selectedModel?.metal_compute}>CPU</option>
              </select>
              <div className="mt-1.5 text-[11px] text-fg-muted" aria-live="polite">
                {unavailable ? (
                  <span className="text-danger">Select an available model and device.</span>
                ) : effectiveDevice === "mps" ? (
                  <span>Apple GPU · {selectedModel?.metal_compute
                    ? METAL_PRECISION[selectedModel.metal_compute]
                    : "Metal · Float16 (experimental)"}</span>
                ) : effectiveDevice === "cpu" ? "CPU · Int8" : "NVIDIA GPU · CUDA"}
              </div>
            </section>

            {effectiveDevice === "cuda" && (
              <section>
                <label htmlFor="transcription-compute" className="block mb-1.5 text-[11px] uppercase tracking-wider text-fg-muted">
                  Compute type
                </label>
                <select
                  id="transcription-compute"
                  value={compute}
                  onChange={(e) => setCompute(e.target.value)}
                  className={SELECT_CLASS}
                >
                  {settings.compute_catalog.map((c) => (
                    <option key={c.id} value={c.id}>{c.label}</option>
                  ))}
                </select>
                <div className="mt-1.5 text-[11px] text-fg-muted">{selectedCompute?.note}</div>
              </section>
            )}

            <section className="space-y-2 border-t border-border-hairline pt-4">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <div className="flex items-center gap-1.5 text-[11px] uppercase tracking-wider text-fg-muted">
                    <KeyRound className="h-3.5 w-3.5" /> Gemini API key
                  </div>
                  <p className="mt-1 text-[11px] leading-relaxed text-fg-subtle">
                    Saved in {keyStorageLabel}. Whisker never shows the stored key.
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-1.5 text-[11px] text-fg-muted" aria-live="polite">
                  {configured === null && checkFailed ? (
                    <>
                      Could not check
                      <button type="button" onClick={() => void retryMediaKey()} className="underline hover:text-fg">Retry</button>
                    </>
                  ) : configured === null ? (
                    <><LoaderCircle className="h-3 w-3 animate-spin" /> Checking</>
                  ) : configured ? (
                    <><CheckCircle2 className="h-3.5 w-3.5 text-fg" /> Ready</>
                  ) : (
                    "Not configured"
                  )}
                </div>
              </div>
              <Input
                type="password"
                value={geminiKey}
                onChange={(event) => setGeminiKey(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") {
                    event.preventDefault();
                    void saveGeminiKey();
                  }
                }}
                placeholder={configured ? "Enter a new key to replace it" : "Enter your Gemini API key"}
                autoComplete="off"
                spellCheck={false}
                disabled={savingKey || removingKey}
                aria-label={configured ? "Replacement Gemini API key" : "Gemini API key"}
                className="border-border-hairline bg-bg-elevated-2 font-mono text-[12px]"
              />
              {keyError && <p role="alert" className="text-[11px] text-danger">{keyError}</p>}
              <div className="flex flex-wrap items-center justify-end gap-2">
                {configured && (
                  <Button
                    variant="ghost"
                    onClick={() => void removeGeminiKey()}
                    disabled={savingKey || removingKey}
                    className="text-danger hover:text-danger"
                  >
                    {removingKey ? <LoaderCircle className="animate-spin" /> : <Trash2 />}
                    Remove saved key
                  </Button>
                )}
                <Button
                  variant="outline"
                  onClick={() => void saveGeminiKey()}
                  disabled={!geminiKey.trim() || savingKey || removingKey}
                >
                  {savingKey && <LoaderCircle className="animate-spin" />}
                  {configured ? "Replace key" : "Save key"}
                </Button>
              </div>
            </section>

            {updater?.inDesktopHost && (
              <section className="space-y-2.5 border-t border-border-hairline pt-4">
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-1.5 text-[11px] uppercase tracking-wider text-fg-muted">
                      <RefreshCw className="h-3.5 w-3.5" /> Updates
                    </div>
                    <p className="mt-1 text-[11px] leading-relaxed text-fg-subtle">
                      {updater.state.currentVersion ? `Whisker v${updater.state.currentVersion}` : "Desktop app"}
                      {!updater.supported && " (automatic updates are active on installed builds)"}
                    </p>
                  </div>
                  {updater.supported && (
                    <div className="flex shrink-0 items-center gap-2">
                      {updater.state.status === "ready" ||
                      updater.state.status === "downloading" ||
                      updater.state.status === "installing" ? (
                        <Button
                          variant="outline"
                          onClick={updater.installNow}
                          disabled={
                            updater.state.status === "installing" ||
                            (updater.state.status === "downloading" && updater.state.installQueued)
                          }
                        >
                          {updater.state.status === "installing" ||
                          (updater.state.status === "downloading" && updater.state.installQueued) ? (
                            <LoaderCircle className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <Download className="h-3.5 w-3.5" />
                          )}
                          {updater.state.status === "installing"
                            ? "Restarting..."
                            : updater.state.status === "downloading" && updater.state.installQueued
                              ? updater.state.progress > 0
                                ? `Getting update ${updater.state.progress}%...`
                                : "Getting update..."
                              : `Update now · v${updater.state.availableVersion ?? ""}`}
                        </Button>
                      ) : (
                        <Button
                          variant="outline"
                          onClick={updater.checkForUpdates}
                          disabled={updater.state.status === "checking"}
                        >
                          {updater.state.status === "checking" && (
                            <LoaderCircle className="h-3.5 w-3.5 animate-spin" />
                          )}
                          {updater.state.status === "checking"
                            ? "Checking..."
                            : updater.state.status === "up_to_date"
                              ? "Up to date"
                              : "Check for updates"}
                        </Button>
                      )}
                    </div>
                  )}
                </div>
                {updater.state.status === "error" && updater.state.error && (
                  <p role="alert" className="text-[11px] text-danger">
                    Update check failed: {updater.state.error}
                  </p>
                )}
              </section>
            )}

            <div className="flex items-center justify-end gap-2 pt-3 border-t border-border-hairline">
              <Button
                variant="ghost"
                onClick={() => onOpenChange(false)}
                className="text-fg-muted hover:text-fg"
              >
                Close
              </Button>
              <Button
                onClick={save}
                disabled={!dirty || saving || unavailable}
                className="bg-fg text-bg-base hover:opacity-90 disabled:opacity-40"
              >
                {saving ? "Saving…" : "Save"}
              </Button>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

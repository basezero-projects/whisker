import { useCallback, useEffect, useRef, useState } from "react";
import { Play, Pause } from "lucide-react";
import { fmtTime } from "@/lib/format";
import { AudioOutputPicker } from "./AudioOutputPicker";
import { PlaybackSpeedPicker } from "./PlaybackSpeedPicker";
import { cn } from "@/lib/utils";

const SPEED_KEY = "whisker:playback-speed";

function readSpeed(): number {
  try {
    const v = parseFloat(localStorage.getItem(SPEED_KEY) || "1");
    return Number.isFinite(v) && v > 0 ? v : 1;
  } catch {
    return 1;
  }
}

interface Props {
  src: string;
  onTimeUpdate?: (seconds: number) => void;
  audioRef?: React.MutableRefObject<HTMLAudioElement | null>;
  className?: string;
}

export function AudioPlayer({ src, onTimeUpdate, audioRef, className }: Props) {
  const internalRef = useRef<HTMLAudioElement | null>(null);
  const scrubbingRef = useRef(false);
  const onTimeUpdateRef = useRef(onTimeUpdate);
  onTimeUpdateRef.current = onTimeUpdate;

  const [playing, setPlaying] = useState(false);
  const [current, setCurrent] = useState(0);
  const [duration, setDuration] = useState(0);
  const [buffered, setBuffered] = useState(0);
  const [audioEl, setAudioEl] = useState<HTMLAudioElement | null>(null);
  const [speed, setSpeed] = useState<number>(readSpeed);

  const setRef = useCallback(
    (el: HTMLAudioElement | null) => {
      internalRef.current = el;
      if (audioRef) audioRef.current = el;
      setAudioEl(el);
    },
    [audioRef]
  );

  useEffect(() => {
    scrubbingRef.current = false;
    setPlaying(false);
    setCurrent(0);
    setDuration(0);
    setBuffered(0);
  }, [src]);

  useEffect(() => {
    const stopScrubbing = () => {
      scrubbingRef.current = false;
    };
    window.addEventListener("pointerup", stopScrubbing);
    window.addEventListener("pointercancel", stopScrubbing);
    return () => {
      window.removeEventListener("pointerup", stopScrubbing);
      window.removeEventListener("pointercancel", stopScrubbing);
    };
  }, []);

  useEffect(() => {
    if (!audioEl) return;
    const onLoaded = () => setDuration(audioEl.duration || 0);
    const onTime = () => {
      if (!scrubbingRef.current) setCurrent(audioEl.currentTime);
      onTimeUpdateRef.current?.(audioEl.currentTime);
      if (audioEl.buffered.length > 0) {
        setBuffered(audioEl.buffered.end(audioEl.buffered.length - 1));
      }
    };
    const onPlay = () => setPlaying(true);
    const onPause = () => setPlaying(false);
    const onEnded = () => setPlaying(false);
    audioEl.addEventListener("loadedmetadata", onLoaded);
    audioEl.addEventListener("timeupdate", onTime);
    audioEl.addEventListener("play", onPlay);
    audioEl.addEventListener("pause", onPause);
    audioEl.addEventListener("ended", onEnded);
    return () => {
      audioEl.removeEventListener("loadedmetadata", onLoaded);
      audioEl.removeEventListener("timeupdate", onTime);
      audioEl.removeEventListener("play", onPlay);
      audioEl.removeEventListener("pause", onPause);
      audioEl.removeEventListener("ended", onEnded);
    };
  }, [audioEl]);

  const toggle = () => {
    const a = internalRef.current;
    if (!a) return;
    if (a.paused) a.play().catch(() => {});
    else a.pause();
  };

  const onScrub = (e: React.ChangeEvent<HTMLInputElement>) => {
    const v = parseFloat(e.target.value);
    setCurrent(v);
    const a = internalRef.current;
    if (a) a.currentTime = v;
  };

  useEffect(() => {
    if (!audioEl) return;
    audioEl.playbackRate = speed;
    try {
      localStorage.setItem(SPEED_KEY, String(speed));
    } catch {
      // ignore storage errors
    }
  }, [speed, audioEl]);

  const pct = duration > 0 ? (current / duration) * 100 : 0;
  const bufPct = duration > 0 ? (buffered / duration) * 100 : 0;

  return (
    <div
      className={cn(
        "flex items-center gap-3 px-3 py-2 rounded-md bg-bg-elevated-2 border border-border-hairline",
        className
      )}
    >
      <button
        type="button"
        onClick={toggle}
        className="shrink-0 w-8 h-8 flex items-center justify-center rounded-full bg-fg text-bg-base hover:opacity-90 transition-opacity"
        aria-label={playing ? "Pause" : "Play"}
      >
        {playing ? (
          <Pause className="w-3.5 h-3.5" fill="currentColor" />
        ) : (
          <Play className="w-3.5 h-3.5 ml-0.5" fill="currentColor" />
        )}
      </button>

      <span className="font-mono text-[11px] text-fg-muted tabular-nums shrink-0">
        {fmtTime(current)}
      </span>

      <div className="relative flex-1 h-1.5 group">
        <div className="absolute inset-0 rounded-full bg-bg-elevated" />
        <div
          className="absolute inset-y-0 left-0 rounded-full bg-border-strong"
          style={{ width: `${bufPct}%` }}
        />
        <div
          className="absolute inset-y-0 left-0 rounded-full bg-fg"
          style={{ width: `${pct}%` }}
        />
        <input
          type="range"
          min={0}
          max={duration || 0}
          step={0.01}
          value={current}
          onChange={onScrub}
          onPointerDown={() => {
            scrubbingRef.current = true;
          }}
          onPointerUp={() => {
            scrubbingRef.current = false;
          }}
          onPointerCancel={() => {
            scrubbingRef.current = false;
          }}
          className="absolute inset-0 w-full opacity-0 cursor-pointer [&::-webkit-slider-thumb]:w-3 [&::-webkit-slider-thumb]:h-3 [&::-webkit-slider-thumb]:appearance-none"
          aria-label="Seek"
        />
      </div>

      <span className="font-mono text-[11px] text-fg-muted tabular-nums shrink-0">
        {fmtTime(duration)}
      </span>

      <div className="shrink-0 border-l border-border-hairline pl-3">
        <PlaybackSpeedPicker value={speed} onChange={setSpeed} />
      </div>

      <div className="shrink-0 border-l border-border-hairline pl-3">
        <AudioOutputPicker audioEl={audioEl} />
      </div>

      <audio ref={setRef} src={src} preload="metadata" className="hidden" />
    </div>
  );
}

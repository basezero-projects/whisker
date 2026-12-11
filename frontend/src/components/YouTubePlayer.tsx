import { forwardRef, useEffect, useId, useImperativeHandle, useRef, useState } from "react";

const YOUTUBE_ORIGIN = "https://www.youtube.com";

export interface YouTubePlayerHandle {
  pause(): void;
  play(): void;
  seek(seconds: number): void;
}

interface Props {
  videoId: string;
  onReadyChange: (ready: boolean) => void;
  onTimeUpdate: (seconds: number) => void;
}

// The player is a plain cross-origin embed driven over postMessage, so no YouTube
// script ever runs in Whisker's origin (which is also the engine API's origin).
// The listening/command messages are what YouTube's own iframe API sends under
// the hood. They are not documented, so a YouTube change could break this.
export const YouTubePlayer = forwardRef<YouTubePlayerHandle, Props>(
  function YouTubePlayer({ videoId, onReadyChange, onTimeUpdate }, ref) {
    const iframeRef = useRef<HTMLIFrameElement | null>(null);
    const onReadyRef = useRef(onReadyChange);
    const onTimeRef = useRef(onTimeUpdate);
    const playerId = useId();
    const [error, setError] = useState<string | null>(null);
    const src = `${YOUTUBE_ORIGIN}/embed/${encodeURIComponent(videoId)}?enablejsapi=1&playsinline=1&rel=0&origin=${encodeURIComponent(window.location.origin)}`;

    useEffect(() => { onReadyRef.current = onReadyChange; }, [onReadyChange]);
    useEffect(() => { onTimeRef.current = onTimeUpdate; }, [onTimeUpdate]);

    const post = (message: Record<string, unknown>) => {
      iframeRef.current?.contentWindow?.postMessage(
        JSON.stringify({ ...message, id: playerId, channel: "widget" }),
        YOUTUBE_ORIGIN
      );
    };

    useImperativeHandle(ref, () => ({
      pause: () => post({ event: "command", func: "pauseVideo", args: [] }),
      play: () => post({ event: "command", func: "playVideo", args: [] }),
      seek: (seconds) => post({ event: "command", func: "seekTo", args: [Math.max(0, seconds), true] }),
    }), [playerId]);

    useEffect(() => {
      setError(null);
      onReadyRef.current(false);
      const receive = (event: MessageEvent<unknown>) => {
        if (event.origin !== YOUTUBE_ORIGIN) return;
        if (event.source !== iframeRef.current?.contentWindow) return;
        if (typeof event.data !== "string") return;
        let parsed: unknown;
        try {
          parsed = JSON.parse(event.data);
        } catch {
          return;
        }
        // JSON "null" and bare numbers parse fine but have no fields to read.
        if (typeof parsed !== "object" || parsed === null) return;
        const data = parsed as { event?: string; info?: { currentTime?: unknown } };
        if (data.event === "onReady") {
          setError(null);
          onReadyRef.current(true);
        } else if (data.event === "infoDelivery" || data.event === "initialDelivery") {
          const seconds = data.info?.currentTime;
          if (typeof seconds === "number" && Number.isFinite(seconds)) onTimeRef.current(seconds);
        } else if (data.event === "onError") {
          setError("This video is unavailable in the embedded player.");
          onReadyRef.current(false);
        }
      };
      window.addEventListener("message", receive);
      return () => {
        window.removeEventListener("message", receive);
        onReadyRef.current(false);
      };
    }, [videoId]);

    return (
      <div className="relative aspect-video overflow-hidden rounded-xl border border-border-hairline bg-black">
        <iframe
          ref={iframeRef}
          src={src}
          onLoad={() => post({ event: "listening" })}
          sandbox="allow-scripts allow-same-origin allow-presentation"
          referrerPolicy="strict-origin-when-cross-origin"
          allow="autoplay; encrypted-media; picture-in-picture"
          title="YouTube media player"
          className="h-full w-full border-0"
        />
        {error && (
          <div className="absolute inset-0 flex items-center justify-center bg-bg-deep p-6 text-center text-[13px] text-fg-muted">
            {error} Set the playhead time below to keep asking timestamped questions.
          </div>
        )}
      </div>
    );
  }
);

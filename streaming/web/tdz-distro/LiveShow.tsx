// "Watch live" page for TDZ Distribution: /live/:slug
// Goes in the TDZ Distro app at src/pages/LiveShow.tsx.
//
// The stream only starts when the fan presses "Enter the show", and ends when
// they leave, hide the tab for a few minutes, stop answering "Still watching?",
// or hit the show's time limit. Every running stream costs money, so nothing
// streams in the background.
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { findShow } from "@/config/stageverseShows";

const AWAY_MINUTES = 3;      // tab hidden this long ends the stream
const ASK_EVERY_MINUTES = 45; // "Still watching?" this often
const ANSWER_SECONDS = 60;    // no answer ends the stream

type EndReason = "left" | "away" | "idle" | "time_limit";

const endText: Record<EndReason, string> = {
  left: "You left the show.",
  away: "We paused your spot while you were away.",
  idle: "We paused your spot. Press to jump back in.",
  time_limit: "The show has ended. Thanks for coming.",
};

function isSafeStream(url: string) {
  try {
    return new URL(url).protocol === "https:";
  } catch {
    return false;
  }
}

export default function LiveShow() {
  const { slug } = useParams();
  const show = findShow(slug);
  const [live, setLive] = useState(false);
  const [asking, setAsking] = useState(false);
  const [ended, setEnded] = useState<EndReason | null>(null);
  const wrap = useRef<HTMLDivElement>(null);
  const timers = useRef<number[]>([]); // "Still watching?" timers
  const hardStop = useRef<number>();      // show time limit, never extended

  const clearTimers = () => {
    timers.current.forEach((t) => window.clearTimeout(t));
    timers.current = [];
  };
  const later = (fn: () => void, ms: number) => {
    timers.current.push(window.setTimeout(fn, ms));
  };

  const stop = useCallback((reason: EndReason) => {
    clearTimers();
    window.clearTimeout(hardStop.current);
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    setAsking(false);
    setLive(false); // unmounting the iframe closes the stream and frees the server
    setEnded(reason);
  }, []);

  const scheduleAsk = useCallback(() => {
    later(() => {
      setAsking(true);
      later(() => stop("idle"), ANSWER_SECONDS * 1000);
    }, ASK_EVERY_MINUTES * 60 * 1000);
  }, [stop]);

  const start = () => {
    if (!show || !isSafeStream(show.streamUrl)) return;
    // Stop the TDZ music player so it doesn't play over the show.
    document.querySelectorAll("audio").forEach((a) => a.pause());
    setEnded(null);
    setLive(true);
    hardStop.current = window.setTimeout(() => stop("time_limit"), (show.maxMinutes ?? 150) * 60 * 1000);
    scheduleAsk();
  };

  const stillHere = () => {
    clearTimers();
    setAsking(false);
    scheduleAsk();
  };

  useEffect(() => {
    if (!live) return;
    let away: number | undefined;
    const onVis = () => {
      window.clearTimeout(away);
      if (document.hidden) away = window.setTimeout(() => stop("away"), AWAY_MINUTES * 60 * 1000);
    };
    document.addEventListener("visibilitychange", onVis);
    return () => {
      document.removeEventListener("visibilitychange", onVis);
      window.clearTimeout(away);
    };
  }, [live, stop]);

  useEffect(() => () => {
    clearTimers();
    window.clearTimeout(hardStop.current);
  }, []);

  if (!show) {
    return (
      <main className="min-h-screen grid place-items-center bg-black text-white p-6 text-center">
        <div>
          <h1 className="text-3xl font-bold mb-2">Show not found</h1>
          <Link to="/discover" className="underline">Back to Discover</Link>
        </div>
      </main>
    );
  }

  const ready = isSafeStream(show.streamUrl);

  return (
    <main ref={wrap} className="fixed inset-0 bg-black text-white">
      {live ? (
        <>
          <iframe
            src={show.streamUrl}
            title={`${show.artist} live on StageVerse`}
            className="w-full h-full border-0 block"
            allow="autoplay; fullscreen; microphone; clipboard-read; clipboard-write; gamepad; xr-spatial-tracking"
            allowFullScreen
          />
          <div className="fixed top-3 right-3 z-10 flex gap-2">
            <Button
              variant="secondary"
              size="sm"
              onClick={() =>
                document.fullscreenElement
                  ? document.exitFullscreen()
                  : wrap.current?.requestFullscreen?.().catch(() => {})
              }
            >
              Full screen
            </Button>
            <Button variant="destructive" size="sm" onClick={() => stop("left")}>
              Leave show
            </Button>
          </div>
          {asking && (
            <div role="dialog" className="fixed bottom-6 left-1/2 -translate-x-1/2 z-20 bg-zinc-900 border border-zinc-700 rounded-lg p-4 text-center">
              <p className="mb-3">Still watching?</p>
              <Button onClick={stillHere}>I'm here</Button>
            </div>
          )}
        </>
      ) : (
        <section className="h-full grid place-items-center p-6 text-center bg-[radial-gradient(ellipse_at_50%_110%,rgba(46,107,255,0.3),transparent_60%)]">
          <div className="max-w-xl">
            <p className="text-red-500 text-sm tracking-[0.3em] uppercase mb-2">Live</p>
            <h1 className="text-5xl md:text-7xl font-black uppercase leading-none">{show.artist}</h1>
            <p className="text-sky-200 uppercase tracking-[0.2em] text-sm mt-3 mb-8">{show.title}</p>
            <Button size="lg" className="bg-red-600 hover:bg-red-500 text-white px-10" disabled={!ready} onClick={start}>
              {ended ? "Back to the show" : "Enter the show"}
            </Button>
            <p className="text-zinc-400 text-sm mt-5">
              {!ready
                ? "This show isn't streaming yet."
                : ended
                  ? endText[ended]
                  : "Plays right here in your browser. No download. Headphones on, best on Wi-Fi."}
            </p>
          </div>
        </section>
      )}
    </main>
  );
}

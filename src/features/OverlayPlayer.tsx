import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import { api } from '../api/client';
import type { OverlayBox, OverlayFrame, OverlayTimeline, Summary } from '../api/schemas';
import { useContent } from '../content/context';
import { formatMediaTime } from '../lib/time';
import { useResource } from '../lib/useResource';
import { directionEnd } from './geometry';
import { StatusMessage } from '../components/StatusMessage';

const MARKER_GLYPH: Record<string, string> = {
  ENTERED_QUEUE: '+', REACHED_SERVICE: '✓', LEFT_UNSERVED: '×', LOST: '?',
};

function hatchPattern(ctx: CanvasRenderingContext2D): CanvasPattern | string {
  const tile = document.createElement('canvas');
  tile.width = 10;
  tile.height = 10;
  const tctx = tile.getContext('2d');
  if (!tctx) return 'rgba(42, 224, 155, 0.28)';
  tctx.strokeStyle = 'rgba(138, 255, 204, 0.72)';
  tctx.lineWidth = 2;
  tctx.beginPath();
  tctx.moveTo(0, 10);
  tctx.lineTo(10, 0);
  tctx.stroke();
  return ctx.createPattern(tile, 'repeat') ?? 'rgba(42, 224, 155, 0.28)';
}

function nearestFrame(frames: readonly OverlayFrame[], current: number): OverlayFrame | undefined {
  let best: OverlayFrame | undefined;
  let gap = 0.65;
  for (const frame of frames) {
    const delta = Math.abs(frame.seconds - current);
    if (delta <= gap) {
      gap = delta;
      best = frame;
    }
  }
  return best;
}

function drawPolygonAndLine(
  ctx: CanvasRenderingContext2D, overlay: OverlayTimeline, width: number, height: number,
): void {
  if (overlay.roiPolygon.length >= 3) {
    ctx.beginPath();
    overlay.roiPolygon.forEach((p, i) => {
      if (i === 0) ctx.moveTo(p.x * width, p.y * height);
      else ctx.lineTo(p.x * width, p.y * height);
    });
    ctx.closePath();
    ctx.fillStyle = 'rgba(75, 235, 181, 0.16)';
    ctx.fill();
    ctx.strokeStyle = '#8affcc';
    ctx.lineWidth = 2;
    ctx.stroke();
  }
  const { a, b } = overlay.exitLine;
  const end = directionEnd(overlay.exitLine);
  ctx.strokeStyle = '#ffe08c';
  ctx.lineWidth = 3;
  ctx.beginPath();
  ctx.moveTo(a.x * width, a.y * height);
  ctx.lineTo(b.x * width, b.y * height);
  ctx.moveTo(((a.x + b.x) / 2) * width, ((a.y + b.y) / 2) * height);
  ctx.lineTo(end.x * width, end.y * height);
  ctx.stroke();
}

function drawTrackBoxes(
  ctx: CanvasRenderingContext2D, boxes: readonly OverlayBox[], width: number, height: number,
): void {
  const pattern = hatchPattern(ctx);
  for (const box of boxes) {
    const bx = box.x1 * width;
    const by = box.y1 * height;
    const bw = (box.x2 - box.x1) * width;
    const bh = (box.y2 - box.y1) * height;
    ctx.save();
    if (box.inQueue) {
      ctx.fillStyle = pattern;
      ctx.fillRect(bx, by, bw, bh);
      ctx.strokeStyle = '#4bffb5';
      ctx.lineWidth = 3;
    } else {
      ctx.setLineDash([6, 4]);
      ctx.strokeStyle = '#ffe08c';
      ctx.lineWidth = 2;
    }
    ctx.strokeRect(bx, by, bw, bh);
    ctx.setLineDash([]);
    const tag = box.inQueue ? `#${box.trackId} IN` : `#${box.trackId}`;
    ctx.font = '600 12px system-ui, sans-serif';
    ctx.fillStyle = '#0e2226';
    ctx.fillRect(bx, Math.max(by - 18, 0), ctx.measureText(tag).width + 8, 18);
    ctx.fillStyle = box.inQueue ? '#9cffd9' : '#ffe08c';
    ctx.fillText(tag, bx + 4, Math.max(by - 5, 13));
    ctx.restore();
  }
}

function drawOverlay(
  canvas: HTMLCanvasElement, overlay: OverlayTimeline, seconds: number, showBoxes: boolean,
): void {
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  const { width, height } = canvas;
  ctx.clearRect(0, 0, width, height);
  ctx.save();
  drawPolygonAndLine(ctx, overlay, width, height);
  const frame = showBoxes ? nearestFrame(overlay.frames, seconds) : undefined;
  if (frame?.usable) drawTrackBoxes(ctx, frame.boxes, width, height);
  ctx.restore();
}

function OverlayControls({ playing, togglePlay, seek, seconds, showBoxes, toggleBoxes, rate, changeRate }: {
  readonly playing: boolean; readonly togglePlay: () => void; readonly seek: (next: number) => void;
  readonly seconds: number; readonly showBoxes: boolean; readonly toggleBoxes: (next: boolean) => void;
  readonly rate: number; readonly changeRate: (next: number) => void;
}): ReactNode {
  const { t } = useContent();
  return <div className="actions overlay-controls">
    <button type="button" onClick={togglePlay}>{t(playing ? 'overlay.pause' : 'overlay.play')}</button>
    <button type="button" onClick={() => seek(seconds - 0.5)}>{t('overlay.stepBack')}</button>
    <button type="button" onClick={() => seek(seconds + 0.5)}>{t('overlay.stepForward')}</button>
    <label className="inline-toggle">
      <input type="checkbox" checked={showBoxes} onChange={(e) => toggleBoxes(e.target.checked)} />
      {t('overlay.toggleBoxes')}
    </label>
    <label>{t('overlay.speed')}
      <select value={rate} onChange={(e) => changeRate(Number(e.target.value))}>
        {[0.5, 1, 2].map((v) => <option key={v} value={v}>{t('start.speedValue', { n: v })}</option>)}
      </select>
    </label>
  </div>;
}

function MarkerBar({ events, duration, seek }: {
  readonly events: OverlayTimeline['events']; readonly duration: number; readonly seek: (next: number) => void;
}): ReactNode {
  const { t } = useContent();
  return <div className="marker-bar" aria-label={t('overlay.markers')}>
    {events.map((ev, index) => <button key={`${ev.mediaSeconds}-${ev.outcome}-${index}`}
      type="button" className="marker-pin"
      style={{ left: `${Math.min(98, Math.max(0, (ev.mediaSeconds / duration) * 100))}%` }}
      title={`${formatMediaTime(ev.mediaSeconds)} · ${t(`events.${ev.outcome}`)}`}
      onClick={() => seek(ev.mediaSeconds)}>
      <span aria-hidden="true">{MARKER_GLYPH[ev.outcome] ?? '•'}</span>
      <span className="visually-hidden">{`${formatMediaTime(ev.mediaSeconds)} ${t(`events.${ev.outcome}`)}`}</span>
    </button>)}
  </div>;
}

function OverlayTable({ overlay, seek }: {
  readonly overlay: OverlayTimeline; readonly seek: (next: number) => void;
}): ReactNode {
  const { t, formatNumber } = useContent();
  if (overlay.events.length === 0) return <p>{t('events.empty')}</p>;
  return <>
    {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- keyboard access to a scroll region */}
    <div className="scroll-table" role="region" tabIndex={0} aria-label={t('overlay.table')}>
      <table><thead><tr>
        <th scope="col">{t('history.clipTime')}</th>
        <th scope="col">{t('adjust.outcome')}</th>
        <th scope="col">{t('overlay.activeAtTime')}</th>
      </tr></thead><tbody>
        {overlay.events.map((ev, index) => {
          const snap = nearestFrame(overlay.frames, ev.mediaSeconds);
          return <tr key={`${ev.mediaSeconds}-${index}`}>
            <td><button type="button" onClick={() => seek(ev.mediaSeconds)}>
              {formatMediaTime(ev.mediaSeconds)}</button></td>
            <td>{t(`events.${ev.outcome}`)}</td>
            <td>{formatNumber(snap?.boxes.length ?? 0)}</td>
          </tr>;
        })}
      </tbody></table>
    </div>
  </>;
}

function refreshToken(summary?: Summary): number {
  const seconds = summary?.mediaSeconds ?? 0;
  return summary?.status === 'RUNNING' ? seconds : seconds + 100_000;
}

function OverlayStage({ overlay, videoRef, canvasRef, onTime, onEnded, onSeeked, onError }: {
  readonly overlay: OverlayTimeline;
  readonly videoRef: React.RefObject<HTMLVideoElement | null>;
  readonly canvasRef: React.RefObject<HTMLCanvasElement | null>;
  readonly onTime: (t: number) => void;
  readonly onEnded: () => void;
  readonly onSeeked: (t: number) => void;
  readonly onError: () => void;
}): ReactNode {
  return <div className="overlay-stage" style={{ aspectRatio: `${overlay.width} / ${overlay.height}` }}>
    <video ref={videoRef} src={api.videoUrl(overlay.clipId)} preload="metadata" playsInline muted
      onTimeUpdate={(e) => onTime(e.currentTarget.currentTime)}
      onEnded={onEnded} onSeeked={(e) => onSeeked(e.currentTarget.currentTime)} onError={onError} />
    <canvas ref={canvasRef} width={overlay.width} height={overlay.height} aria-hidden="true" />
  </div>;
}

function useVideoPlayback(videoRef: React.RefObject<HTMLVideoElement | null>) {
  const [playing, setPlaying] = useState(false);
  const [failed, setFailed] = useState(false);
  const [rate, setRate] = useState(1);
  const stopPlaying = (): void => setPlaying(false);
  const failedToPlay = (): void => { setPlaying(false); setFailed(true); };
  const togglePlay = (): void => {
    const video = videoRef.current;
    if (!video) return;
    if (playing) {
      video.pause();
      stopPlaying();
      return;
    }
    setFailed(false);
    video.playbackRate = rate;
    void video.play().then(() => setPlaying(true), failedToPlay);
  };
  const changeRate = (value: number): void => {
    setRate(value);
    if (videoRef.current) videoRef.current.playbackRate = value;
  };
  return { playing, failed, rate, stopPlaying, failedToPlay, togglePlay, changeRate };
}

export function OverlayPlayer({ id, summary }: { readonly id: string; readonly summary?: Summary }): ReactNode {
  const { t, formatNumber } = useContent();
  const overlayRes = useResource(
    id ? (signal) => api.overlay(id, signal) : null, id, refreshToken(summary),
  );
  const overlay = overlayRes.data;
  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const playback = useVideoPlayback(videoRef);
  const [seconds, setSeconds] = useState(0);
  const [showBoxes, setShowBoxes] = useState(true);
  const paint = useCallback((at: number): void => {
    if (canvasRef.current && overlay) drawOverlay(canvasRef.current, overlay, at, showBoxes);
  }, [overlay, showBoxes]);
  useEffect(() => { paint(seconds); }, [paint, seconds]);
  if (!id || !overlay) return null;

  const duration = Math.max(overlay.durationSeconds, overlay.frames.at(-1)?.seconds ?? 1, 0.5);
  const seek = (next: number): void => {
    const clamped = Math.min(Math.max(next, 0), duration);
    setSeconds(clamped);
    if (videoRef.current) videoRef.current.currentTime = clamped;
    paint(clamped);
  };
  const onKey = (e: KeyboardEvent<HTMLDivElement>): void => {
    const k = e.key.toLowerCase();
    if (k === ' ') { e.preventDefault(); playback.togglePlay(); }
    else if (k === 'arrowleft') { e.preventDefault(); seek(seconds - 0.5); }
    else if (k === 'arrowright') { e.preventDefault(); seek(seconds + 0.5); }
    else if (k === 'o') { e.preventDefault(); setShowBoxes((v) => !v); }
  };
  const boxes = nearestFrame(overlay.frames, seconds)?.boxes ?? [];
  return <section className="surface" aria-label={t('overlay.title')}>
    <h2>{t('overlay.title')}</h2><p>{t('overlay.legend')}</p>
    {/* eslint-disable-next-line jsx-a11y/no-static-element-interactions -- keyboard media region */}
    <div className="overlay-region" onKeyDown={onKey}>
      <OverlayStage overlay={overlay} videoRef={videoRef} canvasRef={canvasRef}
        onTime={setSeconds} onEnded={playback.stopPlaying} onSeeked={paint} onError={playback.failedToPlay} />
      {playback.failed ? <StatusMessage kind="error">{t('overlay.playbackError')}</StatusMessage> : null}
      <OverlayControls playing={playback.playing} togglePlay={playback.togglePlay} seek={seek} seconds={seconds}
        showBoxes={showBoxes} toggleBoxes={setShowBoxes} rate={playback.rate} changeRate={playback.changeRate} />
      <label className="scrubber-label">{t('overlay.position', { time: formatMediaTime(seconds) })}
        <input type="range" min={0} max={duration} step={0.1} value={Math.min(seconds, duration)}
          onChange={(e) => seek(e.currentTarget.valueAsNumber)} />
      </label>
      <MarkerBar events={overlay.events} duration={duration} seek={seek} />
      <p>{t('overlay.frameStats', {
        time: formatMediaTime(seconds), tracks: formatNumber(boxes.length),
        inQueue: formatNumber(boxes.filter((b) => b.inQueue).length),
      })}</p>
    </div><OverlayTable overlay={overlay} seek={seek} /></section>;
}

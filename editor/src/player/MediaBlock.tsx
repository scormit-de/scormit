// Video/Audio im Player (Stufe 9a): native Bedienelemente, Untertitel (WebVTT),
// aufklappbares Transkript. Erledigt bei 90 % abgespielt oder geöffnetem Transkript.
import { useRef } from 'react';
import type { Block } from '../types';
import { MathText } from '../math/MathText';
import { mediaSrc, type PackageContent } from './content';

export interface MediaData {
  kind: 'video' | 'audio';
  media: string;
  title: string;
  poster?: string;
  tracks?: { media: string; lang: string; label: string; kind?: 'subtitles' | 'captions' }[];
  transcript?: string;
  caption?: string;
  credit?: string;
}

export const PLAYED_SHARE = 0.9;

export function Transcript({ text, onOpen }: { text: string; onOpen?: () => void }) {
  return (
    <details className="sc-transcript" onToggle={(e) => { if ((e.currentTarget as HTMLDetailsElement).open) onOpen?.(); }}>
      <summary>Transkript</summary>
      {text.split(/\n\s*\n/).map((p, i) => <p key={i}><MathText text={p.trim()} /></p>)}
    </details>
  );
}

export function MediaBlock({ block, content, onDone }: { block: Block; content: PackageContent; onDone: (id: string) => void }) {
  const d = block.data as unknown as MediaData;
  const reported = useRef(false);
  const done = () => {
    if (reported.current) return;
    reported.current = true;
    onDone(block.id);
  };
  const src = mediaSrc(content, d.media);
  const onTime = (e: React.SyntheticEvent<HTMLMediaElement>) => {
    const el = e.currentTarget;
    if (el.duration > 0 && el.currentTime / el.duration >= PLAYED_SHARE) done();
  };
  const tracks = (d.tracks ?? []).map((t, i) => {
    const tsrc = mediaSrc(content, t.media);
    return tsrc ? <track key={t.media} kind={t.kind ?? 'subtitles'} src={tsrc} srcLang={t.lang} label={t.label} default={i === 0} /> : null;
  });

  return (
    <figure className="sc-media">
      <p className="sc-media-title">{d.title}</p>
      {!src ? (
        <div className="sc-missing">{d.kind === 'video' ? 'Video fehlt' : 'Audio fehlt'}</div>
      ) : d.kind === 'video' ? (
        <video controls preload="metadata" playsInline src={src} poster={mediaSrc(content, d.poster)}
               aria-label={d.title} onTimeUpdate={onTime} onEnded={done}>
          {tracks}
        </video>
      ) : (
        <audio controls preload="metadata" src={src} aria-label={d.title} onTimeUpdate={onTime} onEnded={done} />
      )}
      {d.transcript && <Transcript text={d.transcript} onOpen={done} />}
      {(d.caption || d.credit) && (
        <figcaption>
          <MathText text={d.caption} />
          {d.credit && <small className="sc-credit">{d.credit}</small>}
        </figcaption>
      )}
    </figure>
  );
}

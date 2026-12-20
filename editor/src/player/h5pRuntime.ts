// h5p-standalone im Player (Stufe 5.3, Vorgaben V2, V3, V7 aus dem Spike).
//
// - V2: frame.bundle.js überschreibt window.H5PStandalone nach dem ersten Inhalt →
//   Konstruktor vor dem ersten Laden merken; Inhalte nacheinander laden.
// - V7: nur absolute Adressen übergeben (aus location.href).
// - V3: xAPI über die Erweiterung h5p-local-content-id zuordnen; Unteraufgaben
//   (context.contextActivities.parent) übergehen.

export interface XapiResult {
  verb: 'answered' | 'completed';
  raw: number | null;
  max: number | null;
  success: boolean | null;
}

type Listener = (r: XapiResult) => void;

interface StandaloneCtor {
  new (el: HTMLElement, options: Record<string, unknown>): Promise<unknown>;
}

const listeners = new Map<string, Listener>();
let Ctor: StandaloneCtor | null = null;
let queue: Promise<unknown> = Promise.resolve();
let dispatcherBound = false;

const abs = (p: string) => new URL(p, window.location.href).href.replace(/\/$/, '');

/** Kennung, unter der H5P den Inhalt führt (eindeutig je Block). */
export function h5pId(blockId: string): string {
  return `b${blockId.replace(/-/g, '').slice(0, 16)}`;
}

function bindDispatcher() {
  if (dispatcherBound) return;
  const H5P = (window as unknown as { H5P?: { externalDispatcher?: { on(e: string, cb: (ev: unknown) => void): void } } }).H5P;
  if (!H5P?.externalDispatcher) return;
  dispatcherBound = true;
  H5P.externalDispatcher.on('xAPI', (ev) => {
    const st = (ev as { data?: { statement?: Record<string, any> } }).data?.statement;
    if (!st) return;
    if (st.context?.contextActivities?.parent) return; // Unteraufgabe
    const verb = String(st.verb?.id ?? '').split('/').pop();
    if (verb !== 'answered' && verb !== 'completed') return;
    const id = st.object?.definition?.extensions?.['http://h5p.org/x-api/h5p-local-content-id'];
    const listener = listeners.get(String(id));
    if (!listener) return;
    const score = st.result?.score;
    listener({
      verb,
      raw: typeof score?.raw === 'number' ? score.raw : null,
      max: typeof score?.max === 'number' ? score.max : null,
      success: typeof st.result?.success === 'boolean' ? st.result.success : null,
    });
  });
}

export function available(): boolean {
  return Boolean(Ctor ?? (window as unknown as { H5PStandalone?: { H5P?: unknown } }).H5PStandalone?.H5P);
}

/** Inhalt in ``el`` laden (nacheinander, damit h5p-standalone nicht durcheinanderkommt). */
export function load(el: HTMLElement, blockId: string, contentId: string, base: string,
  onResult: Listener, previousState?: string): Promise<void> {
  if (!Ctor) Ctor = (window as unknown as { H5PStandalone: { H5P: StandaloneCtor } }).H5PStandalone.H5P;
  const id = h5pId(blockId);
  listeners.set(id, onResult);
  const options: Record<string, unknown> = {
    id,
    embedType: 'div',
    h5pJsonPath: abs(`${base}/content/${contentId}`),
    librariesPath: abs(`${base}/libraries`),
    frameJs: abs('h5p-standalone/frame.bundle.js'),
    frameCss: abs('h5p-standalone/styles/h5p.css'),
    frame: false, copyright: false, export: false, embed: false, icon: false, fullScreen: true,
  };
  if (previousState) {
    options.contentUserData = [{ dataType: 'state', previousState, subContentId: '*' }];
    options.saveFreq = false;
  }
  const run = queue.then(() => new Ctor!(el, options)).then(() => bindDispatcher());
  queue = run.catch(() => undefined);
  return run as Promise<void>;
}

/** Aktueller innerer Zustand eines Inhalts (für SCORM 2004, 5.6). */
export function currentState(blockId: string): string | null {
  const H5P = (window as unknown as { H5P?: { instances?: Array<{ contentId?: string; getCurrentState?: () => unknown }> } }).H5P;
  const inst = H5P?.instances?.find((i) => String(i.contentId) === h5pId(blockId));
  try {
    const state = inst?.getCurrentState?.();
    return state ? JSON.stringify(state) : null;
  } catch {
    return null;
  }
}

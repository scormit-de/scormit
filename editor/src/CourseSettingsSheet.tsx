// Kurseinstellungen (Stufe 8: Lücke geschlossen – bisher nur über API/MCP):
// Beschreibung, Sprache, Navigation, Abschluss, Bestehensgrenze, Hauptfarbe, Schrift.
import { useId, useState } from 'react';
import { api, ApiError } from './api';
import { BottomSheet } from './BottomSheet';
import type { CourseDoc, CourseEnvelope } from './types';

interface Props {
  base: string;
  course: CourseDoc;
  readOnly: boolean;
  onSaved: (env: CourseEnvelope) => void;
  onClose: () => void;
}

const FONTS = [
  { value: 'system', label: 'Systemschrift' },
  { value: 'atkinson-hyperlegible', label: 'Atkinson Hyperlegible (gut lesbar)' },
  { value: 'open-sans', label: 'Open Sans' },
  { value: 'andika', label: 'Andika (für Leseanfänger)' },
];

/** Kontrast der Hauptfarbe gegen Weiß (WCAG). */
export function contrastWithWhite(hex: string): number {
  const c = (i: number) => {
    const v = parseInt(hex.slice(i, i + 2), 16) / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  const l = 0.2126 * c(1) + 0.7152 * c(3) + 0.0722 * c(5);
  return 1.05 / (l + 0.05);
}

export function CourseSettingsSheet({ base, course, readOnly, onSaved, onClose }: Props) {
  const id = useId();
  const [description, setDescription] = useState(course.description ?? '');
  const [language, setLanguage] = useState(course.language);
  const [settings, setSettings] = useState(course.settings);
  const [theme, setTheme] = useState(course.theme);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ratio = /^#[0-9a-fA-F]{6}$/.test(theme.primaryColor) ? contrastWithWhite(theme.primaryColor) : 0;

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const env = await api<CourseEnvelope>(base, {
        method: 'PATCH',
        ifMatch: course.revision,
        body: { description: description.trim(), language, settings, theme },
      });
      onSaved(env);
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <BottomSheet open full title="Kurseinstellungen" onClose={onClose} testId="course-settings"
                 footer={!readOnly && (
                   <button type="button" className="btn btn-primary w-100" disabled={busy} onClick={save}>Speichern</button>
                 )}>
      <div className="mb-3">
        <label className="form-label" htmlFor={`${id}-desc`}>Beschreibung</label>
        <textarea id={`${id}-desc`} className="form-control" rows={2} maxLength={2000} value={description} readOnly={readOnly}
                  onChange={(e) => setDescription(e.target.value)} />
      </div>
      <div className="mb-3">
        <label className="form-label" htmlFor={`${id}-lang`}>Sprache des Kurses</label>
        <select id={`${id}-lang`} className="form-select" value={language} disabled={readOnly} onChange={(e) => setLanguage(e.target.value)}>
          <option value="de">Deutsch</option>
          <option value="en">Englisch</option>
          <option value="fr">Französisch</option>
          <option value="es">Spanisch</option>
          <option value="tr">Türkisch</option>
          <option value="uk">Ukrainisch</option>
          <option value="ar">Arabisch</option>
        </select>
      </div>

      <fieldset className="mb-3">
        <legend className="form-label fs-6">Lektionen freigeben</legend>
        {[['free', 'Alle Lektionen frei wählbar'], ['sequential', 'Nacheinander: die nächste erst nach der vorherigen']].map(([v, label]) => (
          <div className="form-check" key={v}>
            <input className="form-check-input" type="radio" id={`${id}-nav-${v}`} name={`${id}-nav`} checked={settings.navigation === v}
                   disabled={readOnly} onChange={() => setSettings({ ...settings, navigation: v })} />
            <label className="form-check-label" htmlFor={`${id}-nav-${v}`}>{label}</label>
          </div>
        ))}
      </fieldset>

      <fieldset className="mb-3">
        <legend className="form-label fs-6">Abgeschlossen, wenn …</legend>
        {[['allLessons', 'alle Blöcke erledigt sind'], ['passingScore', 'die Bestehensgrenze erreicht ist']].map(([v, label]) => (
          <div className="form-check" key={v}>
            <input className="form-check-input" type="radio" id={`${id}-done-${v}`} name={`${id}-done`} checked={settings.completion === v}
                   disabled={readOnly} onChange={() => setSettings({ ...settings, completion: v })} />
            <label className="form-check-label" htmlFor={`${id}-done-${v}`}>{label}</label>
          </div>
        ))}
      </fieldset>

      <div className="mb-3">
        <label className="form-label" htmlFor={`${id}-pass`}>Bestehensgrenze in Prozent</label>
        <input id={`${id}-pass`} className="form-control" type="number" inputMode="numeric" min={0} max={100}
               value={settings.passingScore} readOnly={readOnly} aria-describedby={`${id}-pass-help`}
               onChange={(e) => setSettings({ ...settings, passingScore: Math.max(0, Math.min(100, Number(e.target.value) || 0)) })} />
        <div id={`${id}-pass-help`} className="form-text">0 = ohne Bewertung: gemeldet wird nur „abgeschlossen“, nie „bestanden“.</div>
      </div>

      <div className="row g-2 mb-3">
        <div className="col-6">
          <label className="form-label" htmlFor={`${id}-color`}>Hauptfarbe</label>
          <input id={`${id}-color`} className="form-control form-control-color w-100" type="color" value={theme.primaryColor}
                 disabled={readOnly} onChange={(e) => setTheme({ ...theme, primaryColor: e.target.value })} />
        </div>
        <div className="col-6">
          <label className="form-label" htmlFor={`${id}-font`}>Schrift</label>
          <select id={`${id}-font`} className="form-select" value={theme.font} disabled={readOnly}
                  onChange={(e) => setTheme({ ...theme, font: e.target.value })}>
            {FONTS.map((f) => <option key={f.value} value={f.value}>{f.label}</option>)}
          </select>
        </div>
      </div>
      {ratio > 0 && ratio < 4.5 && (
        <p className="small text-warning-emphasis" role="status">
          Wenig Kontrast zu Weiß ({ratio.toFixed(1).replace('.', ',')} : 1); Knöpfe bekommen dann schwarze Schrift.
        </p>
      )}
      {error && <div className="alert alert-danger small" role="alert">{error}</div>}
    </BottomSheet>
  );
}

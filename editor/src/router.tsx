// Kleiner Router über die History-API: /dashboard (Kursliste), /editor/kurs/<id> (Editor).
// Alle anderen Seiten (Profil, Admin) sind normale Serverseiten.
import { useEffect, useState, type AnchorHTMLAttributes } from 'react';

const listeners = new Set<() => void>();

export function navigate(path: string) {
  window.history.pushState({}, '', path);
  listeners.forEach((l) => l());
  window.scrollTo(0, 0);
}

export function usePath(): string {
  const [path, setPath] = useState(window.location.pathname);
  useEffect(() => {
    const update = () => setPath(window.location.pathname);
    listeners.add(update);
    window.addEventListener('popstate', update);
    return () => {
      listeners.delete(update);
      window.removeEventListener('popstate', update);
    };
  }, []);
  return path;
}

export function Link({ href, onClick, ...rest }: AnchorHTMLAttributes<HTMLAnchorElement> & { href: string }) {
  return (
    <a
      href={href}
      onClick={(e) => {
        onClick?.(e);
        if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        e.preventDefault();
        navigate(href);
      }}
      {...rest}
    />
  );
}

const COURSE = /^\/editor\/kurs\/([0-9a-f-]{36})\/?$/;

export function courseIdFrom(path: string): string | null {
  const m = path.match(COURSE);
  return m ? m[1] : null;
}

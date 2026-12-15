import { StrictMode, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import Markdown from 'react-markdown';
import { Check, Monitor, Moon, Sun } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Kbd } from '@/components/ui/kbd';
import { Label } from '@/components/ui/label';
import { cn } from '@/lib/utils';
import type { components } from './api';
import './style.css';

type Theme = 'auto' | 'light' | 'dark';
const THEMES: Theme[] = ['auto', 'light', 'dark'];
const THEME_ICON = { auto: Monitor, light: Sun, dark: Moon };
const prefersDark = window.matchMedia('(prefers-color-scheme: dark)');

function applyTheme(t: Theme) {
  document.documentElement.classList.toggle(
    'dark',
    t === 'dark' || (t === 'auto' && prefersDark.matches),
  );
}

function useTheme() {
  const [theme, setTheme] = useState<Theme>(() => {
    const saved = localStorage.getItem('theme');
    return THEMES.find((t) => t === saved) ?? 'auto';
  });
  useEffect(() => {
    const apply = () => applyTheme(theme);
    apply();
    localStorage.setItem('theme', theme);
    prefersDark.addEventListener('change', apply);
    return () => prefersDark.removeEventListener('change', apply);
  }, [theme]);
  return [
    theme,
    () => setTheme(THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length]),
  ] as const;
}

type News = components['schemas']['News'];
type NewsSummary = components['schemas']['NewsSummary'];

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, init);
  const body = await res.json();
  if (!res.ok)
    throw new Error(
      typeof body.detail === 'string'
        ? body.detail
        : JSON.stringify(body.detail),
    );
  return body;
}

function App() {
  const [labels, setLabels] = useState<string[]>([]);
  const [list, setList] = useState<NewsSummary[]>([]);
  const [unlabeledOnly, setUnlabeledOnly] = useState(true);
  const [current, setCurrent] = useState<News | null>(null);
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const [status, setStatus] = useState('');
  const [theme, cycleTheme] = useTheme();
  const ThemeIcon = THEME_ICON[theme];
  const [log, setLog] = useState<string[]>([]);
  const [training, setTraining] = useState(false);

  const fail = (e: Error) => setStatus(`Error: ${e.message}`);
  const fetchList = () =>
    api<NewsSummary[]>(`/news?unlabeled=${unlabeledOnly}`);

  useEffect(() => {
    api<string[]>('/labels').then(setLabels).catch(fail);
    api<{ running: boolean }>('/train')
      .then((s) => s.running && watchTraining())
      .catch(fail);
  }, []);

  useEffect(() => {
    fetchList().then(setList).catch(fail);
  }, [unlabeledOnly]);

  const open = async (id: string) => {
    const news = await api<News>(`/news/${id}`);
    setCurrent(news);
    setChecked(new Set(news.labels));
  };

  const toggle = (label: string) =>
    setChecked((prev) => {
      const next = new Set(prev);
      if (!next.delete(label)) next.add(label);
      return next;
    });

  /** Save labels, then open the next item below this one that is still in the list. */
  const saveAndNext = async () => {
    if (!current) return;
    await api<News>(`/news/${current.id}/labels`, {
      method: 'PUT',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify([...checked]),
    });
    const fresh = await fetchList();
    const after = list.slice(list.findIndex((n) => n.id === current.id) + 1);
    const next = after.find((n) => fresh.some((f) => f.id === n.id));
    setList(fresh);
    if (next) await open(next.id);
    else setCurrent(null);
    setStatus(`Saved #${current.id}`);
  };

  const importNews = async () => {
    const { imported } = await api<{ imported: number }>('/import', {
      method: 'POST',
    });
    setList(await fetchList());
    setStatus(`Imported ${imported} announcements`);
  };

  const watchTraining = () => {
    setTraining(true);
    setLog([]);
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    const ws = new WebSocket(`${proto}://${location.host}/api/train/ws`);
    ws.onmessage = (e) => setLog((prev) => [...prev, e.data]);
    ws.onclose = () => setTraining(false);
  };

  const startTraining = async () => {
    await api('/train', { method: 'POST' });
    watchTraining();
  };

  // 1-9 toggle labels, Enter saves and moves on.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!current || e.metaKey || e.ctrlKey || e.altKey) return;
      const n = Number(e.key);
      if (n >= 1 && n <= labels.length) toggle(labels[n - 1]);
      // Radix checkboxes are <button role="checkbox"> and ignore Enter, so only skip real buttons.
      else if (
        e.key === 'Enter' &&
        !(e.target instanceof HTMLButtonElement && e.target.role !== 'checkbox')
      )
        saveAndNext().catch(fail);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const groups = Map.groupBy(labels, (l) => l.slice(0, l.lastIndexOf('.')));

  return (
    <div className="flex h-dvh flex-col">
      <header className="flex items-center gap-2 border-b px-4 py-2">
        <h1 className="mr-4 font-semibold">model-training</h1>
        <Button variant="outline" onClick={() => importNews().catch(fail)}>
          Import news.jsonl
        </Button>
        <Button onClick={() => startTraining().catch(fail)} disabled={training}>
          {training ? 'Training…' : 'Train'}
        </Button>
        <span role="status" className="ml-2 text-sm text-muted-foreground">
          {status}
        </span>
        <Button
          variant="ghost"
          size="icon"
          className="ml-auto"
          onClick={cycleTheme}
          aria-label={`Theme: ${theme} (click to change)`}
          title={`Theme: ${theme}`}
        >
          <ThemeIcon />
        </Button>
      </header>

      <main className="grid min-h-0 flex-1 grid-cols-[22rem_1fr]">
        <nav className="overflow-y-auto border-r p-2">
          <div className="flex items-center gap-2 p-2">
            <Checkbox
              id="unlabeled-only"
              checked={unlabeledOnly}
              onCheckedChange={(v) => setUnlabeledOnly(v === true)}
            />
            <Label htmlFor="unlabeled-only">
              Unlabeled only ({list.length})
            </Label>
          </div>
          <ul>
            {list.map((n) => (
              <li key={n.id}>
                <button
                  className={cn(
                    'flex w-full gap-2 rounded-md p-2 text-left text-sm hover:bg-muted',
                    n.id === current?.id && 'bg-muted font-medium',
                  )}
                  onClick={() => open(n.id).catch(fail)}
                >
                  <Check
                    aria-label={n.labeled ? 'labeled' : undefined}
                    className={cn(
                      'mt-0.5 size-4 shrink-0',
                      !n.labeled && 'invisible',
                    )}
                  />
                  {n.title}
                </button>
              </li>
            ))}
          </ul>
        </nav>

        <section className="overflow-y-auto px-6 pb-6">
          {current ? (
            <>
              <div className="sticky top-0 space-y-3 border-b bg-background py-4">
                <h2 className="text-lg font-semibold">{current.title}</h2>
                <div className="flex flex-wrap items-end gap-6">
                  {[...groups].map(([group, items]) => (
                    <fieldset key={group} className="space-y-2">
                      <legend className="mb-2 text-xs text-muted-foreground">
                        {group}
                      </legend>
                      <div className="flex flex-wrap gap-4">
                        {items.map((l) => (
                          <div key={l} className="flex items-center gap-2">
                            <Checkbox
                              id={l}
                              checked={checked.has(l)}
                              onCheckedChange={() => toggle(l)}
                            />
                            <Label htmlFor={l}>
                              {l.slice(group.length + 1)}
                              {labels.indexOf(l) < 9 && (
                                <Kbd>{labels.indexOf(l) + 1}</Kbd>
                              )}
                            </Label>
                          </div>
                        ))}
                      </div>
                    </fieldset>
                  ))}
                  <Button
                    className="ml-auto"
                    onClick={() => saveAndNext().catch(fail)}
                  >
                    Save &amp; next <Kbd>Enter</Kbd>
                  </Button>
                </div>
              </div>
              <article className="prose max-w-none pt-4 dark:prose-invert">
                <Markdown>{current.content}</Markdown>
              </article>
            </>
          ) : (
            <p className="pt-6 text-muted-foreground">
              Pick an announcement from the list.
            </p>
          )}
          {log.length > 0 && (
            <pre className="mt-6 whitespace-pre-wrap rounded-md bg-muted p-3 text-sm">
              {log.join('\n')}
            </pre>
          )}
        </section>
      </main>
    </div>
  );
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);

import { StrictMode, useCallback, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import Markdown from 'react-markdown';
import {
  Ban,
  Check,
  ChevronLeft,
  ChevronRight,
  Monitor,
  Moon,
  Sun,
} from 'lucide-react';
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
type Stats = components['schemas']['Stats'];
type Status = 'unlabeled' | 'labeled' | 'skipped' | 'all';
const STATUSES: Status[] = ['unlabeled', 'labeled', 'skipped', 'all'];
const SPLITS = ['pool', 'val', 'test'];
const SOURCES = ['news', ...SPLITS];
const EXPORTS = ['labeled', 'unlabeled', 'all'];
const ALT = navigator.userAgent.includes('Mac') ? '⌥' : 'Alt';
const leaf = (label: string) => label.slice(label.lastIndexOf('.') + 1);
// Key i toggles label i, in labels.json order. Labels past the last key are mouse-only.
const HOTKEYS = '1234567890qwertyuiop';

class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, init);
  const body = await res.json();
  if (!res.ok)
    throw new ApiError(
      typeof body.detail === 'string'
        ? body.detail
        : JSON.stringify(body.detail),
      res.status,
    );
  return body;
}

/** The news id in ?id=, so a reload stays on the same item. */
function setUrlId(id: string | null) {
  history.replaceState(null, '', id ? `?id=${id}` : location.pathname);
}

function App() {
  const [labels, setLabels] = useState<string[]>([]);
  const [list, setList] = useState<NewsSummary[]>([]);
  const [status, setStatus] = useState<Status>('unlabeled');
  const [query, setQuery] = useState('');
  const [labelFilter, setLabelFilter] = useState('');
  const [splitFilter, setSplitFilter] = useState('');
  const [source, setSource] = useState('news');
  const [exportStatus, setExportStatus] = useState('labeled');
  const [stats, setStats] = useState<Stats | null>(null);
  const [current, setCurrent] = useState<News | null>(null);
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const [message, setMessage] = useState('');
  const [ask, setAsk] = useState<{
    text: string;
    done: (c: 'overwrite' | 'skip' | null) => void;
  } | null>(null);
  const [theme, cycleTheme] = useTheme();
  const ThemeIcon = THEME_ICON[theme];
  const [log, setLog] = useState<string[]>([]);
  const [training, setTraining] = useState(false);

  const fail = (e: Error) => setMessage(`Error: ${e.message}`);
  const fetchList = useCallback(
    () =>
      api<NewsSummary[]>(
        `/news?${new URLSearchParams({ status, q: query, label: labelFilter, split: splitFilter })}`,
      ),
    [status, query, labelFilter, splitFilter],
  );
  const refreshStats = () => api<Stats>('/stats').then(setStats);

  useEffect(() => {
    let stale = false; // typing in the search box fires overlapping requests
    fetchList()
      .then((l) => {
        if (!stale) setList(l);
      })
      .catch(fail);
    return () => {
      stale = true;
    };
  }, [fetchList]);

  const show = (news: News, id: string) => {
    setCurrent(news);
    setChecked(new Set(news.labels));
    setUrlId(id);
  };
  const open = async (id: string) => show(await api<News>(`/news/${id}`), id);

  const close = () => {
    setCurrent(null);
    setUrlId(null);
  };

  /** Open the item `delta` rows away in the list, without saving. */
  const step = (delta: number) => {
    const next = list[list.findIndex((n) => n.id === current?.id) + delta];
    if (next) open(next.id).catch(fail);
  };

  const toggle = (label: string) =>
    setChecked((prev) => {
      const next = new Set(prev);
      if (!next.delete(label)) next.add(label);
      return next;
    });

  /** Run a save or skip, then open the next item below this one that is still in the list. */
  const submit = async (action: 'labels' | 'skip') => {
    if (!current) return;
    await api<News>(
      `/news/${current.id}/${action}`,
      action === 'labels'
        ? {
            method: 'PUT',
            headers: { 'content-type': 'application/json' },
            body: JSON.stringify([...checked]),
          }
        : { method: 'POST' },
    );
    const [fresh] = await Promise.all([fetchList(), refreshStats()]);
    const after = list.slice(list.findIndex((n) => n.id === current.id) + 1);
    const next = after.find((n) => fresh.some((f) => f.id === n.id));
    setList(fresh);
    if (next) await open(next.id);
    else close();
    setMessage(`${action === 'skip' ? 'Skipped' : 'Saved'} #${current.id}`);
  };

  const importNews = async () => {
    const post = (labels = '') =>
      api<{ imported: number }>(`/import?source=${source}${labels}`, {
        method: 'POST',
      });
    const res = await post().catch((e) => {
      if (!(e instanceof ApiError && e.status === 409)) throw e;
      return new Promise<{ imported: number } | null>((resolve) =>
        setAsk({
          text: e.message,
          done: (c) => {
            setAsk(null);
            resolve(c ? post(`&labels=${c}`) : null);
          },
        }),
      );
    });
    if (!res) return setMessage('Import cancelled');
    const { imported } = res;
    const [fresh] = await Promise.all([fetchList(), refreshStats()]);
    setList(fresh);
    setMessage(`Imported ${imported} announcements from ${source}.jsonl`);
  };

  const watchTraining = () => {
    setTraining(true);
    setLog([]);
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    const ws = new WebSocket(`${proto}://${location.host}/api/train/ws`);
    ws.onmessage = (e) => setLog((prev) => [...prev, e.data]);
    ws.onclose = () => setTraining(false);
  };

  useEffect(() => {
    api<string[]>('/labels').then(setLabels).catch(fail);
    refreshStats().catch(fail);
    api<{ running: boolean }>('/train')
      .then((s) => s.running && watchTraining())
      .catch(fail);
    const id = new URLSearchParams(location.search).get('id');
    if (id)
      api<News>(`/news/${id}`)
        .then((n) => show(n, id))
        .catch(fail);
  }, []);

  const startTraining = async () => {
    await api('/train', { method: 'POST' });
    watchTraining();
  };

  // HOTKEYS toggle labels, Enter saves, Alt+Enter skips, ←/→ move without saving.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target;
      if (
        !current ||
        e.metaKey ||
        e.ctrlKey ||
        t instanceof HTMLInputElement ||
        t instanceof HTMLSelectElement
      )
        return;
      if (e.key === 'Enter' && e.altKey) {
        e.preventDefault(); // don't also press a focused button
        submit('skip').catch(fail);
        return;
      }
      if (e.altKey) return;
      const n = e.key.length === 1 ? HOTKEYS.indexOf(e.key) : -1;
      if (n >= 0 && n < labels.length) toggle(labels[n]);
      else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
        e.preventDefault();
        step(e.key === 'ArrowLeft' ? -1 : 1);
      }
      // Radix checkboxes are <button role="checkbox"> and ignore Enter, so only skip real buttons.
      else if (
        e.key === 'Enter' &&
        !(t instanceof HTMLButtonElement && t.role !== 'checkbox') &&
        !(t instanceof HTMLAnchorElement)
      )
        submit('labels').catch(fail);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const groups = Map.groupBy(labels, (l) => l.slice(0, l.lastIndexOf('.')));
  const counts: Record<Status, number> = stats
    ? {
        unlabeled: stats.total - stats.labeled - stats.skipped,
        labeled: stats.labeled,
        skipped: stats.skipped,
        all: stats.total,
      }
    : { unlabeled: 0, labeled: 0, skipped: 0, all: 0 };
  const done = stats?.total ? (stats.labeled + stats.skipped) / stats.total : 0;

  return (
    <div className="flex h-dvh flex-col">
      {ask && (
        <dialog
          ref={(d) => {
            if (d && !d.open) d.showModal();
          }}
          onCancel={() => ask.done(null)}
          className="m-auto rounded-md border bg-background p-4 text-foreground backdrop:bg-black/50"
        >
          <p className="mb-4 text-sm">
            {ask.text}. How should they be imported?
          </p>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => ask.done(null)}>
              Cancel
            </Button>
            <Button variant="outline" onClick={() => ask.done('skip')}>
              Data only
            </Button>
            <Button onClick={() => ask.done('overwrite')}>
              Overwrite labels
            </Button>
          </div>
        </dialog>
      )}
      <header className="flex items-center gap-2 border-b px-4 py-2">
        <h1 className="mr-4 font-semibold">model-training</h1>
        <select
          aria-label="File to import"
          value={source}
          onChange={(e) => setSource(e.target.value)}
          className="h-8 rounded-md border bg-background px-1 text-sm"
        >
          {SOURCES.map((s) => (
            <option key={s} value={s}>
              {s}.jsonl
            </option>
          ))}
        </select>
        <Button variant="outline" onClick={() => importNews().catch(fail)}>
          Import
        </Button>
        <select
          aria-label="Items to export"
          value={exportStatus}
          onChange={(e) => setExportStatus(e.target.value)}
          className="ml-2 h-8 rounded-md border bg-background px-1 text-sm"
        >
          {EXPORTS.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
        <Button variant="outline" asChild>
          <a href={`/api/export?status=${exportStatus}`} download>
            Export
          </a>
        </Button>
        <Button onClick={() => startTraining().catch(fail)} disabled={training}>
          {training ? 'Training…' : 'Train'}
        </Button>
        {stats && (
          <div className="ml-4 flex items-center gap-2 text-sm text-muted-foreground">
            <div
              role="progressbar"
              aria-label="Reviewed"
              aria-valuenow={Math.round(done * 100)}
              className="h-1.5 w-32 overflow-hidden rounded-full bg-muted"
            >
              <div
                className="h-full bg-primary"
                style={{ width: `${done * 100}%` }}
              />
            </div>
            {stats.labeled} labeled · {stats.skipped} skipped / {stats.total}
          </div>
        )}
        <span role="status" className="ml-2 text-sm text-muted-foreground">
          {message}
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
        <nav className="flex min-h-0 flex-col border-r">
          <div className="space-y-2 border-b p-2">
            <div className="flex gap-1" role="group" aria-label="Status">
              {STATUSES.map((s) => (
                <Button
                  key={s}
                  size="sm"
                  variant={s === status ? 'secondary' : 'ghost'}
                  aria-pressed={s === status}
                  onClick={() => setStatus(s)}
                >
                  {s}
                  <span className="text-muted-foreground">{counts[s]}</span>
                </Button>
              ))}
            </div>
            <input
              type="search"
              placeholder="Search titles"
              aria-label="Search titles"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="h-8 w-full rounded-md border bg-transparent px-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring/50"
            />
            <select
              aria-label="Filter by split"
              value={splitFilter}
              onChange={(e) => setSplitFilter(e.target.value)}
              className="h-8 w-full rounded-md border bg-background px-1 text-sm"
            >
              <option value="">Any split</option>
              {SPLITS.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
            <select
              aria-label="Filter by label"
              value={labelFilter}
              onChange={(e) => setLabelFilter(e.target.value)}
              className="h-8 w-full rounded-md border bg-background px-1 text-sm"
            >
              <option value="">Any label</option>
              {labels.map((l) => (
                <option key={l} value={l}>
                  {l} ({stats?.per_label[l] ?? 0})
                </option>
              ))}
            </select>
            <p className="px-1 text-xs text-muted-foreground">
              {list.length} shown
            </p>
          </div>
          <ul className="overflow-y-auto p-2">
            {list.map((n) => (
              <li key={n.id}>
                <button
                  className={cn(
                    'flex w-full gap-2 rounded-md p-2 text-left text-sm hover:bg-muted',
                    n.id === current?.id && 'bg-muted font-medium',
                  )}
                  onClick={(e) => {
                    // A mouse click shouldn't leave focus here, or Enter would reopen instead of save.
                    if (e.detail > 0) e.currentTarget.blur();
                    open(n.id).catch(fail);
                  }}
                >
                  {n.skipped ? (
                    <Ban
                      aria-label="skipped"
                      className="mt-0.5 size-4 shrink-0 text-muted-foreground"
                    />
                  ) : (
                    <Check
                      aria-label={n.labeled ? 'labeled' : undefined}
                      className={cn(
                        'mt-0.5 size-4 shrink-0',
                        !n.labeled && 'invisible',
                      )}
                    />
                  )}
                  <span className="min-w-0 flex-1">
                    {n.title}
                    {n.labels.map((l) => (
                      <span
                        key={l}
                        title={l}
                        className="ml-1 rounded bg-secondary px-1 text-xs font-normal text-secondary-foreground"
                      >
                        {leaf(l)}
                      </span>
                    ))}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </nav>

        <section className="overflow-y-auto px-6 pb-6">
          {current ? (
            <>
              <div className="sticky top-0 space-y-3 border-b bg-background py-4">
                <div className="flex items-start gap-2">
                  <h2 className="flex-1 text-lg font-semibold">
                    {current.title}
                    <span className="ml-2 text-sm font-normal text-muted-foreground">
                      #{current.id}
                      {current.labeled && ' · labeled'}
                      {current.skipped && ' · skipped'}
                    </span>
                  </h2>
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    aria-label="Previous (←)"
                    title="Previous (←)"
                    onClick={() => step(-1)}
                  >
                    <ChevronLeft />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    aria-label="Next (→)"
                    title="Next (→)"
                    onClick={() => step(1)}
                  >
                    <ChevronRight />
                  </Button>
                </div>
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
                              {leaf(l)}
                              {HOTKEYS[labels.indexOf(l)] && (
                                <Kbd>{HOTKEYS[labels.indexOf(l)]}</Kbd>
                              )}
                            </Label>
                          </div>
                        ))}
                      </div>
                    </fieldset>
                  ))}
                  <div className="ml-auto flex gap-2">
                    <Button
                      variant="outline"
                      onClick={() => submit('skip').catch(fail)}
                    >
                      Skip <Kbd>{ALT} Enter</Kbd>
                    </Button>
                    <Button onClick={() => submit('labels').catch(fail)}>
                      {current.labeled ? 'Update' : 'Save'} &amp; next{' '}
                      <Kbd>Enter</Kbd>
                    </Button>
                  </div>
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

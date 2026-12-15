import path from 'node:path';
import { gfm } from '@joplin/turndown-plugin-gfm';
import pLimit from 'p-limit';
import TurndownService from 'turndown';
import { forEachNormalize } from './lib/normalization.js';
import { wf } from './lib/file.js';

const BASE_URL = 'https://www.nehs.cyc.edu.tw/ischool/widget/site_news';
const WIDGET_UID = 'WID_0_2_fd93fba862434a040c0079031707ec287338e163';
const NEWS_COUNT = 5000;
const CONCURRENCY = 10;
const __DIRNAME = import.meta.dirname;
const DIST_PATH = path.join(__DIRNAME, '..', 'dist');

const limit = pLimit(CONCURRENCY);

const turndown = new TurndownService();
turndown.use(gfm);

/** Strip images and bold markers from markdown. */
const clean = (/** @type {string} */ md) =>
  md
    .replace(/!\[.*\]\(.*\)/g, '')
    .replace(/\*\*/g, '')
    .trim();

/** @returns {Promise<{ id: string }[]>} */
async function getNewsList() {
  const body = new URLSearchParams({
    field: 'time',
    order: 'DESC',
    pageNum: '0',
    maxRows: String(NEWS_COUNT),
    uid: WIDGET_UID,
    tf: '1',
    auth_type: 'user',
    use_cache: '1',
  });
  const res = await fetch(`${BASE_URL}/news_query_json.php`, {
    method: 'POST',
    body,
  });
  const data = /** @type {NewsIndex[]} */ (await res.json());

  return data.filter((e) => e.newsId).map((e) => ({ id: e.newsId }));
}

/** @param {string} newsId*/
async function getNewsContent(newsId) {
  const params = new URLSearchParams({ nid: newsId, uid: WIDGET_UID });
  const url = `${BASE_URL}/news_query_json_content.php?${params}`;

  let res = await fetch(url);
  for (let i = 1; !res.ok && i <= 3; i++) {
    await new Promise((r) => setTimeout(r, 1000 * i));
    res = await fetch(url);
  }
  if (!res.ok) throw new Error(`newsId ${newsId}: HTTP ${res.status}`);
  const [news] = /** @type {NewsContent[]} */ (await res.json());

  return /** @type {NewsContent} */ (
    forEachNormalize({
      ...news,
      title: news.title.trim(),
      content: clean(turndown.turndown(decodeURIComponent(news.content))),
    })
  );
}

async function main() {
  const newsList = await getNewsList();
  const newsItems = await Promise.all(
    newsList.map((e) => limit(() => getNewsContent(e.id))),
  );

  const jsonl = newsItems
    .map(({ title, content, newsId }) =>
      JSON.stringify({
        id: newsId,
        title,
        content,
      }),
    )
    .join('\n');

  await wf(path.join(DIST_PATH, 'news.jsonl'), jsonl + '\n');
}

main();

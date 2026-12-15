/**
 * This is the script to generate labels (e.g., a.b.c.d) from {@link api/labels.json} to {@link api/openapi.yaml}
 * @example
 * labels.json
 *
 * ```json
 * {
 *   "competition": {
 *     "language": ["english", "mandarin", "writing"]
 *   }
 * }
 * ```
 *
 * openapi.yaml
 *
 * ```
 * enum: ["competition.language.english","competition.language.mandarin","competition.language.writing"]
 * ```
 */

import path from 'node:path';
import { readFileSync, writeFileSync } from 'node:fs';
import NestedLabels from '../api/labels.json' with { type: 'json' };

/**
 * Flat a nested JSON object to a.b.c.d
 * @param {string} node
 * @param {string} prefix
 * @returns {string[]}
 */
const flatten = (node, prefix = '') =>
  Array.isArray(node)
    ? node.map((leaf) => prefix + leaf)
    : Object.entries(node).flatMap(([k, v]) => flatten(v, `${prefix}${k}.`));

const PROJECT_ROOT = path.join(import.meta.dirname, '..');
const API_FOLDDER = path.join(PROJECT_ROOT, 'api');

function main() {
  const labels = flatten(NestedLabels);

  const spec = path.join(API_FOLDDER, 'openapi.yaml');
  const src = readFileSync(spec, 'utf-8');

  // [^\]]* spans lines: prettier wraps the enum array.
  const re = /^(\s*enum: )\[[^\]]*\] # @labels$/m;
  if (!re.test(src))
    throw new Error('openapi.yaml: missing "enum: ... # @labels" line');

  writeFileSync(
    spec,
    src.replace(re, (_, p) => `${p}${JSON.stringify(labels)} # @labels`),
  );

  console.log('Labels:', labels);
}

main();

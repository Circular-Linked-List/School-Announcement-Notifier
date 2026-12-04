/** @param {string} s */
export const normalizeText = (s) =>
  s.normalize('NFKC').replace(/[^\S\n]{2,}/g, ' ');

/** @param {*} r  */
export function forEachNormalize(r) {
  const copy = structuredClone(r);

  for (const key of Object.keys(copy)) {
    if (typeof copy[key] === 'string') copy[key] = normalizeText(copy[key]);
  }

  return copy;
}

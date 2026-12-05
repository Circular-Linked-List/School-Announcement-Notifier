import path from 'path';
import fs from 'fs/promises';

/**
 * @param {string} file
 * @param {object|string} data
 */
export async function wf(file, data) {
  await fs.mkdir(path.dirname(path.resolve(file)), {
    recursive: true,
  });
  await fs.writeFile(
    file,
    typeof data === 'string' ? data : JSON.stringify(data),
    'utf-8',
  );
}

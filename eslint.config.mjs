import js from '@eslint/js';
import { defineConfig, globalIgnores } from 'eslint/config';
import tseslint from 'typescript-eslint';
import globals from 'globals';

// Default config for every JS/TS file without a closer eslint.config.mjs.
// tools/model-training/frontend extends it; apps/web uses Next's config instead.
export default defineConfig(
  globalIgnores(['**/dist/', '**/.cloudflare/', '**/.next/', '**/out/']),
  js.configs.recommended,
  tseslint.configs.recommended,
  {
    languageOptions: { globals: globals.node },
  },
);

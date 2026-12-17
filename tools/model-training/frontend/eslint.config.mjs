import { defineConfig } from 'eslint/config';
import reactHooks from 'eslint-plugin-react-hooks';
import globals from 'globals';
import root from '../../../eslint.config.mjs';

export default defineConfig(root, reactHooks.configs.flat.recommended, {
  languageOptions: { globals: globals.browser },
});

// lang: translations of the new languages (Marathi, Gujarati, Punjabi, Assamese), one file per source strings file.
// Nothing in the existing strings files is edited: app.addStrings merges these per key, and i18n.t() falls back
// along the language's chain (new languages: Hindi, then English) for any key without an entry.
// Drafts written by Claude, NOT yet reviewed by native speakers (docs/dev/LANGUAGES.md).
//
// To add a language to a NEW strings file (e.g. features/proof-strings.js): add frontend/js/lang/<name>.js with
//   export const STRINGS = { key: { 'mr-IN': '...', 'gu-IN': '...', 'pa-IN': '...', 'as-IN': '...' } };
// import it below and add it to PACKS. A key you skip simply shows Hindi.
import { STRINGS as core, CITY_NAMES } from './core.js';
import { STRINGS as ledger } from './ledger.js';
import { STRINGS as gang } from './gang.js';
import { STRINGS as identity } from './identity.js';
import { STRINGS as evidence } from './evidence.js';
import { STRINGS as welfare } from './welfare.js';
import { STRINGS as offline } from './offline.js';
import { STRINGS as whatsapp } from './whatsapp.js';
import { STRINGS as casework } from './casework.js';
import { STRINGS as voiceagent, DIGIT_WORDS } from './voiceagent.js';
import { STRINGS as hardening } from './hardening.js';
import { STRINGS as langdetect } from './langdetect.js';

const PACKS = [core, ledger, gang, identity, evidence, welfare, offline, whatsapp, casework, voiceagent, hardening, langdetect];

export { DIGIT_WORDS };

export function registerLang(app) {
  for (const p of PACKS) {
    try { app.addStrings(p); } catch (e) { console.error('lang pack failed', e); }
  }
  for (const c of app.CITIES || []) {
    if (CITY_NAMES && CITY_NAMES[c.name]) Object.assign(c.names, CITY_NAMES[c.name]);
  }
}

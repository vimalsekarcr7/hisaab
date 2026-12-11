// Feature modules. Each exports register(app) and is owned by one feature agent.
// Add your import + call here (one line each) and keep everything else inside your own module.
import { register as offline } from './offline.js';
import { register as ledger } from './ledger.js';
import { register as evidence } from './evidence.js';
import { register as identity } from './identity.js';
import { register as casework } from './casework.js';
import { register as voiceAgent } from './voice-agent.js';
import { register as whatsapp } from './whatsapp.js'; // whatsapp:

export function registerFeatures(app) {
  for (const reg of [offline, ledger, evidence, identity, casework, voiceAgent, whatsapp]) {
    try { reg(app); } catch (e) { console.error('feature register failed', e); }
  }
}

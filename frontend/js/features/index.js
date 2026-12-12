// Feature modules. Each exports register(app) and is owned by one feature agent.
// Add your import + call here (one line each) and keep everything else inside your own module.
import { register as offline } from './offline.js';
import { register as ledger } from './ledger.js';
import { register as evidence } from './evidence.js';
import { register as identity } from './identity.js';
import { register as casework } from './casework.js';
import { register as voiceAgent } from './voice-agent.js';
import { register as welfare } from './welfare.js'; // welfare:
import { register as gang } from './gang.js'; // gang:
import { register as whatsapp } from './whatsapp.js'; // whatsapp:
import { register as langdetect } from './langdetect.js'; // langdetect:
import { register as hardening } from './hardening.js'; // hardening:
import { register as proof } from './proof.js'; // proof:
import { register as rules } from './rules.js'; // rules:
import { register as claim } from './claim.js'; // claim:
import { register as welfareReg } from './welfare-reg.js'; // welfare-reg:
import { register as access } from './access.js'; // access:
import { register as chain } from './chain.js'; // chain:
import { register as daily } from './daily.js'; // daily:
import { register as settle } from './settle.js'; // settle:
import { register as home } from './home.js'; // home:
import { register as utr } from './utr.js'; // utr:
import { register as depth } from './depth.js'; // depth:
import { register as sandbox } from './sandbox.js'; // sandbox:
import { register as voicenav } from './voicenav.js'; // voicenav:
import { registerLang } from '../lang/index.js'; // lang: new-language strings (Marathi, Gujarati, Punjabi, Assamese)
import { register as voiceonb } from './voiceonb.js'; // voiceonb:
import { register as slip } from './slip.js'; // slip:

export function registerFeatures(app) {
  for (const reg of [offline, ledger, evidence, identity, casework, voiceAgent, welfare, gang, whatsapp, langdetect, hardening, proof, rules, welfareReg, access, chain, claim, daily, settle, home, utr, depth, sandbox, voicenav, slip]) { // settle/home last: they extend ledgerEngExtras / app.ledger and the Help screen
    try { reg(app); } catch (e) { console.error('feature register failed', e); }
  }
  try { registerLang(app); } catch (e) { console.error('lang register failed', e); } // lang:
  try { voiceonb(app); } catch (e) { console.error('voiceonb register failed', e); } // voiceonb: wraps the setup screen; needs identity + setup registered
}

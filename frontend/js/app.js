// Entry point: wires the core app, built-in screens and feature modules, then boots.
import { app } from './core.js';
import { ApiError } from './api.js';
import { register as setup } from './screens/setup.js';
import { register as home } from './screens/home.js';
import { register as confirm } from './screens/confirm.js';
import { register as ledger } from './screens/ledger.js';
import { register as complaint } from './screens/complaint.js';
import { register as more } from './screens/more.js';
import { register as mic } from './mic.js';
import { registerFeatures } from './features/index.js';

const { state, store, T } = app;

for (const reg of [setup, home, confirm, ledger, complaint, more, mic]) reg(app);
registerFeatures(app);   // features run before the first render

app.boot = async function boot() {
  state.screen = 'boot'; app.render();
  const [h, c, s] = await Promise.allSettled([app.api.health(), app.api.config(), app.api.samples()]);
  state.health = h.status === 'fulfilled' ? h.value : null;
  state.cfg = c.status === 'fulfilled' ? c.value : null;
  state.samples = s.status === 'fulfilled' && Array.isArray(s.value) ? s.value : [];
  if (h.status === 'rejected') app.toast(T('api_down'), 'err', 6000);
  if (!state.health && state.cfg && state.cfg.sarvam_key_set !== undefined) state.health = { sarvam_key_set: state.cfg.sarvam_key_set };

  const id = store.get('hisaab_worker_id');
  if (id) {
    try { app.setWorker(await app.api.worker(id)); }
    catch (e) {
      if (e instanceof ApiError && e.status === 404) { store.del('hisaab_worker_id'); store.del('hisaab_worker'); }
      else { try { const cached = JSON.parse(store.get('hisaab_worker') || 'null'); if (cached && cached.id) state.worker = cached; } catch (x) { /* ignore */ } }
    }
  }
  await app.runHooks('onBoot', app);
  if (state.worker) app.go('home'); else { state.setup.lang = state.lang; app.go('setup'); }
};

window.hisaab = app;   // handy for debugging and for e2e tests
if (window.speechSynthesis && window.speechSynthesis.getVoices) { try { window.speechSynthesis.getVoices(); } catch (e) { /* warm up */ } }
app.boot().catch((e) => { console.error(e); state.screen = 'setup'; app.render(); app.toast(T('error'), 'err'); });

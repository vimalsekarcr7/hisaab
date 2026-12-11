// Hook registries. Feature modules push functions into these arrays (via app.hooks).
export const hooks = {
  onBoot: [],           // async (app) => void       after config + worker restore, before first screen
  beforeRequest: [],    // (opts, path) => opts      add headers etc.; may be async
  beforeSave: [],       // async (entry) => entry|false   return false to cancel the save
  afterSave: [],        // async (saved) => void
  afterTranscribe: [],  // (res) => void             may mutate the /api/transcribe response
  onScreen: [],         // (name) => void            after a screen is shown
  // extra hooks used by core screens:
  beforeNav: [],        // () => void                before leaving a screen / changing language
  afterRender: [],      // (root) => void            after #screen innerHTML is replaced (bind events here)
  afterData: [],        // (screen) => void          after summary+entries were (re)loaded
  onError: [],          // (status, path, code) => void   every non-2xx API response (identity: 401 -> PIN screen)
};

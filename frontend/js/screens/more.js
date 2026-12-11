// "More" tab: a list of feature entry points contributed via app.slots.moreItems.
export function register(app) {
  const { esc, T } = app;
  app.screens.more = () => {
    const items = app.slots.moreItems;
    if (!items.length) return `<h1>☰ ${esc(T('more'))}</h1><div class="empty"><div class="ic">☰</div><p>${esc(T('more_empty'))}</p></div>`;
    return `<h1>☰ ${esc(T('more'))}</h1><div class="more-list">${items.map((m) => `<button class="more-item" data-action="nav" data-to="${esc(m.screen)}"><span class="ic" aria-hidden="true">${m.icon}</span><span>${esc(T(m.labelKey))}</span></button>`).join('')}</div>`;
  };
}

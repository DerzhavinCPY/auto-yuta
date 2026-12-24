(() => {
  'use strict';
  const key = 'auto-yuta-catalog-return';
  const fields = ['class_key', 'brand', 'body_type'];

  function catalogPath(value) {
    try {
      const url = new URL(value, location.origin);
      if (url.origin !== location.origin || !/^\/cars\/?$/.test(url.pathname)) return null;
      if ([...url.searchParams.keys()].some(name => !fields.includes(name) || url.searchParams.getAll(name).length !== 1)) return null;
      return url.pathname + url.search + url.hash;
    } catch (_) { return null; }
  }

  function read() {
    try {
      const raw = sessionStorage.getItem(key);
      if (!raw || raw.length > 4096) return null;
      const state = JSON.parse(raw);
      if (!state || typeof state !== 'object' || !catalogPath(state.catalogPath)) return null;
      if (typeof state.vehiclePath !== 'string' || !/^\/cars\/[a-z0-9]+(?:-[a-z0-9]+)*\/?$/.test(state.vehiclePath)) return null;
      if (!Number.isFinite(state.scrollY) || state.scrollY < 0 || !state.fields || typeof state.fields !== 'object') return null;
      state.catalogPath = catalogPath(state.catalogPath);
      return state;
    } catch (_) { return null; }
  }

  function clear() {
    try { sessionStorage.removeItem(key); } catch (_) { /* Navigation remains available. */ }
  }

  const form = document.querySelector('.catalog-filters');
  if (form) {
    const remember = event => {
      const link = event.target.closest('.catalog-grid a[href]');
      if (!link || event.button > 1) return;
      const url = new URL(link.href, location.origin);
      const current = catalogPath(location.href);
      if (!current || url.origin !== location.origin || !/^\/cars\/[a-z0-9]+(?:-[a-z0-9]+)*\/?$/.test(url.pathname)) return;
      const state = {
        catalogPath: current,
        vehiclePath: url.pathname,
        returning: false,
        scrollY: Math.max(0, Math.round(window.scrollY)),
        fields: Object.fromEntries(fields.map(name => [name, form.elements.namedItem(name)?.value || ''])),
      };
      try { sessionStorage.setItem(key, JSON.stringify(state)); } catch (_) { /* The referrer still preserves filters. */ }
    };
    document.addEventListener('click', remember, true);
    document.addEventListener('auxclick', remember, true);
    form.addEventListener('submit', clear);
    document.querySelector('.reset-filters')?.addEventListener('click', clear);
    const restore = event => {
      const state = read();
      if (!state) return;
      const fromHistory = event?.persisted || performance.getEntriesByType('navigation')[0]?.type === 'back_forward';
      if (state.catalogPath !== catalogPath(location.href) || (!state.returning && !fromHistory)) { clear(); return; }
      clear();
      for (const name of fields) {
        const select = form.elements.namedItem(name), value = state.fields[name];
        if (select && typeof value === 'string' && [...select.options].some(option => option.value === value)) select.value = value;
      }
      requestAnimationFrame(() => requestAnimationFrame(() => window.scrollTo(0, state.scrollY)));
    };
    window.addEventListener('pageshow', restore);
    restore();
  }

  const back = document.querySelector('[data-catalog-back]');
  if (back) {
    const state = read(), previous = catalogPath(document.referrer);
    const matching = state?.vehiclePath === location.pathname && previous === state.catalogPath;
    const destination = matching ? state.catalogPath : previous;
    if (state && !matching) clear();
    if (destination) back.setAttribute('href', destination);
    back.addEventListener('click', event => {
      if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      if (matching) {
        try { sessionStorage.setItem(key, JSON.stringify({ ...state, returning: true })); } catch (_) { /* Native back remains available. */ }
      }
      if (previous && previous === catalogPath(back.href) && history.length > 1) {
        event.preventDefault();
        history.back();
      }
    });
  }
})();

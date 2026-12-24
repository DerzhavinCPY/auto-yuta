(() => {
  'use strict';
  const back = document.querySelector('[data-page-back]');
  if (!back) return;

  function publicURL(value) {
    if (!value) return null;
    try {
      const url = new URL(value);
      const publicPage = /^\/(?:cars(?:\/[a-z0-9]+(?:-[a-z0-9]+)*)?|contacts|rental-terms|booking)?\/?$/;
      return url.origin === location.origin && publicPage.test(url.pathname) ? url : null;
    } catch (_) { return null; }
  }

  function previousPage() {
    const sameDocument = url => url.pathname + url.search === location.pathname + location.search;
    if (typeof navigation !== 'undefined' && navigation.currentEntry && typeof navigation.entries === 'function' && typeof navigation.traverseTo === 'function') {
      const currentIndex = navigation.currentEntry.index;
      let cursor = currentIndex;
      for (const entry of navigation.entries().filter(item => item.index < currentIndex).reverse()) {
        if (entry.index !== cursor - 1) break;
        const url = publicURL(entry.url);
        if (!url) break;
        if (!sameDocument(url)) return { url, key: entry.key };
        cursor = entry.index;
      }
    }
    const url = publicURL(document.referrer);
    return url && !sameDocument(url) ? { url, key: null } : null;
  }

  function updateLink() {
    const previous = previousPage();
    back.setAttribute('href', previous ? previous.url.pathname + previous.url.search + previous.url.hash : '/');
    return previous;
  }

  updateLink();
  back.addEventListener('click', event => {
    if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const previous = updateLink();
    if (!previous?.key) return;
    event.preventDefault();
    try {
      const transition = navigation.traverseTo(previous.key);
      transition.committed.catch(() => {});
      transition.finished.catch(error => { if (error?.name !== 'AbortError') location.assign(back.href); });
    } catch (error) { if (error?.name !== 'AbortError') location.assign(back.href); }
  });
})();

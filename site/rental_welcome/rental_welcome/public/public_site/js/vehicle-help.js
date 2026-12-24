(() => {
  'use strict';
  const root = document.querySelector('.delivery-help');
  const button = root?.querySelector('.delivery-help-toggle');
  const tooltip = root?.querySelector('.delivery-tooltip');
  if (!button || !tooltip || button.dataset.initialized) return;
  button.dataset.initialized = 'true';
  button.removeAttribute('title');

  function show() {
    tooltip.hidden = false;
    button.setAttribute('aria-expanded', 'true');
  }
  function hide() {
    tooltip.hidden = true;
    button.setAttribute('aria-expanded', 'false');
  }
  root.addEventListener('mouseenter', show);
  root.addEventListener('mouseleave', () => {
    if (!root.contains(document.activeElement)) hide();
  });
  button.addEventListener('focus', show);
  button.addEventListener('blur', () => { if (!root.matches(':hover')) hide(); });
  button.addEventListener('click', show);
  document.addEventListener('click', event => { if (!root.contains(event.target)) hide(); });
  document.addEventListener('keydown', event => { if (event.key === 'Escape') hide(); });
})();

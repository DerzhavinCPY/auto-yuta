(() => {
  'use strict';
  const root = document.querySelector('.rental-shell');
  const button = root?.querySelector('.hero-catalog');
  const content = root?.querySelector('.hero-content');
  const fill = button?.querySelector('.hero-catalog-fill');
  if (!button || !content || !fill || button.dataset.initialized) return;
  button.dataset.initialized = 'true';
  const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const gsap = window.gsap;
  if (!gsap || motion.matches) return;
  root.classList.add('catalog-pending');
  const animation = gsap.timeline({
      delay: 1.65,
      onStart: () => root.classList.remove('catalog-pending'),
    })
      .fromTo(button, { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.3 })
      .fromTo(fill,
        { clipPath: 'inset(0% 100% 0% 0%)' },
        { clipPath: 'inset(0% 0% 0% 0%)', duration: 5, repeat: 0, ease: 'power2.inOut' }, 0.2);
  motion.addEventListener('change', () => {
    if (motion.matches) {
      animation.kill();
      root.classList.remove('catalog-pending');
      gsap.set(button, { clearProps: 'opacity,visibility' });
      gsap.set(fill, { clearProps: 'clipPath,opacity' });
    }
  });
})();

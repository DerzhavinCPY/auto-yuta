(() => {
  'use strict';
  const root = document.querySelector('.rental-shell');
  if (!root || root.dataset.initialized) return;
  root.dataset.initialized = 'true';
  const video = root.querySelector('#hero-video');
  const toggle = root.querySelector('.video-toggle');
  const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  let manualPause = false;
  let heroVisible = true;
  let shouldPlay = false;

  function syncPlayback() {
    const playing = !video.paused && !video.ended;
    toggle.setAttribute('aria-pressed', String(playing));
    toggle.setAttribute('aria-label', playing ? 'Остановить фоновое видео' : 'Включить фоновое видео');
  }
  async function playVideo() {
    shouldPlay = true;
    try {
      video.muted = true;
      await video.play();
      if (!shouldPlay) video.pause();
    } catch (_) {
      syncPlayback();
    }
  }
  function stopVideo() {
    shouldPlay = false;
    video.pause();
    syncPlayback();
  }
  toggle.addEventListener('click', () => {
    if (!video.paused) { manualPause = true; stopVideo(); }
    else { manualPause = false; playVideo(); }
  });
  video.addEventListener('play', syncPlayback);
  video.addEventListener('pause', syncPlayback);
  video.addEventListener('error', syncPlayback);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) stopVideo();
    else if (!manualPause && !motion.matches && heroVisible) playVideo();
  });
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(([entry]) => {
      heroVisible = entry.isIntersecting;
      if (!heroVisible) stopVideo();
      else if (!manualPause && !motion.matches && !document.hidden) playVideo();
    }, { threshold: 0.05 }).observe(root.querySelector('.hero'));
  }
  motion.addEventListener('change', () => {
    if (motion.matches) stopVideo();
    else if (!manualPause && heroVisible && !document.hidden) playVideo();
  });
  if (!motion.matches && !document.hidden) playVideo();

  if (!window.gsap) return;
  const gsap = window.gsap;
  gsap.matchMedia().add('(prefers-reduced-motion: no-preference)', () => {
    gsap.timeline({ defaults: { ease: 'power3.out' } })
      .from('.site-header', { y: -15, autoAlpha: 0, duration: 0.8 })
      .from('.title-mask > span', { yPercent: 110, duration: 1.3, stagger: 0.16 }, 0.18)
      .from('.hero-intro', { y: 18, autoAlpha: 0, duration: 0.95, stagger: 0.15 }, 0.5)
      .from('.hero-bottom, .hero-aside', { autoAlpha: 0, duration: 1 }, 0.9)
      .fromTo('.hero-video', { scale: 1.12 }, { scale: 1.03, duration: 2.2, ease: 'power2.out' }, 0);
  });
})();

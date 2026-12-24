(function (root) {
  'use strict';

  function projectPlate(corners) {
    if (!Array.isArray(corners) || corners.length !== 4 || corners.some(p => !Array.isArray(p) || p.length !== 2 || !p.every(Number.isFinite))) return null;
    const cross = corners.map((p, index) => {
      const q = corners[(index + 1) % 4], r = corners[(index + 2) % 4];
      return (q[0] - p[0]) * (r[1] - q[1]) - (q[1] - p[1]) * (r[0] - q[0]);
    });
    if (!cross.every(n => n > 1e-8) && !cross.every(n => n < -1e-8)) return null;
    const [p0, p1, p2, p3] = corners;
    const dx1 = p1[0] - p2[0], dx2 = p3[0] - p2[0];
    const dy1 = p1[1] - p2[1], dy2 = p3[1] - p2[1];
    const dx3 = p0[0] - p1[0] + p2[0] - p3[0];
    const dy3 = p0[1] - p1[1] + p2[1] - p3[1];
    let g = 0, h = 0;
    if (Math.abs(dx3) > 1e-8 || Math.abs(dy3) > 1e-8) {
      const determinant = dx1 * dy2 - dx2 * dy1;
      if (Math.abs(determinant) < 1e-8) return null;
      g = (dx3 * dy2 - dx2 * dy3) / determinant;
      h = (dx1 * dy3 - dx3 * dy1) / determinant;
    }
    const matrix = [
      (p1[0] - p0[0] + g * p1[0]) / 520, (p1[1] - p0[1] + g * p1[1]) / 520, 0, g / 520,
      (p3[0] - p0[0] + h * p3[0]) / 112, (p3[1] - p0[1] + h * p3[1]) / 112, 0, h / 112,
      0, 0, 1, 0, p0[0], p0[1], 0, 1,
    ];
    return matrix.every(Number.isFinite) ? matrix : null;
  }

  function overlayPlate(picture, item, main) {
    picture.querySelector('.plate-overlay')?.remove();
    if (!item.plate_visible || !item.plate_url || !item.plate_corners) return;
    const width = item.source_width, height = item.source_height;
    if (!Number.isInteger(width) || !Number.isInteger(height) || width <= 0 || height <= 0) return;
    const matrix = projectPlate(item.plate_corners);
    if (!matrix || item.plate_corners.some(([x, y]) => x < 0 || y < 0 || x > width || y > height)) return;
    const document = picture.ownerDocument;
    const overlay = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    overlay.setAttribute('viewBox', `0 0 ${width} ${height}`);
    overlay.setAttribute('preserveAspectRatio', 'xMidYMid meet');
    overlay.setAttribute('aria-hidden', 'true');
    overlay.classList.add('plate-overlay');
    const viewport = document.createElementNS('http://www.w3.org/2000/svg', 'foreignObject');
    viewport.setAttribute('width', String(width));
    viewport.setAttribute('height', String(height));
    const plane = document.createElement('div');
    plane.style.cssText = `position:relative;width:${width}px;height:${height}px`;
    const plate = document.createElement('img');
    plate.src = item.plate_url;
    plate.alt = '';
    plate.width = 520;
    plate.height = 112;
    plate.className = 'projected-plate';
    plate.dataset.angle = String(item.view);
    plate.style.transform = `matrix3d(${matrix.join(',')})`;
    if (main) plate.id = 'car-plate';
    plane.append(plate);
    viewport.append(plane);
    overlay.append(viewport);
    picture.append(overlay);
  }

  function initGallery(document) {
    const payload = document.getElementById('vehicle-gallery-data');
    let photo = document.getElementById('car-photo');
    if (!payload || !photo) return;
    let photos;
    try { photos = JSON.parse(payload.textContent); } catch { return; }
    if (!Array.isArray(photos) || photos.length !== 2) return;
    const picture = photo.parentElement;
    const buttons = [...document.querySelectorAll('[data-photo]')];
    const count = document.getElementById('photo-count');
    let selection = 0;
    let selectedView = photos[0].view;
    const select = async item => {
      const request = ++selection;
      if (item.view === selectedView) {
        picture.removeAttribute('aria-busy');
        return;
      }
      picture.setAttribute('aria-busy', 'true');
      const next = photo.cloneNode(false);
      next.src = item.url;
      next.alt = item.alt;
      next.width = item.source_width;
      next.height = item.source_height;
      try {
        await next.decode();
      } catch {
        if (request === selection) picture.removeAttribute('aria-busy');
        return;
      }
      if (request !== selection) return;
      photo.replaceWith(next);
      photo = next;
      picture.dataset.angle = String(item.view);
      count.textContent = `${String(item.view).padStart(2, '0')} / 02`;
      overlayPlate(picture, item, true);
      for (const button of buttons) button.setAttribute('aria-pressed', String(Number(button.dataset.photo) === item.view));
      selectedView = item.view;
      picture.removeAttribute('aria-busy');
    };
    for (const button of buttons) {
      const item = photos.find(p => p.view === Number(button.dataset.photo));
      if (!item) continue;
      const thumbnail = button.querySelector('.thumbnail-picture');
      if (thumbnail) overlayPlate(thumbnail, item, false);
      button.addEventListener('click', () => select(item));
    }
    overlayPlate(picture, photos[0], true);
  }

  function initCatalog(document) {
    const payload = document.getElementById('catalog-photo-data');
    if (!payload) return;
    let rows;
    try { rows = JSON.parse(payload.textContent); } catch { return; }
    if (!Array.isArray(rows)) return;
    const photos = new Map(rows.map(row => [row.public_slug, row.photo]));
    for (const picture of document.querySelectorAll('.catalog-photo[data-vehicle]')) {
      const item = photos.get(picture.dataset.vehicle);
      if (item) overlayPlate(picture, item, false);
    }
  }

  function init(document) { initGallery(document); initCatalog(document); }
  if (typeof module !== 'undefined' && module.exports) module.exports = { projectPlate, initGallery, initCatalog };
  if (root.document) {
    if (root.document.readyState === 'loading') root.document.addEventListener('DOMContentLoaded', () => init(root.document), { once: true });
    else init(root.document);
  }
})(typeof window !== 'undefined' ? window : globalThis);

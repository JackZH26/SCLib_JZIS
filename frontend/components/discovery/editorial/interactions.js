import { createCrystalScene } from './crystal-scene';

export function mountResearchFeature(root, datasets, candidates) {
  const lifecycle = new AbortController();
  const observers = [];
  const objectURLs = new Set();
  const previousOverflow = document.body.style.overflow;
  const on = (target, event, callback) => target.addEventListener(event, callback, { signal: lifecycle.signal });
  let CRYSTAL_DATA = null, CrystalScene = null, variantIndex = 0;
  const $ = id => root.querySelector(`#${id}`);
  const all = selector => [...root.querySelectorAll(selector)];
  const stage = $('crystal-stage');
  const defaults = {n:2,az:-35,el:16,zoom:1,poly:true,cell:true,labels:false,boronOnly:false,dark:false};
  const state = {...defaults};
  let currentMaterial = candidates[0].tab, frame = 0, touchRotation = false, drag = null;
  const clamp = (x, lo, hi) => Math.max(lo, Math.min(hi, x));
  const pressed = (id, value) => $(id).setAttribute('aria-pressed', String(value));

  function svg(width, height) {
    // The archived renderer uses fixed-size axis labels. Keep their logical
    // canvas wide enough on phones, then scale the whole SVG uniformly.
    const logicalWidth = Math.max(width, 640);
    return CrystalScene.interactiveSVG(logicalWidth, height * logicalWidth / width, state).replace('fill="#f7f9fc"', 'fill="#f7f5ef"');
  }
  function requestRender() {
    if (frame || lifecycle.signal.aborted) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      if (!stage.clientWidth || lifecycle.signal.aborted) return;
      if (!CrystalScene) return;
      stage.innerHTML = svg(stage.clientWidth, stage.clientHeight);
      // One keyboard target per independent site avoids tabbing through periodic copies.
      const seen = new Set();
      stage.querySelectorAll('[data-base]').forEach(atom => {
        const key = atom.dataset.base;
        atom.setAttribute('tabindex', seen.has(key) ? '-1' : '0');
        seen.add(key);
      });
    });
  }
  function setView(view) {
    state.zoom = 1;
    state.boronOnly = view === 'boron';
    state.az = view === 'oblique' ? -35 : -90;
    state.el = view === 'oblique' ? 16 : view === 'boron' ? 90 : 0;
    all('[data-view]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.view === view)));
    requestRender();
  }
  function manualView() {
    all('[data-view]').forEach(b => b.setAttribute('aria-pressed', 'false'));
  }
  function zoom(factor) {
    state.zoom = clamp(state.zoom * factor, .5, 2.4);
    requestRender();
  }
  function inspectAtom(base) {
    const atom = CRYSTAL_DATA?.atoms[Number(base)];
    if (!atom) return;
    $('atom-title').textContent = `${atom.element} / cell site ${atom.id + 1}`;
    const info = $('atom-content');
    info.replaceChildren();
    const coord = document.createElement('p');
    coord.textContent = `Wyckoff ${atom.wyckoff}. Archived fractional coordinates: (${atom.fractional.map(x => x.toFixed(6)).join(', ')}).`;
    info.append(coord);
    if (atom.neighbors.length) {
      const distances = document.createElement('p');
      distances.textContent = 'Archived nearest neighbors: ' + atom.neighbors.map(n => `${n.element} ${n.distance_ang.toFixed(3)} Å`).join('; ') + '.';
      info.append(distances);
    }
    $('atom-inspector').hidden = false;
    $('close-atom').focus({preventScroll:true});
  }
  function closeAtom() { $('atom-inspector').hidden = true; }

  all('[data-material]').forEach(tab => {
    on(tab, 'click', () => selectMaterial(tab.dataset.material));
    on(tab, 'keydown', event => {
      if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
      event.preventDefault();
      const tabs = candidates.map(c => c.tab), index = tabs.indexOf(currentMaterial);
      const next = event.key === 'Home' ? tabs[0] : event.key === 'End' ? tabs.at(-1) : tabs[(index + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length];
      selectMaterial(next);
      $(`tab-${next}`).focus();
    });
  });
  function selectedCandidate() { return candidates.find(c => c.tab === currentMaterial); }
  function writeFormula(target, formula) {
    target.replaceChildren();
    for (const part of formula.match(/\d+(?:\.\d+)?|[^\d]+/g) ?? []) {
      if (/^\d/.test(part)) { const sub = document.createElement('sub'); sub.textContent = part; target.append(sub); }
      else target.append(document.createTextNode(part));
    }
  }
  function selectMaterial(material) {
    if (!candidates.some(c => c.tab === material)) return;
    currentMaterial = material; variantIndex = 0;
    const candidate = selectedCandidate();
    all('[data-material]').forEach(tab => {
      const selected = tab.dataset.material === material;
      tab.setAttribute('aria-selected', String(selected)); tab.tabIndex = selected ? 0 : -1;
    });
    $('crystal-panel').setAttribute('aria-labelledby', `tab-${material}`);
    $('milestone-label').textContent = `${candidate.id} / ${candidate.status}`;
    writeFormula($('material-formula'), candidate.formula);
    $('material-subtitle').textContent = candidate.structure;
    $('pairing-value').textContent = candidate.metric;
    $('pairing-unit').textContent = candidate.unit;
    $('pairing-value').classList.toggle('text-metric', !candidate.unit);
    $('pairing-label').textContent = candidate.metric_note;
    $('evidence-link').href = candidate.evidence;
    $('structure-variant').replaceChildren();
    candidate.variants.forEach((variant, index) => {
      const option = document.createElement('option'); option.value = String(index); option.textContent = variant.label;
      $('structure-variant').append(option);
    });
    $('structure-variant-control').hidden = candidate.variants.length < 2;
    closeAtom(); Object.assign(state, defaults);
    pressed('toggle-cell', true); pressed('toggle-poly', true); pressed('toggle-labels', false); pressed('toggle-repeat', true);
    $('toggle-repeat').textContent = '2 × 2 × 1';
    updateGeometry(); setView('oblique');
  }

  function updateGeometry() {
    const candidate = selectedCandidate(), variant = candidate.variants[variantIndex];
    const data = variant && datasets[variant.model];
    CRYSTAL_DATA = data ? {...data, polar_axis: candidate.polar_axis === true} : null;
    CrystalScene = CRYSTAL_DATA ? createCrystalScene(CRYSTAL_DATA) : null;
    all('.viewer-controls button, #touch-toggle, .detail-controls button').forEach(b => { b.disabled = !CrystalScene; });
    const filter = root.querySelector('[data-view="boron"]'); filter.textContent = candidate.filter_label;
    $('toggle-poly').textContent = candidate.poly_label;
    stage.setAttribute('aria-label', `Interactive ${candidate.id} ${candidate.name} crystal. Drag or use arrow keys to rotate; plus and minus to zoom.`);
    $('cif-link').hidden = !variant;
    if (variant) $('cif-link').href = `${root.dataset.assetBase}/${variant.cif}`;
    else $('cif-link').removeAttribute('href');
    $('cell-description').textContent = variant?.description ?? candidate.pending_message;
    $('rendering-description').textContent = candidate.rendering_note;
    $('element-legend').replaceChildren();
    stage.classList.toggle('model-unavailable', !CrystalScene);
    if (!CrystalScene) {
      stage.textContent = candidate.pending_message ?? 'This geometry could not load. Download its CIF or reload the page.';
      $('model-hint').textContent = variant ? 'The selected model could not load; other structures remain available.' : 'Source coordinates required before rendering.';
      return;
    }
    $('model-hint').textContent = touchRotation ? 'Touch rotation enabled. Drag to rotate; use + and − to zoom.' : 'Drag to rotate. Select an atom to inspect its archived coordinates.';
    Object.entries(CrystalScene.elements).forEach(([name, element]) => {
      if (!CRYSTAL_DATA.atoms.some(a => a.element === name)) return;
      const item = document.createElement('span'), dot = document.createElement('i');
      dot.className = 'element-dot'; dot.style.setProperty('--element', element.color); dot.setAttribute('aria-hidden','true');
      item.append(dot, document.createTextNode(name)); $('element-legend').append(item);
    });
  }

  try {
    const requested = new URL(window.location.href).searchParams.get('candidate');
    selectMaterial(candidates.find(c => c.id === requested)?.tab ?? candidates[0].tab);
    on($('structure-variant'), 'change', event => { variantIndex = Number(event.target.value); updateGeometry(); closeAtom(); requestRender(); });
    all('[data-view]').forEach(b => on(b, 'click', () => setView(b.dataset.view)));
    on($('zoom-in'), 'click', () => zoom(1.15));
    on($('zoom-out'), 'click', () => zoom(1 / 1.15));
    on($('reset-view'), 'click', () => {
      Object.assign(state, defaults);
      pressed('toggle-cell', true); pressed('toggle-poly', true); pressed('toggle-labels', false); pressed('toggle-repeat', true);
      $('toggle-repeat').textContent = '2 × 2 × 1';
      closeAtom(); setView('oblique');
    });
    [['toggle-cell','cell'],['toggle-poly','poly'],['toggle-labels','labels']].forEach(([id,key]) => {
      on($(id), 'click', () => {state[key] = !state[key]; pressed(id,state[key]); requestRender();});
    });
    on($('toggle-repeat'), 'click', () => {
      state.n = state.n === 2 ? 1 : 2;
      pressed('toggle-repeat', state.n === 2);
      $('toggle-repeat').textContent = `${state.n} × ${state.n} × 1`;
      requestRender();
    });
    on($('export-svg'), 'click', () => {
      const url = URL.createObjectURL(new Blob([svg(1600,1200)], {type:'image/svg+xml;charset=utf-8'}));
      const anchor = document.createElement('a');
      anchor.href = url; anchor.download = `${CRYSTAL_DATA.formula}_crystal_view.svg`;
      document.body.append(anchor); anchor.click(); anchor.remove();
      objectURLs.add(url);
      setTimeout(() => { URL.revokeObjectURL(url); objectURLs.delete(url); }, 1000);
    });
    on($('touch-toggle'), 'click', () => {
      touchRotation = !touchRotation;
      stage.classList.toggle('interacting',touchRotation);
      pressed('touch-toggle',touchRotation);
      $('touch-toggle').textContent = touchRotation ? 'Disable touch rotation' : 'Enable touch rotation';
      $('model-hint').textContent = touchRotation ? 'Touch rotation enabled. Drag to rotate; use + and − to zoom.' : 'Drag to rotate. Select an atom to inspect its archived coordinates.';
    });
    on(stage, 'pointerdown', e => {
      if (!CrystalScene || e.button !== 0 || (e.pointerType === 'touch' && !touchRotation)) return;
      drag = {id:e.pointerId,x:e.clientX,y:e.clientY,startX:e.clientX,startY:e.clientY,base:e.target.closest('[data-base]')?.dataset.base,moved:false};
      stage.setPointerCapture(e.pointerId);
    });
    on(stage, 'pointermove', e => {
      if (!drag || drag.id !== e.pointerId) return;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (Math.hypot(e.clientX-drag.startX,e.clientY-drag.startY) > 5) drag.moved = true;
      if (drag.moved) {
        state.az += dx * .4; state.el = clamp(state.el + dy * .35,-89.9,89.9);
        manualView(); requestRender();
      }
      drag.x = e.clientX; drag.y = e.clientY;
    });
    on(stage, 'pointerup', e => {
      if (!drag || drag.id !== e.pointerId) return;
      const done = drag; drag = null;
      if (stage.hasPointerCapture(e.pointerId)) stage.releasePointerCapture(e.pointerId);
      if (!done.moved && done.base !== undefined) inspectAtom(done.base);
    });
    on(stage, 'pointercancel', () => { drag = null; });
    on(stage, 'lostpointercapture', () => { drag = null; });
    on(stage, 'keydown', e => {
      if (!CrystalScene) return;
      const atom = e.target.closest('[data-base]');
      if (atom && (e.key === 'Enter' || e.key === ' ')) {e.preventDefault(); inspectAtom(atom.dataset.base); return;}
      if (['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)) {
        e.preventDefault(); stage.focus({preventScroll:true});
        state.az += e.key === 'ArrowRight' ? 8 : e.key === 'ArrowLeft' ? -8 : 0;
        state.el = clamp(state.el + (e.key === 'ArrowUp' ? -8 : e.key === 'ArrowDown' ? 8 : 0),-89.9,89.9);
        manualView(); requestRender();
      } else if (e.key === '+' || e.key === '=') {e.preventDefault(); zoom(1.15);}
      else if (e.key === '-') {e.preventDefault(); zoom(1 / 1.15);}
      else if (e.key === 'Escape') closeAtom();
    });
    on($('close-atom'), 'click', () => {closeAtom(); stage.focus({preventScroll:true});});
    const resize = new ResizeObserver(requestRender);
    resize.observe(stage); observers.push(resize);
    requestRender();
  } catch(error) {
    console.error('Crystal viewer could not initialize',error);
    stage.textContent = 'The crystal viewer could not load. The relaxed CIF remains available to download.';
  }

  const figureDialog = $('figure-dialog');
  const openDialog = dialog => {dialog.showModal(); document.body.style.overflow='hidden';};
  [figureDialog].forEach(dialog => {
    on(dialog, 'close', () => {document.body.style.overflow=previousOverflow;});
    on(dialog, 'click', e => {if(e.target === dialog) dialog.close();});
  });
  all('[data-figure]').forEach(button => on(button, 'click', () => {
    const image = $('figure-dialog-image');
    image.src = button.dataset.figure;
    image.alt = button.closest('figure').querySelector('img').alt;
    $('figure-dialog-title').textContent = button.dataset.title;
    $('figure-download').href = button.dataset.figure;
    $('figure-dialog-content').classList.remove('is-zoomed');
    pressed('figure-zoom',false); $('figure-zoom').textContent = 'Zoom in';
    openDialog(figureDialog);
  }));
  on($('figure-zoom'), 'click', () => {
    const enlarged = $('figure-dialog-content').classList.toggle('is-zoomed');
    pressed('figure-zoom',enlarged); $('figure-zoom').textContent = enlarged ? 'Fit to window' : 'Zoom in';
  });
  on($('figure-close'), 'click', () => figureDialog.close());
  all('.chapter-nav-mobile a').forEach(a => on(a, 'click', () => {a.closest('details').open=false;}));

  on($('copy-citation'), 'click', async () => {
    const text = $('citation-text').textContent.trim();
    try {
      if (!navigator.clipboard?.writeText) throw new Error('Clipboard unavailable');
      await navigator.clipboard.writeText(text);
      $('copy-status').textContent = 'Citation copied.';
      $('citation-fallback').hidden = true;
    } catch {
      const fallback = $('citation-fallback');
      fallback.value = text; fallback.hidden = false; fallback.focus(); fallback.select();
      $('copy-status').textContent = 'Automatic copying is unavailable in this browser. The citation is selected below; use your device’s Copy command.';
    }
  });
  if ('IntersectionObserver' in window) {
    const visible = new Map();
    const sections = all('.article-section, #resources');
    const observer = new IntersectionObserver(entries => {
      entries.forEach(entry => {if(entry.isIntersecting) visible.set(entry.target.id,entry); else visible.delete(entry.target.id);});
      const first = sections.filter(section => visible.has(section.id)).at(-1);
      if (!first) return;
      all('.chapter-nav a').forEach(link => {
        if(link.hash === `#${first.id}`) link.setAttribute('aria-current','location'); else link.removeAttribute('aria-current');
      });
    }, {rootMargin:'-95px 0px -55% 0px',threshold:0});
    sections.forEach(section => observer.observe(section)); observers.push(observer);
  }
  return () => {
    lifecycle.abort();
    cancelAnimationFrame(frame);
    observers.forEach(observer => observer.disconnect());
    objectURLs.forEach(url => URL.revokeObjectURL(url));
    if (figureDialog.open) { figureDialog.close(); document.body.style.overflow = previousOverflow; }
    stage.replaceChildren();
  };
}

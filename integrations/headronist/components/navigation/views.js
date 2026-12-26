/** Zero-dependency multi-view, 5-state surface, drawer, and theme controller. */
export function attachViews(root, options = {}) {
  if (!root) return () => {};
  const navButtons = [...root.querySelectorAll('[data-hd-view-target]')];
  const views = [...root.querySelectorAll('[data-hd-view]')];
  const shell = root.querySelector('.hd-workbench__shell') || root;
  const drawer = root.querySelector('[data-hd-drawer]');
  const drawerTitle = root.querySelector('[data-hd-drawer-title]');
  const drawerBody = root.querySelector('[data-hd-drawer-body]');
  const statePanels = [...root.querySelectorAll('[data-hd-state-slot]')];
  const statusEl = root.querySelector('[data-hd-live-status]');
  const themeBtn = root.querySelector('[data-hd-theme-toggle]');
  let lastTrigger = null;

  const announce = (msg) => { if (statusEl) statusEl.textContent = msg; };

  const selectView = (id, { updateHash = Boolean(options.syncHash), focus = false } = {}) => {
    if (!views.some(v => v.dataset.hdView === id)) return;
    for (const view of views) {
      const active = view.dataset.hdView === id;
      view.hidden = !active;
      if (active) {
        view.setAttribute('aria-hidden', 'false');
        const heading = view.querySelector('h1, h2');
        if (focus && heading) { heading.tabIndex = -1; heading.focus({ preventScroll: true }); }
      } else {
        view.setAttribute('aria-hidden', 'true');
      }
    }
    for (const btn of navButtons) {
      const current = btn.dataset.hdViewTarget === id;
      btn.setAttribute('aria-current', current ? 'page' : 'false');
    }
    if (updateHash && typeof location !== 'undefined' && location.hash !== '#' + id) {
      try { history.replaceState(null, '', '#' + id); } catch (_) {}
    }
    announce(`Viewing ${id}`);
  };

  const setViewState = (state) => {
    for (const panel of statePanels) {
      panel.hidden = panel.dataset.hdStateSlot !== state;
    }
    announce(`State set to ${state}`);
  };

  const openDrawer = ({ title = 'Details', body = '', trigger = null } = {}) => {
    if (!drawer) return;
    lastTrigger = trigger || document.activeElement;
    if (drawerTitle) drawerTitle.textContent = title;
    if (drawerBody) drawerBody.textContent = body;
    drawer.hidden = false;
    shell.setAttribute('data-hd-drawer-open', 'true');
    const closeBtn = drawer.querySelector('[data-hd-drawer-close]');
    if (closeBtn) closeBtn.focus();
  };

  const closeDrawer = () => {
    if (!drawer || drawer.hidden) return;
    drawer.hidden = true;
    shell.setAttribute('data-hd-drawer-open', 'false');
    if (lastTrigger && typeof lastTrigger.focus === 'function') lastTrigger.focus();
    lastTrigger = null;
  };

  const toggleTheme = () => {
    const doc = root.ownerDocument.documentElement;
    const next = doc.getAttribute('data-hd-theme') === 'light' ? 'dark' : 'light';
    if (next === 'light') doc.setAttribute('data-hd-theme', 'light');
    else doc.removeAttribute('data-hd-theme');
    if (themeBtn) themeBtn.textContent = next === 'light' ? 'Switch to dark' : 'Switch to light';
    announce(`Theme switched to ${next}`);
  };

  const onClick = (e) => {
    const viewBtn = e.target.closest('[data-hd-view-target]');
    if (viewBtn && root.contains(viewBtn)) {
      selectView(viewBtn.dataset.hdViewTarget, { focus: true });
      return;
    }
    const stateBtn = e.target.closest('[data-hd-set-state]');
    if (stateBtn && root.contains(stateBtn)) {
      setViewState(stateBtn.dataset.hdSetState);
      return;
    }
    const inspectBtn = e.target.closest('[data-hd-inspect-title]');
    if (inspectBtn && root.contains(inspectBtn)) {
      openDrawer({
        title: inspectBtn.dataset.hdInspectTitle,
        body: inspectBtn.dataset.hdInspectBody || '',
        trigger: inspectBtn,
      });
      return;
    }
    if (e.target.closest('[data-hd-drawer-close]')) {
      closeDrawer();
      return;
    }
    if (e.target.closest('[data-hd-theme-toggle]')) {
      toggleTheme();
    }
  };

  const onKeyDown = (e) => {
    if (e.key === 'Escape') closeDrawer();
  };

  const initialHash = options.syncHash && typeof location !== 'undefined' ? location.hash.slice(1) : '';
  const initialView = views.some(v => v.dataset.hdView === initialHash)
    ? initialHash
    : (options.defaultView || (views[0] && views[0].dataset.hdView));
  if (initialView) selectView(initialView, { updateHash: false });
  if (statePanels.length) setViewState(options.defaultState || 'populated');

  root.addEventListener('click', onClick);
  root.ownerDocument.addEventListener('keydown', onKeyDown);
  return () => {
    root.removeEventListener('click', onClick);
    root.ownerDocument.removeEventListener('keydown', onKeyDown);
  };
}

// Display only. Never submit forms, rebuild a player or change a recipe.
const key = 'studio.view.v1';
export function mountView(notify) {
  const buttons = document.querySelectorAll('#view button');
  const root = document.documentElement;
  function apply(value) {
    root.dataset.view = value === 'advanced' ? 'advanced' : 'easy';
    for (const button of buttons)
      button.setAttribute('aria-pressed', String(root.dataset.view === button.value));
  }
  let saved;
  try { saved = localStorage.getItem(key); } catch { /* Private browser */ }
  apply(saved);
  for (const button of buttons) {
    button.addEventListener('click', () => {
      if (button.value === root.dataset.view) return;
      apply(button.value);
      let status = button.textContent + ' view · Processing settings unchanged';
      try { localStorage.setItem(key, button.value); } catch { status += ' · This visit only'; }
      notify(status);
    });
  }
}

const appearance = document.querySelector('#theme');
appearance.value = document.documentElement.dataset.theme || 'system';
appearance.addEventListener('change', () => {
  const value = appearance.value;
  if (value === 'system') delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = value;
  try {
    localStorage.setItem('autosense-appearance', value);
  } catch {
    // The selected appearance still works when storage is unavailable.
  }
});

const run = document.querySelector('[data-run]');
if (run) {
  const button = run.querySelector('button');
  const feedback = run.querySelector('[role=status]');
  run.addEventListener('submit', () => {
    button.disabled = true;
    run.setAttribute('aria-busy', 'true');
    feedback.textContent = run.elements.mode.value === 'live'
      ? 'Waiting for Gemini...' : 'Validating offline assessment...';
  });
  window.addEventListener('pageshow', () => {
    button.disabled = false;
    run.removeAttribute('aria-busy');
    feedback.textContent = '';
  });
}

const controls = document.querySelector('#controls');
if (controls && globalThis.crypto?.randomUUID) {
  const feedback = document.querySelector('#lab-status');
  let sequence = 0;
  let pending = null;

  async function compare() {
    const body = new URLSearchParams(new FormData(controls));
    const signature = body.toString();
    if (signature === pending) return;

    pending = signature;
    const turn = ++sequence;
    feedback.textContent = 'Recalculating local policy...';
    body.set('key', crypto.randomUUID());

    try {
      const response = await fetch('/lab', {method: 'POST', body});
      if (response.status === 404) {
        if (turn === sequence) feedback.textContent = 'The parent assessment is no longer available. Export the displayed comparison or start a new scenario.';
        return;
      }
      if (!response.ok) throw new Error();
      const page = new DOMParser().parseFromString(await response.text(), 'text/html');
      const result = page.getElementById('comparison');
      if (!result) throw new Error();
      if (turn !== sequence) return;
      document.querySelector('#comparison').replaceWith(result);
      history.replaceState(null, '', response.url);
      feedback.textContent = 'Comparison updated. ' + result.dataset.summary;
    } catch {
      if (turn === sequence) {
        feedback.textContent = 'Could not update. The last result is unchanged. Recalculate or reload the scenario.';
      }
    } finally {
      if (turn === sequence) pending = null;
    }
  }

  controls.addEventListener('change', event => {
    if (event.target.matches('input[type=checkbox]')) compare();
  });
  controls.addEventListener('submit', event => {
    event.preventDefault();
    compare();
  });
}

import { createAlarm } from "./alarm.js";
import { read, store } from './storage.js';
import { compatibleUnits, displayQuantity, referenceFactor } from './scale.js';

const ui = JSON.parse(document.querySelector('#ui').textContent);
const base = document.body.dataset.base;
const locale = document.documentElement.lang;
const languageLinks = [...document.querySelectorAll('[data-language]')];

for (const link of languageLinks) {
  link.addEventListener('click', () => store('language', link.dataset.language));
}

const mute = document.querySelector('#mute');
let onMuteChange;
let muted = read('muted', false) === true;
function updateMute() {
  mute.dataset.muted = String(muted);
  mute.title = muted ? ui.unmute : ui.mute;
  mute.setAttribute('aria-label', mute.title);
}
updateMute();
mute.hidden = false;
mute.addEventListener('click', () => {
  muted = !muted;
  store('muted', muted);
  updateMute();
  onMuteChange?.(muted);
});

const theme = document.querySelector('#theme');
const systemTheme = matchMedia('(prefers-color-scheme: dark)');
let preference = read('theme', document.documentElement.dataset.theme);
function updateTheme() {
  const dark = preference === 'dark' || (preference === 'system' && systemTheme.matches);
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  theme.title = dark ? ui.light : ui.dark;
  theme.setAttribute('aria-label', theme.title);
  document.querySelector('meta[name="theme-color"]').content = dark ? '#091b30' : '#174957';
}
updateTheme();
theme.hidden = false;
systemTheme.addEventListener('change', updateTheme);
theme.addEventListener('click', () => {
  preference = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
  store('theme', preference);
  updateTheme();
});

const favourites = new Set(read('favourites', []));
const favouriteButtons = document.querySelectorAll('[data-favourite]');
for (const button of favouriteButtons) {
  const slug = button.dataset.favourite;
  button.hidden = false;
  button.setAttribute('aria-pressed', favourites.has(slug));
  button.addEventListener('click', () => {
    if (favourites.has(slug)) favourites.delete(slug);
    else favourites.add(slug);
    store('favourites', [...favourites]);
    button.setAttribute('aria-pressed', favourites.has(slug));
    updateCollection();
  });
}

const filters = document.querySelector('#filters');
const rows = [...document.querySelectorAll('.recipe-row')];
const collator = new Intl.Collator(locale, { sensitivity: 'base' });
const normalise = text => text.toLocaleLowerCase(locale).normalize('NFD').replace(/\p{M}/gu, '');

function updateCollection() {
  if (!filters) return;
  const query = normalise(filters.querySelector('#search').value).trim().split(/\s+/);
  const category = filters.querySelector('#category').value;
  const tag = filters.querySelector('#tag').value;
  const onlyFavourites = filters.querySelector('#only-favourites').checked;
  const list = document.querySelector('#recipes');
  let visible = 0;
  rows.sort((a, b) => collator.compare(a.dataset.title, b.dataset.title));
  for (const row of rows) {
    const data = row.dataset;
    row.hidden = !query.every(word => normalise(data.search).includes(word)) ||
      (category && category !== data.category) ||
      (tag && !JSON.parse(data.tags).includes(tag)) ||
      (onlyFavourites && !favourites.has(data.slug));
    if (!row.hidden) visible++;
  }
  // Avoid moving a focused favourite button when filtering leaves the order intact.
  if (rows.some((row, index) => list.children[index] !== row)) list.append(...rows);
  document.querySelector('#empty').hidden = visible > 0;
}

if (filters) {
  filters.hidden = false;
  filters.addEventListener('submit', event => event.preventDefault());
  filters.addEventListener('input', updateCollection);
  updateCollection();
}

const recipe = document.querySelector('#recipe-data');
if (recipe) setupRecipe(JSON.parse(recipe.textContent));

function setupRecipe(data) {
  const servings = document.querySelector('#servings');
  const actual = document.querySelector('#actual-servings');
  const multipliers = [...document.querySelectorAll('[data-factor]')];
  const quantities = Array.from(document.querySelectorAll('[data-quantity], [data-list-quantity]'), node => {
    const quantity = node.hasAttribute('data-list-quantity')
      ? data.ingredientList[Number(node.dataset.listQuantity)].quantity
      : data.ingredients[Number(node.dataset.quantity)].quantity;
    return { node, quantity };
  });
  const max = Number(servings.max);
  const requested = Number(new URL(location.href).searchParams.get('servings'));
  let current = data.servings;

  function applyServings(value, editing = false) {
    if (!Number.isFinite(value) || value < Number(servings.min) || value > max) return false;
    current = value;
    const shown = Number(value.toFixed(2));
    if (!editing) servings.value = shown;
    actual.textContent = shown.toLocaleString(locale) + ' · ' + ui.portions;
    const factor = current / data.servings;
    for (const { node, quantity } of quantities) {
      node.textContent = displayQuantity(quantity, factor, data.locale);
      if (quantity.fixed) node.title = ui.fixed;
    }
    for (const button of multipliers) {
      button.setAttribute('aria-pressed', factor === Number(button.dataset.factor));
    }
    for (const link of languageLinks) {
      const url = new URL(link.href);
      url.searchParams.set('servings', current);
      link.href = url.href;
    }
    return true;
  }

  if (!applyServings(requested)) applyServings(data.servings);
  document.querySelector('#portions').hidden = false;
  servings.addEventListener('input', () => {
    if (servings.validity.valid) {
      applyServings(servings.valueAsNumber, true);
    }
  });
  servings.addEventListener('blur', () => applyServings(current));
  for (const button of document.querySelectorAll('[data-delta]')) {
    button.addEventListener('click', () => {
      const delta = Number(button.dataset.delta);
      const next = delta < 0 ? Math.ceil(current) - 1 : Math.floor(current) + 1;
      applyServings(Math.min(max, Math.max(Math.min(current, 1), next)));
    });
  }
  for (const button of multipliers) {
    button.addEventListener('click', () => applyServings(data.servings * Number(button.dataset.factor)));
  }

  const key = 'checked:' + data.slug + ':' + data.source;
  const checked = new Set(read(key, []));
  for (const input of document.querySelectorAll('[data-check]')) {
    input.hidden = false;
    input.checked = checked.has(input.dataset.check);
    input.addEventListener('change', () => {
      if (input.checked) checked.add(input.dataset.check);
      else checked.delete(input.dataset.check);
      store(key, [...checked]);
    });
  }

  const form = document.querySelector('#reference-form');
  const reference = document.querySelector('#reference');
  const available = document.querySelector('#available');
  const units = document.querySelector('#reference-unit');
  const status = document.querySelector('#reference-status');
  const definitions = data.ingredients.filter(item => !item.mention || item.quantity);
  for (const [index, item] of data.ingredients.entries()) {
    if (item.mention || item.reference || !item.quantity ||
        referenceFactor(item.quantity, 1, item.quantity.unit) === null ||
        definitions.filter(other => other.name === item.name).length !== 1) continue;
    reference.add(new Option(item.name, index));
  }

  function updateReferenceUnits() {
    const quantity = data.ingredients[Number(reference.value)].quantity;
    const options = compatibleUnits(quantity.unit);
    units.replaceChildren(...options.map(unit => new Option(unit, unit)));
    units.value = options.find(unit => unit.toLowerCase() === quantity.unit.toLowerCase()) ?? options[0];
    document.querySelector('#reference-unit-label').hidden = !quantity.unit;
    status.textContent = '';
  }
  if (reference.options.length) {
    updateReferenceUnits();
    reference.addEventListener('change', updateReferenceUnits);
    form.addEventListener('submit', event => {
      event.preventDefault();
      const quantity = data.ingredients[Number(reference.value)].quantity;
      const factor = referenceFactor(quantity, available.valueAsNumber, units.value);
      status.textContent = factor && applyServings(data.servings * factor) ? '' : ui.invalid;
    });
  } else {
    for (const control of form.elements) control.disabled = true;
    status.textContent = ui.no_reference;
  }
  setupTimers();
  setupWakeLock();
  const print = document.querySelector('#print');
  const printText = document.querySelector('#print-text');
  for (const button of [print, printText].filter(Boolean)) {
    button.hidden = false;
    button.addEventListener('click', () => {
      document.body.classList.toggle('print-text', button === printText);
      window.print();
    });
  }
  window.addEventListener('afterprint', () => document.body.classList.remove('print-text'));
}

function setupTimers() {
  const alarm = createAlarm(base + "audio/timer.wav", document.querySelector("#stop-alarm"));
  const active = new Map();
  onMuteChange = silent => {
    if (silent) alarm.stop();
    else if (active.size) alarm.prepare();
  };
  let interval;
  function tick() {
    for (const [button, timer] of active) {
      const seconds = Math.max(0, Math.ceil((timer.end - Date.now()) / 1000));
      if (seconds === 0) {
        active.delete(button);
        button.textContent = ui.start_timer;
        button.setAttribute('aria-label', timer.label);
        button.nextElementSibling.textContent = ' ' + ui.timer_done;
        if (!muted) alarm.ring(button);
      } else {
        const clock = Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
        button.textContent = clock;
      }
    }
    if (!active.size) {
      clearInterval(interval);
      interval = undefined;
    }
  }
  for (const button of document.querySelectorAll('[data-seconds]')) {
    button.hidden = false;
    const label = button.getAttribute('aria-label');
    button.addEventListener('click', () => {
      button.nextElementSibling.textContent = '';
      if (active.has(button)) {
        active.delete(button);
        button.textContent = ui.start_timer;
        button.setAttribute('aria-label', label);
      } else {
        alarm.stop();
        if (!muted) alarm.prepare();
        active.set(button, { end: Date.now() + Number(button.dataset.seconds) * 1000, label });
        button.setAttribute('aria-label', ui.stop_timer);
        interval ??= setInterval(tick, 250);
      }
      tick();
    });
  }
  document.addEventListener('visibilitychange', tick);
}

function setupWakeLock() {
  if (!navigator.wakeLock) return;
  const button = document.querySelector('#wake');
  const status = document.querySelector('#wake-status');
  let wanted = false;
  let lock;
  async function acquire() {
    if (!wanted || document.hidden || (lock && !lock.released)) return;
    try {
      lock = await navigator.wakeLock.request('screen');
      if (!wanted) await lock.release();
    } catch {
      wanted = false;
      button.setAttribute('aria-pressed', 'false');
      status.textContent = ui.wake_failed;
    }
  }
  button.hidden = false;
  button.addEventListener('click', async () => {
    wanted = !wanted;
    status.textContent = '';
    button.setAttribute('aria-pressed', wanted);
    if (wanted) await acquire();
    else if (lock) await lock.release();
  });
  window.addEventListener('pagehide', () => {
    wanted = false;
    button.setAttribute('aria-pressed', 'false');
    status.textContent = '';
    if (lock && !lock.released) lock.release();
  });
  document.addEventListener('visibilitychange', acquire);
}

const offline = document.querySelector('#offline');
offline.hidden = false;
offline.textContent = ui.unavailable;
if ('serviceWorker' in navigator) {
  const serviceWorker = navigator.serviceWorker;
  function checkOffline() {
    const controller = serviceWorker.controller;
    offline.dataset.ready = 'false';
    offline.textContent = controller ? ui.waiting : ui.unavailable;
    if (!controller) return;
    const channel = new MessageChannel();
    const timeout = setTimeout(() => {
      channel.port1.close();
      if (serviceWorker.controller === controller) offline.textContent = ui.unavailable;
    }, 5000);
    channel.port1.onmessage = ({ data }) => {
      clearTimeout(timeout);
      channel.port1.close();
      if (serviceWorker.controller !== controller) return;
      offline.dataset.ready = String(data.complete === true);
      offline.textContent = data.complete ? ui.offline : ui.unavailable;
    };
    controller.postMessage({ type: 'offline-status' }, [channel.port2]);
  }
  serviceWorker.addEventListener('controllerchange', checkOffline);
  window.addEventListener('online', checkOffline);
  window.addEventListener('offline', checkOffline);
  window.addEventListener('pageshow', checkOffline);
  serviceWorker.register(base + 'sw.js', { updateViaCache: 'none' }).then(registration => {
    if (!registration.active) offline.textContent = ui.waiting;
    const watch = worker => worker.addEventListener('statechange', () => {
      if (worker.state === 'redundant' && !serviceWorker.controller) offline.textContent = ui.unavailable;
    });
    if (registration.installing) watch(registration.installing);
    registration.addEventListener('updatefound', () => watch(registration.installing));
    checkOffline();
  }).catch(() => { offline.textContent = ui.unavailable; });
}

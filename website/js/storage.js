const prefix = document.body.dataset.base + ':';
const memory = new Map();

export function read(key, fallback = null) {
  try {
    const value = localStorage.getItem(prefix + key);
    if (value !== null) return JSON.parse(value);
  } catch {
    // Storage can be blocked in private browsing or by browser policy.
  }
  return memory.get(key) ?? fallback;
}

export function store(key, value) {
  memory.set(key, value);
  try {
    localStorage.setItem(prefix + key, JSON.stringify(value));
  } catch {
    // Keep preferences usable for the current page.
  }
}

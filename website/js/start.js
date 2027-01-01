import { read } from './storage.js';

const links = [...document.querySelectorAll('[data-language]')];
const preferred = read('language');
const candidates = [preferred, navigator.language.split("-")[0].toLowerCase() === "it" ? "it" : "en", document.body.dataset.default];
for (const candidate of candidates) {
  const match = candidate && links.find(link => link.dataset.language === candidate.toLowerCase().split('-')[0]);
  if (match) {
    location.replace(match.href);
    break;
  }
}

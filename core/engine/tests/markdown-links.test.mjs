// Liens du Portal (Monsieur 18/12) : jamais la syntaxe ni l'adresse entière à l'écran. node --test markdown-links.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
// le module du Portal démarre l'interface au chargement : on ne prend que sa partie Markdown
const src = readFileSync(new URL('../walter_engine/ui/app.js', import.meta.url), 'utf8');
const part = src.slice(src.indexOf('export function esc('), src.indexOf('const RE = {'));
const { inline } = await import('data:text/javascript,' + encodeURIComponent(part));
const text = (h) => h.replace(/<[^>]+>/g, '');
const href = (h) => /href="([^"]*)"/.exec(h)?.[1];

test('la forme de Dot : [texte](<adresse>)', () => {
  const h = inline('limite distincte. [Règles d’usage OpenAI](<https://help.openai.com/en/articles/20001733-x?utm_source=chatgpt.com>)');
  assert.equal(text(h), 'limite distincte. Règles d’usage OpenAI');
  assert.equal(href(h), 'https://help.openai.com/en/articles/20001733-x?utm_source=chatgpt.com');
});
test('titre, parenthèses, gras, plusieurs liens', () => {
  assert.equal(text(inline('[a](https://x.fr/p "Titre") et [b](<https://y.fr/q> "T")')), 'a et b');
  const p = inline('[Paris](https://fr.wikipedia.org/wiki/Paris_(Texas)).');
  assert.equal(text(p), 'Paris.'); assert.equal(href(p), 'https://fr.wikipedia.org/wiki/Paris_(Texas)');
  assert.equal(inline('**[a](https://x.fr)**').startsWith('<strong><a '), true);
  assert.equal(href(inline('[a](<https://x.fr/un deux(3)>)')), 'https://x.fr/un%20deux%283%29');
});
test('adresse nue ou entre chevrons : domaine/chemin, sans paramètres', () => {
  for (const s of ['https://www.x.fr/a/b?c=1&d=2', '<https://www.x.fr/a/b?c=1&d=2>', '**https://www.x.fr/a/b?c=1&d=2**']) {
    assert.equal(text(inline(s)), 'x.fr/a/b'); assert.equal(href(inline(s)), 'https://www.x.fr/a/b?c=1&amp;d=2');
  }
  assert.equal(text(inline('voir (https://x.fr/a).')), 'voir (x.fr/a).');
});
test('le code reste tel quel, rien de dangereux ne passe', () => {
  assert.equal(text(inline('`[a](<https://x.fr>)`')), '[a](&lt;https://x.fr&gt;)');
  assert.equal(href(inline('[a](<javascript:alert(1)>)')), undefined);
  const h = inline('[<img src=x onerror=1>](<https://x.fr/"onmouseover="1>)');
  assert.equal(/<img|"onmouseover="/.test(h), false);
  assert.equal(inline('a < b & c'), 'a &lt; b &amp; c');
});
test('fichiers du moteur : ouvrir et télécharger', () => {
  assert.match(inline('[f.pdf](</files/abc123/f.pdf>)'), /class="md-open" href="\/files\/abc123\/f\.pdf"/);
});

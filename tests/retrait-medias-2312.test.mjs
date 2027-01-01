// Retrait et duree de garde des images (audit du 23/12/2026, H2). Tout se passe dans un depot
// d'essai jetable avec un faux « origin » local : ni GitHub, ni reseau.
//   node --test tests/retrait-medias-2312.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, copyFileSync, writeFileSync, readFileSync, readdirSync, rmSync } from 'node:fs';
import { execFileSync, spawnSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const RACINE = join(dirname(fileURLToPath(import.meta.url)), '..');
const URL_MEDIA = 'https://guidou2013-bot.github.io/soirees28-reels/media/';
const jour = (n) => new Date(Date.now() + n * 86400e3).toISOString().slice(0, 10) + 'T12:00';
const post = (id, statut, n, x = {}) => ({ id, titre: id, type: 'photo', image: URL_MEDIA + (x.fichier || id + '.jpg'), caption: '', quand: jour(n), statut, ...x });

function monter(posts) {
  const d = mkdtempSync(join(tmpdir(), 'reels-essai-')); const depot = join(d, 'depot'); const origine = join(d, 'origine.git');
  const git = (...a) => execFileSync('git', a, { cwd: depot, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] });
  mkdirSync(join(depot, 'media'), { recursive: true });
  for (const f of ['ajouter.mjs', 'depot.mjs']) copyFileSync(join(RACINE, f), join(depot, f));
  writeFileSync(join(depot, 'lieux-arretes.json'), '{"surs":[],"proches":[],"autres":[]}');
  writeFileSync(join(depot, 'schedule.json'), JSON.stringify({ timezone: 'Europe/Paris', posts }));
  for (const p of posts) writeFileSync(join(depot, 'media', p.image.split('/').pop()), 'image ' + p.id);
  execFileSync('git', ['init', '-q', '--bare', '-b', 'main', origine]);
  git('init', '-q', '-b', 'main'); git('config', 'user.name', 'essai'); git('config', 'user.email', 'essai@exemple.invalid');
  git('remote', 'add', 'origin', origine); git('add', '-A'); git('commit', '-q', '-m', 'depart'); git('push', '-q', 'origin', 'main');
  return {
    lancer: (...a) => { const r = spawnSync('node', ['ajouter.mjs', ...a], { cwd: depot, encoding: 'utf8' }); return { code: r.status, sortie: r.stdout + r.stderr }; },
    ajouter: (quand) => { // fetch remplace : GitHub Pages n'est jamais appele
      writeFileSync(join(d, 'flyer.jpg'), 'image'); writeFileSync(join(d, 'leg.txt'), 'legende');
      const faux = 'data:text/javascript,globalThis.fetch=async()=>({ok:true})';
      const r = spawnSync('node', ['--import', faux, 'ajouter.mjs', join(d, 'flyer.jpg'), quand, join(d, 'leg.txt'), '--titre', 'essai post'], { cwd: depot, encoding: 'utf8' }); return { code: r.status, sortie: r.stdout + r.stderr };
    },
    medias: () => readdirSync(join(depot, 'media')).sort(),
    enLigne: () => git('ls-tree', '--name-only', 'origin/main', 'media/').trim().split('\n').map((x) => x.replace('media/', '')).filter(Boolean).sort(),
    statut: (id) => JSON.parse(readFileSync(join(depot, 'schedule.json'), 'utf8')).posts.find((p) => p.id === id).statut,
    vieillir: (id, quand) => { const f = join(depot, 'schedule.json'); const s = JSON.parse(readFileSync(f, 'utf8')); s.posts.find((p) => p.id === id).quand = quand; writeFileSync(f, JSON.stringify(s)); },
    fermer: () => rmSync(d, { recursive: true, force: true, maxRetries: 5 }),
  };
}

test('retirer : la publication est annulee et son fichier supprime, en local et sur origin', () => {
  const m = monter([post('a', 'planifie', 3), post('b', 'planifie', 3)]);
  try {
    const r = m.lancer('retirer', 'a');
    assert.equal(r.code, 0, r.sortie); assert.equal(m.statut('a'), 'annule');
    assert.deepEqual(m.medias(), ['b.jpg']); assert.deepEqual(m.enLigne(), ['b.jpg']);
  } finally { m.fermer(); }
});

test('retirer : deja publiee = fichier efface quand meme, statut garde ; fichier partage avec un post a venir = garde', () => {
  const m = monter([post('a', 'publie', -2, { ig_done: true, fb_done: true }), post('c', 'annule', 1, { fichier: 'commun.jpg' }), post('d', 'planifie', 1, { fichier: 'commun.jpg' })]);
  try {
    const r = m.lancer('retirer', 'a');
    assert.equal(r.code, 0, r.sortie); assert.match(r.sortie, /a la main/); assert.equal(m.statut('a'), 'publie');
    assert.deepEqual(m.enLigne(), ['commun.jpg']);
    m.lancer('retirer', 'c'); assert.deepEqual(m.enLigne(), ['commun.jpg']);
  } finally { m.fermer(); }
});

test('purge : liste sans rien effacer, puis efface seulement ce qui est fini depuis plus de 7 jours', () => {
  const m = monter([post('vieux', 'publie', -10), post('annule', 'annule', -10), post('recent', 'publie', -3), post('avenir', 'planifie', 5), post('retard', 'partiel', -10)]);
  try {
    const l = m.lancer('purge'); assert.match(l.sortie, /2 fichier\(s\)/); assert.equal(m.medias().length, 5);
    const r = m.lancer('purge', '--effacer'); assert.equal(r.code, 0, r.sortie);
    assert.deepEqual(m.enLigne(), ['avenir.jpg', 'recent.jpg', 'retard.jpg']);
  } finally { m.fermer(); }
});

test('une adresse piegee dans le planning ne sort jamais du dossier media', () => {
  const piege = post('x', 'publie', -10); piege.image = URL_MEDIA + '..%2Fajouter.mjs';
  const m = monter([post('a', 'planifie', 3), piege]);
  try {
    assert.equal(m.lancer('purge', '--effacer').code, 0);
    assert.equal(m.lancer('purge').code, 0, 'ajouter.mjs est toujours la');
  } finally { m.fermer(); }
});

test('ajout : aucun media efface tout seul, meme apres une purge lancee a la main (C14)', () => {
  const m = monter([post('vieux', 'publie', -10), post('recent', 'publie', -3)]);
  try {
    const r = m.ajouter(jour(4));
    assert.equal(r.code, 0, r.sortie); assert.equal(m.enLigne().length, 3); assert.ok(m.enLigne().includes('vieux.jpg'));
    assert.match(m.lancer('purge').sortie, /Rien n'est efface/); assert.ok(m.enLigne().includes('vieux.jpg'));
    assert.equal(m.lancer('purge', '--effacer').code, 0); assert.ok(!m.enLigne().includes('vieux.jpg'));
    m.vieillir('recent', jour(-20));
    assert.equal(m.ajouter(jour(5)).code, 0); assert.ok(m.enLigne().includes('recent.jpg'), 'pas de purge automatique ensuite');
  } finally { m.fermer(); }
});

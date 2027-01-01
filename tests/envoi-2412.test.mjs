// Envoi du planning (24/12/2026) : reseau coupe puis revenu, PC et robot de GitHub qui ecrivent en
// meme temps, commande coupee au milieu. Depots jetables avec un « origin » local, aucun reseau.
//   node --test tests/envoi-2412.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, copyFileSync, writeFileSync, readFileSync, renameSync, rmSync, existsSync } from 'node:fs';
import { execFileSync, spawnSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { reunir } from '../depot.mjs';

const RACINE = join(dirname(fileURLToPath(import.meta.url)), '..');
const jour = (n) => new Date(Date.now() + n * 86400e3).toISOString().slice(0, 10) + 'T12:00';
const post = (id, x = {}) => ({ id, titre: id, type: 'photo', image: `https://guidou2013-bot.github.io/soirees28-reels/media/${id}.jpg`, caption: '', quand: jour(3), statut: 'planifie', ...x });

function monter(posts) {
  const d = mkdtempSync(join(tmpdir(), 'reels-envoi-')); const origine = join(d, 'origine.git');
  const g = (cwd, ...a) => execFileSync('git', a, { cwd, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }).trim();
  const regler = (c) => { for (const [k, v] of [['user.name', 'essai'], ['user.email', 'essai@exemple.invalid'], ['core.autocrlf', 'true'], ['core.hooksPath', join(d, 'aucun')]]) g(c, 'config', k, v); };
  const pc = join(d, 'pc'); mkdirSync(join(pc, 'media'), { recursive: true });
  g(d, 'init', '-q', '--bare', '-b', 'main', origine); g(pc, 'init', '-q', '-b', 'main'); regler(pc);
  for (const f of ['ajouter.mjs', 'depot.mjs']) copyFileSync(join(RACINE, f), join(pc, f));
  writeFileSync(join(pc, 'lieux-arretes.json'), '{"surs":[],"proches":[],"autres":[]}');
  writeFileSync(join(pc, 'schedule.json'), JSON.stringify({ timezone: 'Europe/Paris', posts }, null, 2) + '\n');
  for (const p of posts) writeFileSync(join(pc, 'media', `${p.id}.jpg`), p.id);
  g(pc, 'remote', 'add', 'origin', origine); g(pc, 'add', '-A'); g(pc, 'commit', '-qm', 'depart'); g(pc, 'push', '-q', 'origin', 'main');
  const lancer = (cwd, ...a) => { const r = spawnSync('node', a, { cwd, encoding: 'utf8', env: { ...process.env, DEPOT_ATTENTE_MS: '10' } }); return { code: r.status, sortie: r.stdout + r.stderr }; };
  const modifier = (c, f) => { const p = join(c, 'schedule.json'); const s = JSON.parse(readFileSync(p, 'utf8')); f(s.posts, s); writeFileSync(p, JSON.stringify(s, null, 2)); };
  let n = 0;
  return {
    d, pc, g, lancer, modifier,
    pcLance: (...a) => lancer(pc, 'ajouter.mjs', ...a),
    ajouter(titre, quand = jour(4)) { writeFileSync(join(d, 'f.jpg'), 'image'); writeFileSync(join(d, 'l.txt'), 'legende'); return lancer(pc, '--import', 'data:text/javascript,globalThis.fetch=async()=>({ok:true})', 'ajouter.mjs', join(d, 'f.jpg'), quand, join(d, 'l.txt'), '--titre', titre); },
    /** Copie superficielle, comme actions/checkout. */
    robot() { const c = join(d, `robot${++n}`); g(d, 'clone', '-q', '--depth', '1', pathToFileURL(origine).href, c); regler(c); return c; },
    couper: () => renameSync(origine, origine + '.coupe'), retablir: () => renameSync(origine + '.coupe', origine),
    enLigne: () => JSON.parse(g(d, '--git-dir', origine, 'show', 'main:schedule.json')),
    medias: () => g(d, '--git-dir', origine, 'ls-tree', '--name-only', 'main', 'media/').split('\n'),
    fermer: () => rmSync(d, { recursive: true, force: true, maxRetries: 5 }),
  };
}
const essai = (nom, posts, f) => test(nom, () => { const m = monter(posts); try { f(m); } finally { m.fermer(); } });

essai('ajout sans reseau : dit, garde ; « envoyer » finit le travail', [post('a')], (m) => {
  m.couper(); const r = m.ajouter('neuf');
  assert.equal(r.code, 1); assert.match(r.sortie, /PAS envoye en ligne/); assert.doesNotMatch(r.sortie, /OK :/);
  assert.equal(m.pcLance('envoyer').code, 1, 'toujours coupe : toujours dit');
  m.retablir(); assert.equal(m.enLigne().posts.length, 1);
  const e = m.pcLance('envoyer'); assert.equal(e.code, 0, e.sortie);
  assert.equal(m.enLigne().posts.length, 2); assert.ok(m.medias().some((x) => /neuf/.test(x)));
  assert.equal(m.pcLance('envoyer').code, 0, 'rien a envoyer : sans erreur');
});

essai('retrait sans reseau, puis second essai : retire en ligne, fichier compris', [post('a'), post('b')], (m) => {
  const r0 = (m.couper(), m.pcLance('retirer', 'a')); assert.equal(r0.code, 1, r0.sortie); m.retablir();
  // coupure APRES l'annulation locale : le second essai n'a plus rien a changer, il doit envoyer quand meme
  m.modifier(m.pc, (l) => { l[0].statut = 'annule'; }); rmSync(join(m.pc, 'media', 'a.jpg')); m.g(m.pc, 'add', '-A'); m.g(m.pc, 'commit', '-qm', 'retirer a');
  const r = m.pcLance('retirer', 'a'); assert.equal(r.code, 0, r.sortie);
  assert.equal(m.enLigne().posts[0].statut, 'annule'); assert.deepEqual(m.medias(), ['media/b.jpg']);
});

essai('le robot publie pendant que le PC ajoute : rien ne se perd, dans les deux ordres', [post('a')], (m) => {
  for (const [i, pcDabord] of [true, false].entries()) {
    const c = m.robot();
    m.modifier(c, (l) => { l.at(-1).fb_done = true; l.at(-1).statut = 'partiel'; l.at(-1).fb_post_id = `fb${i}`; }); // derniere ligne : la meme zone que l'ajout
    const robot = () => { const r = m.lancer(c, 'depot.mjs', 'etat'); assert.equal(r.code, 0, r.sortie); };
    const pc = () => { const r = m.ajouter(`neuf ${i}`); assert.equal(r.code, 0, r.sortie); };
    const avant = m.enLigne().posts.at(-1).id;
    if (pcDabord) { pc(); robot(); } else { robot(); pc(); }
    const { posts } = m.enLigne(); assert.equal(posts.length, 2 + i);
    assert.equal(posts.find((p) => p.id === avant).fb_post_id, `fb${i}`); assert.equal(posts.at(-1).statut, 'planifie');
  }
});

essai('le PC annule pendant que Facebook part : annulee, et la trace Facebook reste', [post('a')], (m) => {
  const c = m.robot(); m.modifier(c, (l) => { Object.assign(l[0], { fb_done: true, statut: 'partiel' }); });
  assert.equal(m.pcLance('retirer', 'a').code, 0); const r = m.lancer(c, 'depot.mjs', 'etat'); assert.equal(r.code, 0, r.sortie);
  assert.deepEqual([m.enLigne().posts[0].statut, m.enLigne().posts[0].fb_done], ['annule', true]);
});

essai('annulee puis remise : acceptee ; annulee mais deja sur Facebook : refusee', [post('x')], (m) => {
  const q = jour(4); assert.equal(m.ajouter('neuf', q).code, 0); const id = m.enLigne().posts[1].id;
  assert.equal(m.ajouter('neuf', q).code, 1, 'deja presente');
  assert.equal(m.pcLance('retirer', id).code, 0); const r = m.ajouter('neuf', q); assert.equal(r.code, 0, r.sortie);
  assert.deepEqual(m.enLigne().posts.map((p) => p.statut), ['planifie', 'planifie']); assert.ok(m.medias().includes(`media/${id}.jpg`));
  m.modifier(m.pc, (l) => { l[1].fb_done = true; }); m.pcLance('retirer', id); assert.equal(m.ajouter('neuf', q).code, 1);
});

essai('ancien rebase reste ouvert : repris proprement', [post('a')], (m) => {
  const c = m.robot(); m.modifier(c, (l) => { l[0].titre = 'robot'; }); m.lancer(c, 'depot.mjs', 'etat');
  m.modifier(m.pc, (l) => { l[0].titre = 'pc'; l[0].caption = 'pc'; }); m.g(m.pc, 'commit', '-qam', 'pc'); m.g(m.pc, 'fetch', '-q');
  assert.equal(spawnSync('git', ['rebase', 'origin/main'], { cwd: m.pc }).status, 1); assert.ok(existsSync(join(m.pc, '.git', 'rebase-merge')));
  const r = m.pcLance('envoyer'); assert.equal(r.code, 0, r.sortie); assert.equal(m.enLigne().posts[0].caption, 'pc');
});

essai('un autre fichier change des deux cotes : refus dit, rien d\'ecrase', [post('a')], (m) => {
  const c = m.robot(); writeFileSync(join(c, 'depot.mjs'), readFileSync(join(c, 'depot.mjs'), 'utf8').replace('ENVOI', 'ENVOI A')); m.g(c, 'commit', '-qam', 'x'); m.g(c, 'push', '-q', 'origin', 'HEAD:main');
  writeFileSync(join(m.pc, 'depot.mjs'), readFileSync(join(m.pc, 'depot.mjs'), 'utf8').replace('ENVOI', 'ENVOI B')); m.g(m.pc, 'commit', '-qam', 'y');
  const r = m.pcLance('envoyer'); assert.equal(r.code, 1); assert.match(r.sortie, /depot\.mjs/); assert.ok(!existsSync(join(m.pc, '.git', 'MERGE_HEAD')));
});

test('reunion : champ efface d\'un cote = efface ; publie passe avant annule ; reglages gardes', () => {
  const b = { posts: [{ id: 'a', statut: 'planifie', ig_error: 'x' }] };
  const r = reunir(b, { purge_active: 'd', posts: [{ id: 'a', statut: 'annule', ig_error: 'x' }] }, { posts: [{ id: 'a', statut: 'publie' }] });
  assert.deepEqual(r, { purge_active: 'd', posts: [{ id: 'a', statut: 'publie' }] });
});

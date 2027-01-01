// Lieu qui ne veut plus etre relaye (31/12/2026) : ajouter.mjs le refuse. Depot jetable, « origin » local, aucun reseau.
// tests/arrets-essai.json : empreintes de deux lieux INVENTES (« Le 44 » a Dreux, « Palace Fictif » a Bonneval), faites par le robot des soirees.
//   node --test tests/arret-lieu-3112.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, copyFileSync, writeFileSync, readFileSync, readdirSync, rmSync } from 'node:fs';
import { execFileSync, spawnSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const RACINE = join(dirname(fileURLToPath(import.meta.url)), '..');
const ARRETS = readFileSync(join(RACINE, 'tests', 'arrets-essai.json'), 'utf8');
const VIDE = '{"surs":[],"proches":[],"autres":[]}';
const jour = (n) => new Date(Date.now() + n * 86400e3).toISOString().slice(0, 10) + 'T12:00';

/** `pc` et `ligne` : contenu de lieux-arretes.json sur le PC et en ligne (null = absent). */
function monter(t, pc, ligne = pc) {
  const d = mkdtempSync(join(tmpdir(), 'reels-arret-')); const depot = join(d, 'depot'); const origine = join(d, 'origine.git');
  t.after(() => rmSync(d, { recursive: true, force: true, maxRetries: 5 }));
  const git = (...a) => execFileSync('git', a, { cwd: depot, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] });
  mkdirSync(join(depot, 'media'), { recursive: true });
  for (const f of ['ajouter.mjs', 'depot.mjs']) copyFileSync(join(RACINE, f), join(depot, f));
  writeFileSync(join(depot, 'schedule.json'), JSON.stringify({ timezone: 'Europe/Paris', posts: [] }));
  const liste = join(depot, 'lieux-arretes.json');
  if (ligne !== null) writeFileSync(liste, ligne);
  execFileSync('git', ['init', '-q', '--bare', '-b', 'main', origine]);
  git('init', '-q', '-b', 'main'); git('config', 'user.name', 'essai'); git('config', 'user.email', 'essai@exemple.invalid');
  git('remote', 'add', 'origin', origine); git('add', '-A'); git('commit', '-q', '-m', 'depart'); git('push', '-q', 'origin', 'main');
  if (pc !== ligne) { if (pc === null) rmSync(liste); else writeFileSync(liste, pc); }
  return {
    couper: () => git('remote', 'set-url', 'origin', join(d, 'coupe.git')),
    ajouter(legende, ...options) {
      writeFileSync(join(d, 'flyer.jpg'), 'image'); writeFileSync(join(d, 'leg.txt'), legende);
      const r = spawnSync('node', ['--import', 'data:text/javascript,globalThis.fetch=async()=>({ok:true})', 'ajouter.mjs', join(d, 'flyer.jpg'), jour(4), join(d, 'leg.txt'), ...options],
        { cwd: depot, encoding: 'utf8', env: { ...process.env, DEPOT_ATTENTE_MS: '10' } });
      return { code: r.status, sortie: r.stdout + r.stderr };
    },
    posts: () => JSON.parse(readFileSync(join(depot, 'schedule.json'), 'utf8')).posts,
    medias: () => readdirSync(join(depot, 'media')),
  };
}
const refuse = (m, r, motif) => { assert.equal(r.code, 1, r.sortie); assert.match(r.sortie, motif); assert.deepEqual(m.posts(), []); assert.deepEqual(m.medias(), [], 'rien copie'); };

test('liste vide : rien ne change, --lieu pas demande', (t) => {
  const m = monter(t, VIDE); const r = m.ajouter('Soiree au 44, a Dreux', '--titre', 'Red Night');
  assert.equal(r.code, 0, r.sortie); assert.equal(m.posts().length, 1); assert.ok(!('accord_lieu' in m.posts()[0]));
});

test('liste non vide : --lieu obligatoire, lieu arrete refuse, autre lieu accepte', (t) => {
  const m = monter(t, ARRETS);
  refuse(m, m.ajouter('Une soiree', '--titre', 'Red Night'), /--lieu .* obligatoire/);
  refuse(m, m.ajouter('Une soiree', '--titre', 'Red Night', '--lieu', '?'), /--lieu .* obligatoire/);
  for (const lieu of ['Palace Fictif', 'PALACE FICTIF, Bonneval', 'Le 44', 'Le 44 Club de Dreux']) refuse(m, m.ajouter('Une soiree', '--titre', 'Red Night', '--lieu', lieu), /ne veut plus etre relaye|ressemble/);
  for (const legende of ['Story rappel Red Night au 44, Dreux, ce soir', 'Bad Girls Night au 44, à Dreux', 'Story Vendredi au Palace Fictif, Bonneval, ce soir']) refuse(m, m.ajouter(legende, '--titre', 'Rappel', '--lieu', 'Bar Imaginaire'), /ne veut plus etre relaye/);
  const r = m.ajouter('Une soiree', '--titre', 'Red Night', '--lieu', 'Le 44, Chartres', '--accord-lieu', 'oui');
  assert.equal(r.code, 0, r.sortie);
  assert.equal(m.ajouter('Abonne-toi', '--titre', 'Pub', '--lieu', 'aucun lieu').code, 0);
});

test('nom proche : refuse, puis accorde ; l accord est garde sans aucun nom en clair', (t) => {
  const m = monter(t, ARRETS); const legende = 'Vendredi, 22h · Bar Imaginaire, Chartres\nAvec le DJ du Palace Fictif';
  refuse(m, m.ajouter(legende, '--titre', 'Soul', '--lieu', 'Bar Imaginaire, Chartres'), /--accord-lieu oui/);
  const r = m.ajouter(legende, '--titre', 'Soul', '--lieu', 'Bar Imaginaire, Chartres', '--accord-lieu', 'oui');
  assert.equal(r.code, 0, r.sortie);
  const [p] = m.posts(); assert.ok(p.accord_lieu.length); assert.ok(p.accord_lieu.every((x) => /^[0-9a-f]{16}$/.test(x)));
});

test('nom range parmi les autres lieux : accepte sans accord', (t) => {
  const m = monter(t, ARRETS);
  const r = m.ajouter('Vendredi · Palace Fictif Rooftop, Chartres', '--titre', 'Toit', '--lieu', 'Palace Fictif Rooftop'); assert.equal(r.code, 0, r.sortie);
});

test('liste du PC en retard : celle en ligne s applique aussi ; injoignable = dit', (t) => {
  const m = monter(t, VIDE, ARRETS);
  refuse(m, m.ajouter('Une soiree', '--titre', 'Red', '--lieu', 'Palace Fictif'), /ne veut plus/);
  m.couper(); assert.match(m.ajouter('Une soiree', '--titre', 'Red', '--lieu', 'Bar Imaginaire').sortie, /NON verifiee en ligne/);
});

test('liste absente ou abimee : ajout refuse', (t) => {
  for (const pc of [null, '{', '{"surs":[]}', '{"surs":["Le 44"],"proches":[],"autres":[]}']) { const m = monter(t, pc, VIDE); refuse(m, m.ajouter('Une soiree', '--titre', 'Red', '--lieu', 'Bar Imaginaire'), /absent ou illisible/); }
});

test('le vrai fichier du depot est valide et ne contient que des empreintes', () => {
  const { _, ...l } = JSON.parse(readFileSync(join(RACINE, 'lieux-arretes.json'), 'utf8'));
  assert.deepEqual(Object.keys(l).sort(), ['autres', 'proches', 'surs']);
  for (const x of Object.values(l).flat()) assert.match(x, /^[0-9a-f]{16}$/);
});

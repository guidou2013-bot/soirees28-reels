// ENVOI DU PLANNING SUR GITHUB (24/12/2026). Un seul chemin pour le PC (ajouter.mjs) et pour le robot
// de GitHub (publish.yml : node depot.mjs "message"). Avant : un `pull --rebase` coupe au milieu
// bloquait toutes les commandes suivantes, un ajout non envoye le restait pour toujours, et cote robot
// `rebase -X theirs` pouvait effacer une publication ajoutee pendant qu'il publiait.
// Les deux versions de schedule.json sont reunies publication par publication, jamais ligne par ligne.
import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const pareil = (a, b) => JSON.stringify(a) === JSON.stringify(b);
// Deux changements de statut en meme temps : deja publie est un fait, puis le retrait passe avant tout.
const RANG = ['planifie', 'manque', 'partiel', 'annule', 'publie'];

/** Reunit deux objets partis de `base`, champ par champ : un champ change d'un seul cote garde ce changement. */
function champs(base = {}, distant, local) {
  const r = {};
  for (const k of new Set([...Object.keys(distant), ...Object.keys(local)])) {
    let v;
    if (pareil(local[k], base[k])) v = distant[k];
    else if (pareil(distant[k], base[k])) v = local[k];
    else if (k === 'statut') v = RANG.indexOf(distant[k]) > RANG.indexOf(local[k]) ? distant[k] : local[k];
    else v = local[k] ?? distant[k];
    if (v !== undefined) r[k] = v;
  }
  return r;
}

/** Reunit deux plannings partis de `base`. Aucune publication ne disparait. */
export function reunir(base, distant, local) {
  const { posts: pb = [], ...hb } = base; const { posts: pd = [], ...hd } = distant; const { posts: pl = [], ...hl } = local;
  const de = (l) => new Map(l.map((p) => [p.id, p])); const b = de(pb); const d = de(pd); const l = de(pl);
  return { ...champs(hb, hd, hl), posts: [...new Set([...d.keys(), ...l.keys()])].map((id) => (d.has(id) && l.has(id) ? champs(b.get(id), d.get(id), l.get(id)) : d.get(id) || l.get(id))) };
}

export function ouvrirDepot(dossier) {
  const git = (...a) => execFileSync('git', a, { cwd: dossier, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024, stdio: ['ignore', 'pipe', 'pipe'], env: { ...process.env, GIT_TERMINAL_PROMPT: '0' }, timeout: 300000 }).trim();
  const vrai = (...a) => { try { git(...a); return true; } catch { return false; } };
  const planning = (ref) => JSON.parse(git('show', `${ref}:schedule.json`));
  const fichier = join(dossier, 'schedule.json');

  /** Reprend proprement apres une commande coupee au milieu, puis enregistre ce qui a change. */
  const enregistrer = (msg) => {
    const g = git('rev-parse', '--absolute-git-dir');
    if (existsSync(join(g, 'rebase-merge')) || existsSync(join(g, 'rebase-apply'))) git('rebase', '--abort');
    if (existsSync(join(g, 'MERGE_HEAD'))) git('merge', '--abort');
    git('add', '-A', '--', 'schedule.json', ...(existsSync(join(dossier, 'media')) ? ['media'] : []));
    if (!vrai('diff', '--cached', '--quiet')) git('commit', '-q', '-m', msg);
  };
  /** Recupere la version en ligne et y joint ce qui n'est encore que d'ici. */
  const recevoir = (msg = 'reste non envoye') => {
    enregistrer(msg);
    git('fetch', '-q', 'origin', 'main');
    if (vrai('merge-base', '--is-ancestor', 'origin/main', 'HEAD')) return;
    if (vrai('merge-base', '--is-ancestor', 'HEAD', 'origin/main')) { git('merge', '-q', '--ff-only', 'origin/main'); return; }
    const uni = reunir(planning(git('merge-base', 'HEAD', 'origin/main')), planning('origin/main'), planning('HEAD'));
    vrai('merge', '-q', '--no-commit', '--no-ff', 'origin/main'); // un conflit dans schedule.json est attendu
    const autres = git('diff', '--name-only', '--diff-filter=U').split('\n').filter((f) => f && f !== 'schedule.json');
    if (autres.length) { git('merge', '--abort'); throw new Error(`fichiers modifies des deux cotes, a regler a la main : ${autres.join(', ')}`); }
    writeFileSync(fichier, JSON.stringify(uni, null, 2) + '\n');
    git('add', '--', 'schedule.json'); git('commit', '-q', '-m', 'reunion avec la version en ligne');
  };
  /** Enregistre et envoie, y compris ce qu'une tentative ratee avait laisse ici. Leve une erreur si ce n'est pas arrive. */
  const pousser = (msg) => {
    enregistrer(msg);
    for (let essai = 1; ; essai++) {
      try {
        recevoir(msg);
        if (git('rev-parse', 'HEAD') === git('rev-parse', 'origin/main')) return;
        git('push', '-q', 'origin', 'HEAD:main');
        return;
      } catch (e) {
        if (essai >= 3) throw e;
        Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, Number(process.env.DEPOT_ATTENTE_MS ?? 5000));
      }
    }
  };
  return { git, recevoir, pousser, lire: () => JSON.parse(readFileSync(fichier, 'utf8')) };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  ouvrirDepot(dirname(fileURLToPath(import.meta.url))).pousser(process.argv[2] || 'etat');
  console.log('Planning envoye.');
}

// Ajoute une publication au planning du robot Reels Soirees Chartres 28, depuis le PC (session du pont Telegram).
// Usage :
//   node ajouter.mjs <fichier media> <AAAA-MM-JJTHH:MM> <legende-instagram.txt> [--fb legende-facebook.txt] [--type story] [--titre "..."]
//                    --lieu "Le Smile, Chartres" [--accord-lieu oui]
//     --lieu : obligatoire des que lieux-arretes.json n'est pas vide (« aucun lieu » pour une pub de la page). Lieu qui ne veut
//     plus etre relaye = refuse. --accord-lieu oui : le nom ressemble seulement, et c'est bien un autre lieu.
//   node ajouter.mjs liste            -> publications a venir
//   node ajouter.mjs retirer <id>     -> annule une publication ET supprime son fichier de media/ (en ligne aussi)
//   node ajouter.mjs envoyer          -> envoie ce qui est reste sur le PC (reseau coupe pendant un ajout ou un retrait)
//   node ajouter.mjs purge            -> LISTE les fichiers a effacer (publies, annules ou manques depuis plus de 7 jours)
//   node ajouter.mjs purge --effacer  -> les efface et pousse. Seulement a la main : l'ajout n'efface rien (24/12).
// ATTENTION : un fichier efface disparait du site, mais reste dans l'HISTORIQUE git public tant que
// le depot n'est pas recree sans historique.
// Le media est copie dans media/, converti si besoin (JPEG pour les images, H.264/AAC pour les videos),
// pousse sur GitHub, puis on attend que GitHub Pages le serve (Meta va le chercher par URL).
import { readFileSync, writeFileSync, copyFileSync, existsSync, rmSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { extname, basename, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { ouvrirDepot } from './depot.mjs';

const ICI = dirname(fileURLToPath(import.meta.url));
const PAGES = 'https://guidou2013-bot.github.io/soirees28-reels/media/';
const SCHED = join(ICI, 'schedule.json');
const { git, recevoir, pousser: envoyer } = ouvrirDepot(ICI);
const lire = () => JSON.parse(readFileSync(SCHED, 'utf8'));
const ecrire = (s) => writeFileSync(SCHED, JSON.stringify(s, null, 2) + '\n');
/** Pas arrive en ligne = dit, avec la commande qui finit le travail. Jamais un « OK » de facade. */
const pousser = (msg) => {
  try { envoyer(msg); } catch (e) {
    console.error(`Garde sur le PC, PAS envoye en ligne (${msg}). Des que le reseau revient : node ajouter.mjs envoyer`);
    const lignes = String(e.stderr || e.message).trim().split('\n');
    console.error(`Error: ${(lignes.find((l) => /fatal|rejected|error/i.test(l)) || lignes.at(-1)).replace(/(https?:\/\/)[^@\s/]*@/g, '$1').slice(0, 300)}`);
    process.exit(1);
  }
};

// ---------- MEDIAS (audit du 23/12/2026, H2)
const JOURS_GARDE = 7;
const VIVANTS = ['planifie', 'partiel'];
/** Fichiers de media/ d'une publication. Le nom vient du planning : jamais hors de media/. */
const mediasDe = (p) => [p.image, p.video, ...(p.images || [])]
  .filter((u) => typeof u === 'string' && u.startsWith(PAGES)).map((u) => basename(decodeURIComponent(u.slice(PAGES.length))));
/** Fichiers de `posts` encore presents et dont aucune publication a venir n'a besoin. */
const effacables = (s, posts) => {
  const utiles = new Set(s.posts.filter((p) => VIVANTS.includes(p.statut)).flatMap(mediasDe));
  return [...new Set(posts.flatMap(mediasDe))].filter((n) => !utiles.has(n) && existsSync(join(ICI, 'media', n)));
};
const aPurger = (s, maintenant = Date.now()) => effacables(s, s.posts.filter((p) =>
  !VIVANTS.includes(p.statut) && maintenant - Date.parse(p.quand + ':00+01:00') > JOURS_GARDE * 86400e3));
const effacer = (noms) => { for (const n of noms) rmSync(join(ICI, 'media', n)); };

// ---------- LIEUX A NE PLUS RELAYER (31/12/2026)
// Depot PUBLIC : lieux-arretes.json ne contient que des empreintes, ecrites par la releve du robot des soirees
// (lib/lieuArrete.js, empreintesPubliques). `surs` : refuse. `proches` : refuse sans accord. `autres` : noms d'autres lieux, retires
// du texte avant de chercher. publish.py relit chaque publication avec les MEMES regles : changer les deux ensemble.
const NOM_LISTE = 'lieux-arretes.json';
const MOTS_MAX = 14;
const lireListe = (texte) => {
  const l = JSON.parse(texte.replace(/^\uFEFF/, ''));
  for (const k of ['surs', 'proches', 'autres']) if (!Array.isArray(l?.[k]) || !l[k].every((x) => /^[0-9a-f]{16}$/.test(x))) throw new Error(`liste « ${k} » absente ou abimee`);
  return l;
};
const mots = (s) => String(s || '').normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().replace(/œ/g, 'oe')
  .replace(/([a-z]{2,})['’‘`´]([a-z])/g, '$1$2').split(/[^a-z0-9]+/).filter(Boolean);
const empreinte = (f) => createHash('sha256').update(`soirees28|${f}`).digest('hex').slice(0, 16);
/** Mots d'un texte, coupes en morceaux la ou le nom d'un AUTRE lieu a ete retire. */
const sansAutres = (l, autres) => {
  for (let n = Math.min(MOTS_MAX, l.length); autres.size && n; n--) for (let i = 0; i + n <= l.length; i++) {
    if (autres.has(empreinte(l.slice(i, i + n).join(' ')))) return [...sansAutres(l.slice(0, i), autres), ...sansAutres(l.slice(i + n), autres)];
  }
  return l.length ? [l] : [];
};
/** Lieu ecrit sur la premiere ligne de la legende : « Jeudi, 22h · Le Smile, Chartres », « Story Titre, Le Smile, jeudi ». */
const lieuEcrit = (caption, story) => {
  const l = caption.split('\n')[0];
  return `nom:${mots(story ? l.split(', ').slice(1, -1).join(', ') : l.split(' · ').slice(1).join(' · ')).join(' ')}`;
};
/** Empreintes de tout ce qu'un texte contient : suites de mots, morceaux entiers de ligne (« =x »), comptes cites (« @x »). */
const empreintesDe = (texte, autres) => {
  const r = new Set([...String(texte).toLowerCase().matchAll(/@([a-z0-9_]+(?:\.[a-z0-9_]+)*)/g)].map((m) => `@${m[1]}`));
  for (const l of sansAutres(mots(texte), autres)) for (let i = 0; i < l.length; i++) for (let n = 1; n <= MOTS_MAX && i + n <= l.length; n++) r.add(l.slice(i, i + n).join(' '));
  for (const x of String(texte).split(/[\n·,|]/)) { const l = mots(x); if (sansAutres(l, autres)[0]?.length === l.length) r.add(`=${l.join(' ')}`); }
  return new Set([...r].map(empreinte));
};
/** Refuse l'ajout, ou rend les empreintes proches que l'accord couvre (gardees dans le planning : publish.py ne s'arrete pas dessus). */
function verifierLieu(lieu, texte, ecrit, accord) {
  let l;
  try { l = lireListe(readFileSync(join(ICI, NOM_LISTE), 'utf8')); } catch (e) { console.error(`Ajout refuse : ${NOM_LISTE} absent ou illisible (${e.message.slice(0, 120)}).`); process.exit(1); }
  try {
    git('fetch', '-q', 'origin', 'main');
    const loin = lireListe(git('show', `origin/main:${NOM_LISTE}`));
    for (const k of ['surs', 'proches']) l[k] = [...new Set([...l[k], ...loin[k]])];
  } catch { console.error('Liste des lieux a ne plus relayer NON verifiee en ligne : seule la copie de ce PC est appliquee.'); }
  if (!l.surs.length && !l.proches.length) return [];
  if (!mots(lieu).some((m) => m.length > 1)) { console.error('Ajout refuse : --lieu "<nom, commune>" obligatoire (des lieux ne veulent plus etre relayes). Pub de la page sans lieu : --lieu "aucun lieu".'); process.exit(1); }
  const vues = empreintesDe(`${lieu}\n${texte}`, new Set(l.autres)).add(empreinte(`lieu:${mots(lieu).join(' ')}`)).add(empreinte(ecrit));
  if (l.surs.some((x) => vues.has(x))) { console.error('Ajout refuse : ce lieu ne veut plus etre relaye.'); process.exit(1); }
  const proches = l.proches.filter((x) => vues.has(x));
  if (proches.length && accord !== 'oui') { console.error('Ajout refuse : le lieu ou la legende ressemble a un lieu qui ne veut plus etre relaye. Si c\'est bien un autre lieu : --accord-lieu oui.'); process.exit(1); }
  return proches;
}

const [cmd, ...reste] = process.argv.slice(2);

if (cmd === 'envoyer') {
  pousser('envoi differe');
  console.log('Tout est en ligne.');
  process.exit(0);
}

if (cmd === 'purge') {
  recevoir();
  const noms = aPurger(lire());
  for (const n of noms) console.log(`${reste.includes('--effacer') ? 'efface' : 'a effacer'} : media/${n}`);
  if (!reste.includes('--effacer')) console.log(noms.length ? `${noms.length} fichier(s). Rien n'est efface : ajouter --effacer.` : 'Rien a effacer.');
  else {
    effacer(noms);
    pousser(`purge de ${noms.length} media(s) de plus de ${JOURS_GARDE} jours`); console.log(`${noms.length} fichier(s) efface(s).`);
  }
  process.exit(0);
}

if (cmd === 'liste') {
  recevoir();
  const s = lire();
  const avenir = s.posts.filter((p) => ['planifie', 'partiel'].includes(p.statut));
  if (!avenir.length) console.log('Aucune publication a venir.');
  for (const p of avenir.sort((a, b) => a.quand.localeCompare(b.quand)))
    console.log(`${p.quand}  ${p.type.padEnd(6)} ${p.id}  ${p.titre}  [FB ${p.fb_done ? 'ok' : '-'} / IG ${p.ig_done ? 'ok' : '-'}]`);
  const erreurs = s.posts.filter((p) => p.fb_error || p.ig_error || p.statut === 'manque');
  for (const p of erreurs) console.log(`!! ${p.id} ${p.statut} ${p.fb_error || ''} ${p.ig_error || ''}`);
  process.exit(0);
}

if (cmd === 'retirer') {
  recevoir();
  const s = lire();
  const p = s.posts.find((x) => x.id === reste[0]);
  if (!p) { console.error('Id introuvable.'); process.exit(1); }
  // Deja en ligne : le statut reste, mais le fichier heberge part quand meme (demande de retrait).
  if (p.statut !== 'publie') p.statut = 'annule';
  const noms = effacables(s, [p]);
  effacer(noms);
  ecrire(s);
  pousser(`retirer ${p.id}`); // meme sans changement : un retrait precedent a pu rester sur le PC
  console.log(noms.length ? `Fichier efface : ${noms.map((n) => 'media/' + n).join(', ')}. Hors ligne dans quelques minutes : verifier que ${PAGES}${noms[0]} repond 404.` : 'Aucun fichier a effacer (deja absent, ou utilise par une autre publication a venir).');
  if (p.ig_done) console.log('ATTENTION : deja publie sur Instagram, a supprimer a la main dans l\'appli.');
  console.log(`${p.statut === 'publie' ? 'Deja publie' : 'Annule'} : ${p.id}.` + (p.fb_done ? ` ATTENTION : deja programme ou publie sur Facebook (id ${p.fb_post_id}), le supprimer dans Business Suite > Programme.` : ''));
  process.exit(0);
}

// --- ajout
const opts = {};
const pos = [];
for (let i = 0; i < process.argv.slice(2).length; i++) {
  const a = process.argv.slice(2)[i];
  if (a.startsWith('--')) opts[a.slice(2)] = process.argv.slice(2)[++i];
  else pos.push(a);
}
const [fichier, quand, legendeFichier] = pos;
if (!fichier || !quand || !legendeFichier || !existsSync(fichier) || !existsSync(legendeFichier)) {
  console.error('Usage : node ajouter.mjs <fichier media> <AAAA-MM-JJTHH:MM> <legende-instagram.txt> [--fb legende-facebook.txt] [--type story] [--titre "..."]');
  process.exit(1);
}
if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(quand)) { console.error('Date attendue : AAAA-MM-JJTHH:MM (heure de Paris).'); process.exit(1); }
if (new Date(quand + ':00+01:00') < new Date(Date.now() + 20 * 60000)) { console.error('Date trop proche ou passee (20 min minimum).'); process.exit(1); }

const ext = extname(fichier).toLowerCase();
const video = ['.mp4', '.mov', '.m4v', '.webm'].includes(ext);
const image = ['.jpg', '.jpeg', '.png', '.webp'].includes(ext);
if (!video && !image) { console.error('Format non gere : ' + ext); process.exit(1); }

const slug = (opts.titre || basename(fichier, ext)).normalize('NFD').replace(/[̀-ͯ]/g, '')
  .toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40);
const id = `${quand.slice(0, 10)}-${slug}`;
const s0 = lire();
// Annulee avant d'etre partie nulle part : on peut la remettre (24/12).
const remplacable = (p) => p.id === id && p.statut === 'annule' && !p.fb_done && !p.ig_done;
if (s0.posts.some((p) => p.id === id && !remplacable(p))) { console.error('Id deja present : ' + id); process.exit(1); }
const titre = opts.titre || basename(fichier, ext);
const caption = readFileSync(legendeFichier, 'utf8').trim();
const captionFb = opts.fb ? readFileSync(opts.fb, 'utf8').trim() : null;
const accordLieu = verifierLieu(opts.lieu, [titre, id, caption, captionFb].filter(Boolean).join('\n'), lieuEcrit(caption, opts.type === 'story'), opts['accord-lieu']); // avant toute copie
const nomMedia = id + (video ? '.mp4' : '.jpg');
const cible = join(ICI, 'media', nomMedia);

if (video) {
  // Instagram exige H.264 + AAC ; on reencode seulement si besoin
  const codecs = execFileSync('ffprobe', ['-v', 'error', '-show_entries', 'stream=codec_name', '-of', 'csv=p=0', fichier], { encoding: 'utf8' });
  if (ext === '.mp4' && /h264/.test(codecs) && /aac/.test(codecs)) copyFileSync(fichier, cible);
  else execFileSync('ffmpeg', ['-v', 'error', '-y', '-i', fichier, '-c:v', 'libx264', '-crf', '18', '-pix_fmt', 'yuv420p',
    '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', cible]);
} else if (ext === '.jpg' || ext === '.jpeg') copyFileSync(fichier, cible);
else execFileSync('ffmpeg', ['-v', 'error', '-y', '-i', fichier, '-q:v', '2', cible]);

const post = {
  id,
  titre,
  type: opts.type === 'story' ? 'story' : video ? 'reel' : 'photo',
  [video ? 'video' : 'image']: PAGES + nomMedia,
  caption,
  quand,
  statut: 'planifie',
};
if (captionFb !== null) post.caption_fb = captionFb;
if (accordLieu.length) post.accord_lieu = accordLieu;
const s = lire();
s.posts = s.posts.filter((p) => !remplacable(p));
s.posts.push(post);
ecrire(s);
// Aucun media efface ici (24/12/2026, C14) : seules `retirer` et `purge --effacer`, demandees a la main, effacent.
pousser(`ajout ${id}`);

// Attendre que GitHub Pages serve le fichier (sinon Meta ne le trouvera pas)
const url = PAGES + nomMedia;
for (let i = 0; i < 40; i++) {
  try {
    const r = await fetch(url, { method: 'HEAD' });
    if (r.ok) { console.log(`OK : ${id} planifie le ${quand} (${post.type}). Media en ligne : ${url}`); process.exit(0); }
  } catch { /* on reessaie */ }
  await new Promise((r) => setTimeout(r, 10000));
}
console.log(`Planifie (${id}), mais le media n'est pas encore servi par GitHub Pages apres 6 min : verifier ${url}`);

// Contact-sheet marks on Generations: frame numbers, NEW until seen, and the like that was just made.
import { store } from './store.js';
import { isMedia } from './jobs.js';

let frameIndex = {};
export function indexFrames() { frameIndex = {}; store.jobs.filter(isMedia).sort((a, b) => a.created - b.created).forEach((j, i) => { frameIndex[j.id] = i + 1; }); }
export const frameNo = j => String(frameIndex[j.id] || '').padStart(2, '0');

const justPicked = new Set();
export function flashPick(id) { justPicked.add(id); setTimeout(() => justPicked.delete(id), 1200); }
export const isJustPicked = id => justPicked.has(id);

const SEEN_KEY = 'backlot.seen';
const seen = new Set(JSON.parse(localStorage.getItem(SEEN_KEY) || 'null') || []);
let seenReady = localStorage.getItem(SEEN_KEY) !== null;
const saveSeen = () => localStorage.setItem(SEEN_KEY, JSON.stringify([...seen]));
export const isSeen = id => seen.has(id);
export function markSeen(id) { if (seen.has(id)) return; seen.add(id); saveSeen(); }
// On the very first visit everything already made counts as seen.
export function seedSeen() { if (seenReady) return; store.jobs.filter(isMedia).forEach(j => seen.add(j.id)); saveSeen(); seenReady = true; }

// The studio's vocabulary: plain names and one-line descriptions for every preset the Creator can pick.

export const cap = s => s ? s.charAt(0).toUpperCase() + s.slice(1) : s;

// sizes saved before aspect ratios existed
const LEGACY = { landscape: '16:9', portrait: '9:16', square: '1:1', photo: '4:3', 'photo-portrait': '3:4' };
export const aspectName = size => LEGACY[size] || size;

const LABEL = {
  style: { 'photo': 'Photo', 'cinematic': 'Cinematic photo', 'modern-anime': 'Modern TV anime', 'retro-cel': '1990s retro cel', 'shoujo': 'Shoujo', 'shounen': 'Shounen action',
           'dark-sakuga': 'Dark sakuga', 'dark-fantasy': 'Dark fantasy', '3d-animation': '3D animation', 'watercolor': 'Watercolor', 'oil-painting': 'Oil painting',
           'comic': 'Comic book', 'pixel-art': 'Pixel art' },
  tempo: { slow: 'Slow and calm', moderate: 'Moderate', fast: 'Fast-paced', slowmo: 'Slow motion', 'speed-ramp': 'Speed ramp', timelapse: 'Timelapse' },
};
export const STYLE_DESC = { 'photo': 'a real photograph, as the eye sees it', 'cinematic': 'film still, moody light', 'modern-anime': 'clean lines, bright TV anime', 'retro-cel': '90s anime, painted backdrops',
  'shoujo': 'soft sparkle, delicate faces', 'shounen': 'bold action, speed lines', 'dark-sakuga': 'high contrast, intense', 'dark-fantasy': 'gothic and moody',
  '3d-animation': 'feature film 3D', 'watercolor': 'soft washes on paper', 'oil-painting': 'thick brushstrokes', 'comic': 'ink outlines, halftone', 'pixel-art': 'retro game pixels' };
const GENRE_DESC = { action: 'big movement, high stakes', romance: 'tender, close and warm', family: 'gentle and heartfelt', thriller: 'tense, something is wrong',
  horror: 'dread in the shadows', fantasy: 'magic and wonder', 'sci-fi': 'future tech, vast scale', comedy: 'light and playful', sports: 'speed and effort',
  supernatural: 'eerie, otherworldly', drama: 'emotional, quiet weight' };
export const TEMPO_DESC = { slow: 'calm, steady moves', moderate: 'natural pace', fast: 'energetic, quick cuts of motion', slowmo: 'everything stretched out',
  'speed-ramp': 'real time, then slows at the key moment', timelapse: 'time races by' };
export const DESC = { style: STYLE_DESC, genre: GENRE_DESC };
export const COLOR_SW = { vibrant: 'linear-gradient(135deg,#ff3d6e,#ffc400,#00c2ff)', pastel: 'linear-gradient(135deg,#f9c6d3,#c9e4f6,#d8f2c9)', muted: 'linear-gradient(135deg,#8d8a7f,#6f7a76)',
  monochrome: 'linear-gradient(135deg,#eee,#222)', duotone: 'linear-gradient(135deg,#2b2d84 50%,#ff7a59 50%)', warm: 'linear-gradient(135deg,#f6b04b,#c8502b)',
  cool: 'linear-gradient(135deg,#2bb3c0,#1d3f8f)', neon: 'linear-gradient(135deg,#0b0b1a 30%,#ff2bd6,#29f3ff)' };

// camera moves: Higgsfield-style presets, drawn as small animated diagrams
export const CAMS = [
  ['auto', 'Auto', ''], ['static', 'Static', ''], ['push-in', 'Push in', 'c-push'], ['pull-out', 'Pull out', 'c-pull'],
  ['pan-left', 'Pan left', 'c-panl'], ['pan-right', 'Pan right', 'c-panr'], ['tilt-up', 'Tilt up', 'c-tilt'], ['crane-up', 'Crane up', 'c-crane'],
  ['orbit', 'Orbit', 'c-orbit'], ['tracking', 'Tracking', 'c-track'], ['handheld', 'Handheld', 'c-hand'], ['crash-zoom', 'Crash zoom', 'c-crash'],
  ['dolly-zoom', 'Dolly zoom', 'c-vert'], ['fpv', 'FPV drone', 'c-fpv'], ['bullet-time', 'Bullet time', 'c-bullet'],
];
export const camLabel = k => (CAMS.find(c => c[0] === k) || [k, cap(k)])[1];
export const lab = (k, v) => v === 'auto' ? 'Auto' : k === 'camera' ? camLabel(v) : (LABEL[k] && LABEL[k][v]) || cap(String(v).replace(/-/g, ' '));

const SHAPES = { '16:9': 'Wide', '9:16': 'Tall', '1:1': 'Square', '4:3': 'Classic', '3:4': 'Portrait', '21:9': 'Cinema', ref: 'Same as photo' };
export const shapeName = a => SHAPES[a] || a;
export const SIZE_NAME = { '320p': 'Draft', '480p': 'Small', '720p': 'Medium', '1080p': 'Large' };
export const PRESET_KEYS = ['style', 'genre', 'color', 'tempo', 'language', 'camera'];

// whole ideas for Surprise me, and the first-run suggestions
export const SURPRISE = {
  image: ['A red fox asleep on a stack of old books in a lamplit library', 'A tiny greenhouse on a windowsill at sunrise, dew on the glass',
          'A lighthouse keeper feeding cats during a storm', 'A paper boat sailing down a flooded city street at night, neon reflections',
          'An astronaut picnicking on the moon with a checkered blanket', 'A bakery run by owls, warm bread on wooden shelves',
          'A whale drifting through clouds above a quiet village', 'A girl reading under a giant mushroom in a glowing forest',
          'A vintage train crossing a bridge of autumn trees', 'A robot gardener watering sunflowers on a rooftop'],
  video: ['A paper lantern drifts up into a starry sky as music swells', 'Waves roll onto black sand at dusk, seabirds cry overhead',
          'A cat leaps from a bookshelf and lands softly on a sunlit rug', 'Steam rises from a ramen bowl as chopsticks lift the noodles',
          'Cherry blossom petals swirl around a girl on a quiet bridge', 'Rain streaks down a cafe window while a candle flickers inside'],
  director: [['@Foxy, a small orange fox in a red scarf', 'a snowy pine forest at dusk hung with unlit paper lanterns', 'Foxy blows on one lantern and every lantern lights up gold'],
             ['a young courier with a red scarf', 'a rain-soaked rooftop in neon Tokyo at night', 'she leaps the gap to the next roof as a train roars below'],
             ['an old fisherman and his dog', 'a tiny wooden boat on a misty lake at dawn', 'a huge glowing fish rises beside the boat and the dog barks'],
             ['two kids in yellow raincoats', 'a flooded street lined with lantern-lit shops', 'they launch a paper boat and it sails off into the night']],
};

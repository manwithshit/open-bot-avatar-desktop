import { examples } from '../../upstream/packages/core/src/examples.ts';
import { renderAvatarSvg } from '../../upstream/packages/core/src/render.ts';
import { stateDefinition } from '../../upstream/packages/core/src/motion.ts';
import { mountAvatar } from '../../upstream/packages/core/src/dom/index.ts';
import { setPointer } from '../../upstream/packages/core/src/dom/clock.ts';
import { fluffy } from '../../upstream/packages/core/src/dom/materials/fluffy.ts';
import { glass } from '../../upstream/packages/core/src/dom/materials/glass.ts';

import book from '../../upstream/gallery/book.json';
import brain from '../../upstream/gallery/brain.json';
import bull from '../../upstream/gallery/bull.json';
import bunny from '../../upstream/gallery/bunny.json';
import camera from '../../upstream/gallery/camera.json';
import cat from '../../upstream/gallery/cat.json';
import cloud from '../../upstream/gallery/cloud.json';
import egg from '../../upstream/gallery/egg.json';
import ghost from '../../upstream/gallery/ghost.json';
import magnifier from '../../upstream/gallery/magnifier.json';
import paintBrush from '../../upstream/gallery/paint-brush.json';
import palette from '../../upstream/gallery/palette.json';
import shield from '../../upstream/gallery/shield.json';
import star from '../../upstream/gallery/star.json';
import witchHat from '../../upstream/gallery/witch-hat.json';

const dog = {
  version: 1,
  id: 'dog',
  name: 'Dog',
  body: {
    path: 'M26 29C31 17 40 15 50 15C60 15 70 18 75 29C81 27 88 33 90 47C93 62 87 67 82 63L74 52C74 64 68 68 63 69C69 76 70 86 62 88H38C29 88 30 76 37 68C30 65 26 60 26 52L18 63C11 68 7 60 10 46C13 32 18 25 26 29Z',
  },
  eyes: { x: 50, y: 40, spacing: 17, scale: 1.1 },
};

const bear = {
  version: 1,
  id: 'bear',
  name: 'Bear',
  body: {
    path: 'M50 23C56 23 61 24 65 26C69 16 79 14 84 21C88 27 85 35 79 38C83 44 84 52 80 59C78 63 75 65 72 67C77 73 77 86 65 86H35C23 86 23 73 28 67C25 65 22 63 20 59C16 52 17 44 21 38C15 35 12 27 16 21C21 14 31 16 35 26C39 24 44 23 50 23Z',
  },
  eyes: { x: 50, y: 47, spacing: 17, scale: 1.1 },
};

const AVATAR_LABELS = {
  cat: '猫咪',
  dog: '小狗',
  ghost: '幽灵',
  star: '星星',
  bear: '小熊',
  bunny: '兔子',
  bull: '小牛',
  brain: '大脑',
  cloud: '云朵',
  egg: '鸡蛋',
  shield: '盾牌',
  'witch-hat': '女巫帽',
  controller: '手柄',
  barbell: '哑铃',
  mug: '马克杯',
  lightbulb: '灯泡',
  chat: '气泡',
  sprout: '嫩芽',
  'watering-can': '水壶',
  book: '书本',
  camera: '相机',
  magnifier: '放大镜',
  'paint-brush': '画笔',
  palette: '调色盘',
};

const GALLERY_DEFS = [
  cat, dog, ghost, star, bear, bunny, bull, brain,
  cloud, egg, shield, witchHat, book, camera, magnifier, paintBrush,
  palette, ...examples,
];

const DEFS = Object.fromEntries(GALLERY_DEFS.map((d) => [d.id, d]));
const AVATAR_COLORS = {
  cat: '#08c898',
  dog: '#9872ff',
  ghost: '#ff7a2f',
  star: '#3298ff',
  bear: '#a8693f',
  bunny: '#ec4899',
  bull: '#f2384b',
  brain: '#ec4899',
  cloud: '#14b3a5',
  egg: '#f4f4f4',
  shield: '#3298ff',
  'witch-hat': '#9872ff',
  controller: '#ff7a2f',
  barbell: '#f2384b',
  mug: '#f4f4f4',
  lightbulb: '#f8a01c',
  chat: '#9872ff',
  sprout: '#08c898',
  'watering-can': '#14b3a5',
  book: '#a8693f',
  camera: '#7a7a7a',
  magnifier: '#3298ff',
  'paint-brush': '#08c898',
  palette: '#a8693f',
};
const MATERIALS = { fluffy, glass, flat: 'flat' };
const PALETTE = [
  '#f4f4f4', '#a8693f', '#f2384b', '#ff7a2f', '#f8a01c',
  '#08c898', '#14b3a5', '#3298ff', '#9872ff', '#ec4899', '#7a7a7a',
];

const STATE_META = {
  idle: ['待机中', '#d2cddb'],
  thinking: ['思考中', '#dfbfff'],
  working: ['工作中', '#9fd9ff'],
  waiting: ['等你确认', '#ffdc92'],
  blocked: ['遇到问题', '#ff9d90'],
  done: ['本轮结束', '#a3e5c2'],
};

const TOOL_TEXT = {
  Read: '读文件 · Read',
  Bash: '跑命令 · Bash',
  Edit: '改代码 · Edit',
  Write: '写文件 · Write',
  Grep: '搜代码 · Grep',
  Glob: '找文件 · Glob',
  WebSearch: '搜网页 · Search',
  WebFetch: '抓网页 · Fetch',
  Agent: '派子任务 · Agent',
  Ask: '等你回答 · Ask',
  Browser: '操作浏览器',
};

const FORMATIONS = {
  huddle: {
    workbuddy: { x: 96, y: 110 },
    claude: { x: 242, y: 90 },
    codex: { x: 392, y: 94 },
    antigravity: { x: 536, y: 108 },
  },
  cluster: {
    workbuddy: { x: 158, y: 112 },
    claude: { x: 256, y: 86 },
    codex: { x: 356, y: 88 },
    antigravity: { x: 454, y: 112 },
  },
};

const DEFAULT_ROSTER = [
  { key: 'workbuddy', label: 'WorkBuddy', defId: 'cat', mat: 'fluffy', color: '#08c898' },
  { key: 'claude', label: 'Claude Code', defId: 'ghost', mat: 'fluffy', color: '#ff7a2f' },
  { key: 'codex', label: 'Codex', defId: 'dog', mat: 'fluffy', color: '#9872ff' },
  { key: 'antigravity', label: 'Antigravity', defId: 'star', mat: 'fluffy', color: '#3298ff' },
];

const DOCK_POSES = Object.fromEntries(
  ['thinking', 'blocked'].map((state) => [
    state,
    {
      id: 'colony-' + state,
      pose(ctx) {
        const p = stateDefinition(state).pose(ctx);
        return { ...p, marks: [], ...(state === 'blocked' ? { roll: -8, gazeY: -0.35 } : {}) };
      },
    },
  ]),
);

const CHATTER_ICONS = ['···', '✨', '👀', '☕️'];

const el = (id) => document.getElementById(id);
const colonyEl = el('colony');
const drawerEl = el('drawer');
const connEl = el('conn-panel');
const hudEl = el('hud');
const linkEl = el('link');
const resizeHandleEl = el('resize-handle');
const scaleSliderEl = el('scale-slider');
const scaleValEl = el('scale-val');

const DEFAULT_SCALE = 0.72;
const MIN_SCALE = 0.45;
const MAX_SCALE = 1.25;
const BASE_W = 760;
const BASE_H = 320;
const BASE_SPRITE_W = 148;
const MIN_X = 6;
const MAX_X = BASE_W - BASE_SPRITE_W - 6;
const MIN_Y = 50;
const MAX_Y = 128;

function clampScale(value) {
  return Math.round(Math.max(MIN_SCALE, Math.min(MAX_SCALE, Number.isFinite(value) ? value : DEFAULT_SCALE)) * 100) / 100;
}

function stageDims(scale) {
  const s = clampScale(scale);
  return {
    s,
    w: Math.round(Math.max(500, BASE_W * s)),
    h: Math.round(Math.max(224, BASE_H * s)),
  };
}

function clampLogicalPos(x, y) {
  return {
    x: Math.round(Math.max(MIN_X, Math.min(MAX_X, Number.isFinite(x) ? x : 100))),
    y: Math.round(Math.max(MIN_Y, Math.min(MAX_Y, Number.isFinite(y) ? y : 106))),
  };
}

function logicalToScreen(x, y, scale) {
  const dims = stageDims(scale);
  const s = dims.s;
  // Always read the actual rendered #colony box so pets stay anchored whether the stage fills the live viewport or sits centered under an open drawer.
  const stageW = colonyEl?.clientWidth || dims.w;
  const stageH = colonyEl?.clientHeight || dims.h;
  const spriteW = BASE_SPRITE_W * s;
  const spriteH = 136 * s + 24;
  const offsetX = (stageW - BASE_W * s) / 2;
  const offsetY = Math.max(0, stageH - spriteH - 36 - MAX_Y * s);
  return {
    x: Math.round(Math.max(4, Math.min(stageW - spriteW - 4, offsetX + x * s))),
    y: Math.round(Math.max(34, Math.min(stageH - spriteH - 36, y * s + offsetY))),
  };
}

function loadInitialPrefs() {
  let raw = window.__SAVED_PREFS__;
  if (!raw) {
    try {
      raw = JSON.parse(localStorage.getItem('open_bot_avatar_colony_prefs_v1') || 'null');
    } catch {
      raw = null;
    }
  }
  const prefs = { formation: 'huddle', scale: DEFAULT_SCALE, showNames: true, agents: {} };
  if (raw && typeof raw === 'object') {
    if (raw.formation === 'cluster' || raw.formation === 'huddle') {
      prefs.formation = raw.formation;
    }
    if (typeof raw.scale === 'number') {
      prefs.scale = clampScale(raw.scale);
    }
    if (typeof raw.showNames === 'boolean') {
      prefs.showNames = raw.showNames;
    }
    for (const item of DEFAULT_ROSTER) {
      const saved = raw.agents?.[item.key];
      const basePos = FORMATIONS[prefs.formation][item.key];
      const defId = typeof saved?.defId === 'string' && Object.hasOwn(DEFS, saved.defId) ? saved.defId : item.defId;
      const mat = typeof saved?.mat === 'string' && Object.hasOwn(MATERIALS, saved.mat) ? saved.mat : item.mat;
      const color = typeof saved?.color === 'string' && /^#[0-9a-f]{6}$/i.test(saved.color) ? saved.color.toLowerCase() : item.color;
      const pos = clampLogicalPos(
        Number.isFinite(saved?.x) ? saved.x : basePos.x,
        Number.isFinite(saved?.y) ? saved.y : basePos.y,
      );
      prefs.agents[item.key] = { defId, mat, color, x: pos.x, y: pos.y };
    }
  } else {
    for (const item of DEFAULT_ROSTER) {
      const basePos = FORMATIONS[prefs.formation][item.key];
      prefs.agents[item.key] = { defId: item.defId, mat: item.mat, color: item.color, x: basePos.x, y: basePos.y };
    }
  }
  return prefs;
}

let prefs = loadInitialPrefs();
let saveTimer = 0;
function commitSerializedPrefs(serialized) {
  try {
    localStorage.setItem('open_bot_avatar_colony_prefs_v1', serialized);
  } catch {
    // Ignore storage failures in ephemeral webviews.
  }
  window.webkit?.messageHandlers?.windowAction?.postMessage({ type: 'savePrefs', prefs: serialized });
}
function cancelPendingSavePrefs() {
  if (saveTimer) {
    clearTimeout(saveTimer);
    saveTimer = 0;
  }
}
function scheduleSavePrefs({ immediate = false } = {}) {
  const serialized = JSON.stringify(prefs);
  cancelPendingSavePrefs();
  if (immediate) {
    commitSerializedPrefs(serialized);
    return;
  }
  saveTimer = setTimeout(() => {
    saveTimer = 0;
    commitSerializedPrefs(serialized);
  }, 150);
}

const pets = new Map();
const petNotices = new Map();
let activeAgentKey = 'workbuddy';
let drawerOpen = false;
let connOpen = false;
let hudVisible = false;
let hudHideTimer = 0;
let activeDragging = false;
let lastDragEndAt = 0;
let lastHitPayload = '';

function collectHitRects(force = false) {
  const rects = [];
  const pushRect = (node) => {
    if (!node) return;
    const r = node.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) {
      rects.push([Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]);
    }
  };
  let minL = Infinity, minT = Infinity, maxR = -Infinity, maxB = -Infinity;
  for (const pet of pets.values()) {
    const targetNode = (prefs.showNames || drawerOpen) ? pet.card : pet.figure;
    pushRect(targetNode);
    const pr = targetNode.getBoundingClientRect();
    if (pr.width > 0 && pr.height > 0) {
      if (pr.left < minL) minL = pr.left;
      if (pr.top < minT) minT = pr.top;
      if (pr.right > maxR) maxR = pr.right;
      if (pr.bottom > maxB) maxB = pr.bottom;
    }
    if (pet.bubble.dataset.show === 'true') pushRect(pet.bubble);
  }
  if (hudVisible || drawerOpen || connOpen) {
    pushRect(hudEl);
    pushRect(resizeHandleEl);
  }
  if (drawerOpen) pushRect(drawerEl);
  if (connOpen) pushRect(connEl);

  const contentBounds = Number.isFinite(minL)
    ? [Math.round(minL), Math.round(minT), Math.round(maxR - minL), Math.round(maxB - minT)]
    : null;
  const key = JSON.stringify({ rects, dragging: activeDragging, contentBounds });
  if (!force && key === lastHitPayload) return;
  lastHitPayload = key;
  window.webkit?.messageHandlers?.hitRects?.postMessage({ rects, dragging: activeDragging, contentBounds });
}

let screenOverhang = { left: 0, right: 0, bottom: 0 };

function applyHudOverhang() {
  if (drawerOpen || connOpen) {
    document.body.classList.remove('near-bottom');
    hudEl.style.setProperty('--hud-dx', '0px');
    hudEl.style.setProperty('--hud-dy', '0px');
    resizeHandleEl.style.setProperty('--handle-rx', '0px');
    resizeHandleEl.style.setProperty('--handle-by', '0px');
    return;
  }
  document.body.classList.toggle('near-bottom', screenOverhang.bottom > 4);
  const W = window.innerWidth || stageDims(prefs.scale).w;
  const H = window.innerHeight || stageDims(prefs.scale).h;
  const hw = hudEl.offsetWidth || 324;
  const handleW = 24;
  const rx = Math.max(0, Math.min(Math.max(0, W - handleW - 16), Math.round(screenOverhang.right)));
  const by = Math.max(0, Math.min(Math.max(0, H - 48), Math.round(screenOverhang.bottom)));
  const visLeft = Math.max(6, Math.round(screenOverhang.left) + 6);
  const visRight = Math.min(W - rx - handleW - 14, Math.round(W - screenOverhang.right) - handleW - 14);
  const defaultLeft = (W - hw) / 2;
  let targetLeft = defaultLeft;
  if (targetLeft < visLeft) targetLeft = visLeft;
  if (targetLeft + hw > visRight) targetLeft = Math.max(6, visRight - hw);
  const dx = Math.round(targetLeft - defaultLeft);
  hudEl.style.setProperty('--hud-dx', `${dx}px`);
  hudEl.style.setProperty('--hud-dy', `${by}px`);
  resizeHandleEl.style.setProperty('--handle-rx', `${rx}px`);
  resizeHandleEl.style.setProperty('--handle-by', `${by}px`);
}

window.__setScreenOverhang = (left = 0, right = 0, bottom = 0) => {
  screenOverhang = {
    left: Math.max(0, Number(left) || 0),
    right: Math.max(0, Number(right) || 0),
    bottom: Math.max(0, Number(bottom) || 0),
  };
  applyHudOverhang();
  collectHitRects(true);
};

function showHud() {
  clearTimeout(hudHideTimer);
  if (!hudVisible) {
    hudVisible = true;
    document.body.classList.add('hud-visible');
    collectHitRects();
  }
}

function scheduleHideHud() {
  clearTimeout(hudHideTimer);
  if (drawerOpen || connOpen || activeDragging) return;
  hudHideTimer = setTimeout(() => {
    if (drawerOpen || connOpen || activeDragging) return;
    hudVisible = false;
    document.body.classList.remove('hud-visible');
    collectHitRects();
  }, 1100);
}

window.__setGlobalPointer = (x, y) => {
  setPointer({ x, y });
};

window.__flashPetNotice = (agentKey, text) => {
  if (!pets.has(agentKey) || typeof text !== 'string' || !text) return;
  petNotices.set(agentKey, { text, until: performance.now() + 2200 });
  updateSocialAndRender();
};

function applySpritePosition(pet) {
  const p = prefs.agents[pet.key];
  const pos = logicalToScreen(p.x, p.y, prefs.scale);
  pet.card.style.transform = `translate3d(${pos.x}px, ${pos.y}px, 0)`;
  pet.card.style.zIndex = String(10 + Math.round(p.y / 10));
}

let liveScaling = false;

function applyScale(nextScale, { notifySwift = true, save = true, animate = false, live = false } = {}) {
  const s = clampScale(nextScale);
  const changed = Math.abs(s - prefs.scale) >= 0.004;
  prefs.scale = s;
  const dims = stageDims(s);
  const root = document.documentElement.style;
  root.setProperty('--scale', String(dims.s));
  root.setProperty('--stage-w', `${dims.w}px`);
  root.setProperty('--stage-h', `${dims.h}px`);

  const pct = Math.round(dims.s * 100);
  if (scaleSliderEl) scaleSliderEl.value = String(pct);
  if (scaleValEl) scaleValEl.textContent = `${pct}%`;

  for (const pet of pets.values()) {
    applySpritePosition(pet);
  }
  if (notifySwift && (changed || !live)) {
    window.webkit?.messageHandlers?.windowAction?.postMessage({ type: 'setScale', scale: dims.s, animate, live });
  }
  if (save) {
    scheduleSavePrefs();
  }
  if (!live) {
    applyHudOverhang();
    collectHitRects(true);
  }
}

function computeLookAt(viewerKey, targetKey) {
  const a = prefs.agents[viewerKey];
  const b = prefs.agents[targetKey];
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const dist = Math.hypot(dx, dy) || 1;
  const mag = Math.min(0.92, Math.max(0.38, dist / 150));
  return {
    x: Number(((dx / dist) * mag).toFixed(2)),
    y: Number(((dy / dist) * mag * 0.72).toFixed(2)),
  };
}

let socialState = {
  expiresAt: 0,
  pair: null,
  chatterKey: null,
  chatterText: '',
  chatterUntil: 0,
  watchingKey: null,
};

function pickSocialIntent(now) {
  const idleKeys = [];
  const busyKeys = [];
  for (const [key, pet] of pets) {
    if (pet.state === 'idle') idleKeys.push(key);
    else if (pet.state === 'working' || pet.state === 'thinking') busyKeys.push(key);
  }
  const nextExpire = now + 3400 + Math.random() * 2000;
  const roll = Math.random();

  if (idleKeys.length >= 2 && roll < 0.58) {
    const first = idleKeys[Math.floor(Math.random() * idleKeys.length)];
    const others = idleKeys.filter((k) => k !== first);
    const second = others[Math.floor(Math.random() * others.length)];
    const emitChatter = Math.random() < 0.45;
    socialState = {
      expiresAt: nextExpire,
      pair: [first, second],
      chatterKey: emitChatter ? first : null,
      chatterText: emitChatter ? CHATTER_ICONS[Math.floor(Math.random() * CHATTER_ICONS.length)] : '',
      chatterUntil: now + 2200,
      watchingKey: null,
    };
    return;
  }

  if (idleKeys.length >= 1 && busyKeys.length >= 1 && roll < 0.84) {
    const target = busyKeys[Math.floor(Math.random() * busyKeys.length)];
    socialState = {
      expiresAt: nextExpire,
      pair: null,
      chatterKey: null,
      chatterText: '',
      chatterUntil: 0,
      watchingKey: target,
    };
    return;
  }

  socialState = {
    expiresAt: nextExpire,
    pair: null,
    chatterKey: null,
    chatterText: '',
    chatterUntil: 0,
    watchingKey: null,
  };
}

function formatBubbleText(state, tool) {
  if (state === 'waiting' && tool === 'Ask') return '等你回答';
  if (state === 'waiting') return tool ? `等你确认 · ${tool}` : '等你确认';
  if (state === 'blocked') return tool ? `遇到问题 · ${tool}` : '遇到问题！';
  if (state === 'done') return '本轮结束 ✓';
  if (state === 'thinking') return '思考中 ···';
  if (state === 'working') {
    if (!tool) return '工作中';
    return TOOL_TEXT[tool] || `工作中 · ${tool}`;
  }
  return '';
}

function updateSocialAndRender() {
  const now = performance.now();
  let focus = null;
  const priority = { waiting: 3, blocked: 2, done: 1 };
  for (const [key, pet] of pets) {
    const score = priority[pet.state] || 0;
    if (score > 0 && (!focus || score > focus.score)) {
      focus = { key, state: pet.state, score };
    }
  }

  if (!focus && now >= socialState.expiresAt) {
    pickSocialIntent(now);
  }

  let hitDirty = false;
  for (const [key, pet] of pets) {
    let lookAt = null;
    let mood = pet.state === 'done' ? 'happy' : 'neutral';
    let bubbleText = '';
    let isChatter = false;

    const notice = petNotices.get(key);
    if (notice && now >= notice.until) {
      petNotices.delete(key);
    }

    if (notice && now < notice.until) {
      bubbleText = notice.text;
      isChatter = true;
    } else if (pet.state !== 'idle') {
      bubbleText = formatBubbleText(pet.state, pet.tool);
    } else if (focus && focus.key !== key) {
      lookAt = computeLookAt(key, focus.key);
      if (focus.state === 'done') mood = 'happy';
    } else if (!focus) {
      if (socialState.pair && (socialState.pair[0] === key || socialState.pair[1] === key)) {
        const partner = socialState.pair[0] === key ? socialState.pair[1] : socialState.pair[0];
        lookAt = computeLookAt(key, partner);
        if (socialState.pair[0] === key) mood = 'happy';
        if (socialState.chatterKey === key && now < socialState.chatterUntil) {
          bubbleText = socialState.chatterText;
          isChatter = true;
        }
      } else if (socialState.watchingKey && socialState.watchingKey !== key) {
        lookAt = computeLookAt(key, socialState.watchingKey);
      }
    }

    const renderKey = `${pet.state}|${mood}|${lookAt ? `${lookAt.x},${lookAt.y}` : 'ptr'}`;
    if (pet.lastRenderKey !== renderKey) {
      pet.lastRenderKey = renderKey;
      pet.avatar.update({
        state: DOCK_POSES[pet.state] || pet.state,
        mood,
        lookAt,
        followPointer: lookAt === null,
      });
    }

    const showBubble = Boolean(bubbleText);
    const bubbleChanged =
      pet.bubble.textContent !== bubbleText ||
      pet.bubble.dataset.show !== String(showBubble) ||
      pet.bubble.classList.contains('chatter') !== isChatter;
    if (bubbleChanged) {
      pet.bubble.textContent = bubbleText;
      pet.bubble.dataset.show = String(showBubble);
      pet.bubble.classList.toggle('chatter', isChatter);
      hitDirty = true;
    }
  }
  if (hitDirty) collectHitRects();
}

const dragCancelFns = [];
let activeGesture = null;
let finishScaleGesture = () => {};

function cancelActiveGesture(except = null) {
  if (!activeGesture || activeGesture === except) return;
  if (activeGesture === 'slider' || activeGesture === 'resize') {
    finishScaleGesture({ sendEndScale: true, save: true });
    return;
  }
  for (const cancel of dragCancelFns) {
    try { cancel(); } catch {}
  }
  activeGesture = null;
  activeDragging = false;
}

window.__cancelAllDrags = () => {
  if (liveScaling) {
    finishScaleGesture({ sendEndScale: true, save: true });
  }
  for (const cancel of dragCancelFns) {
    try { cancel(); } catch {}
  }
  activeGesture = null;
  activeDragging = false;
  collectHitRects(true);
  if (!drawerOpen && !connOpen) scheduleHideHud();
};

window.__openPanel = (which) => {
  if (which === 'conn') {
    if (drawerOpen) setDrawerOpen(false);
    setConnOpen(true);
  } else if (which === 'drawer') {
    if (connOpen) setConnOpen(false, { silent: true });
    setDrawerOpen(true);
  }
};

window.__showHudBriefly = () => {
  showHud();
  if (!drawerOpen && !connOpen) scheduleHideHud();
};

function mountColony() {
  for (const item of DEFAULT_ROSTER) {
    const cfg = prefs.agents[item.key];
    const card = document.createElement('article');
    card.className = 'pet sprite';
    card.dataset.agent = item.key;
    card.dataset.state = 'idle';
    card.style.setProperty('--coat', cfg.color);
    card.style.setProperty('--state', STATE_META.idle[1]);
    card.innerHTML =
      '<div class="bubble" data-show="false"></div>' +
      '<div class="figure"></div>' +
      '<div class="shadow"></div>' +
      '<div class="nametag"><i class="dot"></i><span></span></div>';

    card.querySelector('.nametag span').textContent = item.label;
    const figure = card.querySelector('.figure');
    const avatar = mountAvatar(figure, {
      definition: DEFS[cfg.defId],
      material: MATERIALS[cfg.mat],
      color: cfg.color,
      eyeColor: '#242030',
      depth: 8,
      followPointer: true,
    });

    const pet = {
      key: item.key,
      label: item.label,
      card,
      figure,
      bubble: card.querySelector('.bubble'),
      avatar,
      state: 'idle',
      tool: '',
      lastRenderKey: '',
    };
    pets.set(item.key, pet);
    applySpritePosition(pet);
    colonyEl.append(card);

    card.addEventListener('pointerenter', showHud);
    card.addEventListener('pointerleave', scheduleHideHud);

    let dragCtx = null;
    card.addEventListener('pointerdown', (ev) => {
      if (ev.button !== 0) return;
      ev.preventDefault();
      cancelActiveGesture('pet');
      try { card.setPointerCapture(ev.pointerId); } catch {}
      const mode = (drawerOpen || ev.altKey) ? 'pet' : 'window';
      const cur = prefs.agents[item.key];
      dragCtx = {
        mode,
        pointerId: ev.pointerId,
        startClientX: ev.clientX,
        startClientY: ev.clientY,
        startScreenX: ev.screenX,
        startScreenY: ev.screenY,
        origX: cur.x,
        origY: cur.y,
        moved: false,
      };
      activeGesture = mode;
      activeDragging = true;
      showHud();
      collectHitRects(true);
    });

    card.addEventListener('pointermove', (ev) => {
      if (!dragCtx || ev.pointerId !== dragCtx.pointerId) return;
      const dx = dragCtx.mode === 'window'
        ? ev.screenX - dragCtx.startScreenX
        : ev.clientX - dragCtx.startClientX;
      const dy = dragCtx.mode === 'window'
        ? ev.screenY - dragCtx.startScreenY
        : ev.clientY - dragCtx.startClientY;
      if (!dragCtx.moved && Math.hypot(dx, dy) > 4) {
        dragCtx.moved = true;
        card.classList.add('dragging');
        if (dragCtx.mode === 'window') {
          window.webkit?.messageHandlers?.windowAction?.postMessage({ type: 'beginWindowDrag', dx, dy });
        }
      }
      if (!dragCtx.moved) return;
      if (dragCtx.mode === 'window') {
        window.webkit?.messageHandlers?.windowAction?.postMessage({ type: 'moveWindow', dx, dy });
      } else {
        const s = prefs.scale || DEFAULT_SCALE;
        const clamped = clampLogicalPos(dragCtx.origX + dx / s, dragCtx.origY + dy / s);
        prefs.agents[item.key].x = clamped.x;
        prefs.agents[item.key].y = clamped.y;
        applySpritePosition(pet);
        collectHitRects();
      }
    });

    const finishDrag = (ev) => {
      if (!dragCtx || (ev?.pointerId != null && ev.pointerId !== dragCtx.pointerId)) return;
      const { mode, moved } = dragCtx;
      dragCtx = null;
      if (activeGesture === mode) activeGesture = null;
      activeDragging = false;
      card.classList.remove('dragging');
      if (moved) {
        lastDragEndAt = performance.now();
        if (mode === 'window') {
          window.webkit?.messageHandlers?.windowAction?.postMessage({ type: 'endWindowDrag' });
        } else {
          scheduleSavePrefs();
        }
      } else if (drawerOpen) {
        selectDrawerAgent(item.key);
      }
      collectHitRects(true);
      if (!drawerOpen && !connOpen) scheduleHideHud();
    };
    card.addEventListener('pointerup', finishDrag);
    card.addEventListener('pointercancel', finishDrag);
    card.addEventListener('lostpointercapture', finishDrag);
    dragCancelFns.push(() => {
      if (!dragCtx) return;
      const { mode, moved } = dragCtx;
      dragCtx = null;
      if (activeGesture === mode) activeGesture = null;
      card.classList.remove('dragging');
      if (moved) {
        lastDragEndAt = performance.now();
        if (mode === 'pet') scheduleSavePrefs();
      }
    });
    card.addEventListener('dblclick', (ev) => {
      ev.preventDefault();
      if (activeDragging || performance.now() - lastDragEndAt < 380) return;
      if (drawerOpen) {
        selectDrawerAgent(item.key);
        return;
      }
      card.classList.remove('activating');
      void card.offsetWidth;
      card.classList.add('activating');
      setTimeout(() => card.classList.remove('activating'), 260);
      window.webkit?.messageHandlers?.windowAction?.postMessage({ type: 'activateAgent', agent: item.key });
    });
    card.addEventListener('contextmenu', (ev) => {
      ev.preventDefault();
      selectDrawerAgent(item.key);
      if (!drawerOpen) setDrawerOpen(true);
    });
  }
}

function measurePanelHeight(panelEl, minHeight = 0) {
  const prevMaxH = panelEl.style.maxHeight;
  panelEl.style.maxHeight = 'none';
  const h = Math.ceil(panelEl.getBoundingClientRect().height || panelEl.offsetHeight || 0);
  panelEl.style.maxHeight = prevMaxH;
  return Math.max(minHeight, h);
}

function setDrawerOpen(open) {
  if (liveScaling) {
    finishScaleGesture({ sendEndScale: true, save: true });
  }
  drawerOpen = open;
  drawerEl.hidden = !open;
  if (open) setConnOpen(false, { silent: true });
  document.body.classList.toggle('drawer-open', open);
  el('toggle-drawer').setAttribute('aria-expanded', String(open));
  for (const [key, pet] of pets) {
    pet.card.classList.toggle('is-selected', open && key === activeAgentKey);
    applySpritePosition(pet);
  }
  if (open) {
    showHud();
    renderDrawer();
  } else {
    scheduleHideHud();
  }
  applyHudOverhang();
  const panelHeight = open ? measurePanelHeight(drawerEl, 212) : 0;
  window.webkit?.messageHandlers?.windowAction?.postMessage({ type: 'drawer', open, panelHeight });
  collectHitRects(true);
  setTimeout(() => collectHitRects(true), 260);
}

// ---- Agent connection panel (neutral observer hooks) ----

let connStatus = null;
let connBusy = '';
let connPollTimer = 0;
let connActionMsg = null; // { text: string, kind: 'ok' | 'warn' | 'error' } | null
let connRead = null;
let connReadFailed = false;
let lastConnPanelHeight = 0;
let connConfirmation = null;
let connConfirmationTimer = 0;
const previousReceipts = new Map();

function shortenPath(fullPath, home) {
  if (!fullPath) return '';
  if (home && fullPath.startsWith(home + '/')) {
    return '~' + fullPath.slice(home.length);
  }
  return fullPath;
}

function formatRowHint(agentKey, info, home) {
  const cfg = info?.configured;
  if (!cfg) return { text: connReadFailed ? '状态不可用，已暂停操作' : '正在核对配置…', state: '' };
  if (cfg.error) {
    return { text: `配置错误：${cfg.error}`, state: 'err' };
  }
  if (Array.isArray(cfg.warnings) && cfg.warnings.length > 0) {
    return { text: cfg.warnings[0], state: 'warn' };
  }
  const paths = Array.isArray(cfg.paths) && cfg.paths.length ? cfg.paths : (cfg.path ? [cfg.path] : []);
  const shortList = paths.map((p) => shortenPath(p, home));
  let summary = shortList.length <= 2
    ? shortList.join(' + ')
    : `${shortList[0]} 等 ${shortList.length} 处`;
  if (agentKey === 'codex') {
    summary += ' · 首次需 /hooks 审核';
  }
  if ((cfg.needs_directory ?? !cfg.detected) && !cfg.installed) {
    return { text: `未检测到目录 · 连接将写入 ${summary}`, state: '' };
  }
  if (cfg.partial) {
    return { text: `部分路径尚未写入 · ${summary}`, state: 'warn' };
  }
  return { text: summary, state: '' };
}

function syncConnPanelHeight() {
  if (!connOpen) return;
  const h = measurePanelHeight(connEl, 212);
  if (Math.abs(h - lastConnPanelHeight) >= 2) {
    lastConnPanelHeight = h;
    window.webkit?.messageHandlers?.windowAction?.postMessage({ type: 'drawer', open: true, panelHeight: h });
    collectHitRects(true);
  }
}

function setConnOpen(open, { silent = false } = {}) {
  if (!silent && liveScaling) {
    finishScaleGesture({ sendEndScale: true, save: true });
  }
  connOpen = open;
  connEl.hidden = !open;
  document.body.classList.toggle('conn-open', open);
  el('toggle-conn').setAttribute('aria-expanded', String(open));
  for (const pet of pets.values()) {
    applySpritePosition(pet);
  }
  applyHudOverhang();
  // In-flight reads belong only to the panel that started them. A write
  // survives closing the panel and will refresh it if it has reopened.
  cancelConnRead();
  cancelConfirmation();
  connReadFailed = false;
  connStatus = null;
  connActionMsg = null;
  lastConnPanelHeight = 0;
  clearInterval(connPollTimer);
  connPollTimer = 0;
  if (open) {
    if (!silent && drawerOpen) setDrawerOpen(false);
    showHud();
    renderConnPanel(false);
    refreshConnStatus();
    connPollTimer = setInterval(refreshConnStatus, 2000);
  } else if (!silent) {
    scheduleHideHud();
  }
  if (!silent) {
    const h = open ? measurePanelHeight(connEl, 212) : (drawerOpen ? measurePanelHeight(drawerEl, 212) : 0);
    if (open) lastConnPanelHeight = h;
    window.webkit?.messageHandlers?.windowAction?.postMessage({ type: 'drawer', open: open || drawerOpen, panelHeight: h });
    collectHitRects(true);
    setTimeout(() => collectHitRects(true), 260);
  }
}

function cancelConnRead() {
  connRead?.abort();
  connRead = null;
}

async function requestAdmin(kind, controller, payload) {
  const timeout = setTimeout(() => controller.abort(), payload ? 12000 : 5000);
  try {
    const options = { signal: controller.signal, cache: 'no-store' };
    if (payload) {
      options.method = 'POST';
      options.headers = { 'Content-Type': 'application/json' };
      options.body = JSON.stringify(payload);
    }
    const res = await fetch(`/admin/${kind}`, options);
    const out = await res.json();
    if (!res.ok) throw new Error(out?.error || `HTTP ${res.status}`);
    return out;
  } finally {
    clearTimeout(timeout);
  }
}

function validConnStatus(data) {
  return typeof data?._meta?.bundle_stable === 'boolean' && typeof data._meta.revision === 'string'
    && data._meta.revision.length > 0 && DEFAULT_ROSTER.every(({ key }) => {
    const info = data[key];
    const cfg = info?.configured;
    return typeof cfg?.installed === 'boolean' && typeof cfg.any_installed === 'boolean'
      && typeof cfg.detected === 'boolean' && Number.isSafeInteger(info.events_received) && info.events_received >= 0
      && ((typeof cfg.path === 'string' && cfg.path.length > 0)
        || (typeof cfg.error === 'string' && cfg.error && !cfg.repairable && !cfg.any_installed && !cfg.installed))
      && (cfg.paths == null || (Array.isArray(cfg.paths) && cfg.paths.every((p) => typeof p === 'string')));
  });
}

async function refreshConnStatus() {
  if (!connOpen || connBusy || connRead) return;
  const controller = new AbortController();
  connRead = controller;
  try {
    const data = await requestAdmin('status', controller);
    if (connRead !== controller) return;
    if (!validConnStatus(data)) throw new Error('配置状态不完整');
    if (connActionMsg?.kind === 'ok' && configSignature(connStatus) !== configSignature(data)) {
      connActionMsg = null;
    }
    connStatus = data;
    connReadFailed = false;
    for (const { key } of DEFAULT_ROSTER) {
      const { configured, events_received } = data[key];
      if (!configured.installed || configured.disabled_by_config || configured.error) {
        previousReceipts.set(key, events_received);
      }
    }
    if (connConfirmation && connConfirmation.targets !== configSignature(data)) {
      cancelConfirmation();
      connActionMsg = { kind: 'warn', text: '配置已变化，已取消操作。请重新核对。' };
    }
  } catch {
    if (connRead !== controller) return;
    connStatus = null;
    connReadFailed = true;
    cancelConfirmation();
    if (connActionMsg?.kind === 'ok') connActionMsg = null;
  } finally {
    if (connRead === controller) {
      connRead = null;
      renderConnPanel();
    }
  }
}

function configSignature(status) {
  return status && JSON.stringify([status._meta, ...DEFAULT_ROSTER.map(({ key }) => status[key].configured)]);
}

function cancelConfirmation() {
  clearTimeout(connConfirmationTimer);
  connConfirmation = null;
}

function canChangeConfig() {
  return connOpen && !connBusy && connStatus?._meta.bundle_stable === true;
}

function confirmConnAction(kind, agent) {
  if (!canChangeConfig() || connConfirmation) return;
  const text = kind === 'uninstall'
    ? '移除所有工具里的桌宠 Hook 和本机接入入口？其他 Hook 和备份会保留。'
    : `未检测到配置目录。确认创建并写入 ${shortenPath(connStatus[agent].configured.path, connStatus._meta.home)}？`;
  connConfirmation = { kind, agent, text, targets: configSignature(connStatus) };
  connConfirmationTimer = setTimeout(() => {
    cancelConfirmation();
    renderConnPanel();
  }, 15000);
  renderConnPanel();
  el('conn-cancel').focus({ preventScroll: true });
}

function ageText(ms) {
  if (ms == null) return '尚未收到事件';
  if (ms < 90_000) return `最近事件 ${Math.max(1, Math.round(ms / 1000))} 秒前`;
  if (ms < 3_600_000) return `最近事件 ${Math.round(ms / 60_000)} 分钟前`;
  return `最近事件 ${Math.round(ms / 3_600_000)} 小时前`;
}

async function connAction(kind, agent, extra = {}) {
  if (!canChangeConfig()) return;
  cancelConnRead();
  cancelConfirmation();
  connBusy = agent || 'all';
  connActionMsg = null;
  renderConnPanel();
  const controller = new AbortController();
  let result;
  try {
    const payload = { ...extra, revision: connStatus._meta.revision };
    if (agent) payload.agent = agent;
    result = await requestAdmin(kind, controller, payload);
  } catch (err) {
    connActionMsg = controller.signal.aborted
      ? { kind: 'warn', text: '操作超时，请核对刷新后的配置，再决定是否重试。' }
      : { kind: 'error', text: `操作未确认，请核对配置。${err.message}` };
  }
  connBusy = '';
  connStatus = null;
  await refreshConnStatus();
  if (!result || !connStatus || !connOpen) return;

  const cfg = connStatus[agent]?.configured;
  if (kind === 'connect' && cfg.installed && !cfg.disabled_by_config && !cfg.error) {
    connActionMsg = { kind: 'ok', text: '已写入 Hook。请在原工具新开会话，收到事件后再确认接入有效。' };
  } else if (kind === 'disconnect' && result.skipped?.length) {
    connActionMsg = { kind: 'warn', text: '已断开正常配置项，格式异常的文件未改动。' };
  } else if (kind === 'disconnect' && !cfg.any_installed && !cfg.error) {
    connActionMsg = { kind: 'ok', text: '已移除本工具的桌宠 Hook。之前的事件数会保留到桌宠退出。' };
  } else if (kind === 'uninstall' && DEFAULT_ROSTER.every(({ key }) => {
    const item = connStatus[key].configured;
    return !item.any_installed && !item.error;
  })) {
    connActionMsg = { kind: 'ok', text: '已卸载全部桌宠 Hook 和本机接入入口。' };
  } else {
    connActionMsg = { kind: 'warn', text: '配置尚未完全生效，请检查上方路径和提示。' };
  }
  renderConnPanel();
}

function renderConnPanel(syncHeight = true) {
  if (!connOpen) return;
  const meta = connStatus?._meta || null;
  const home = meta?.home || '';
  const bundleBlocked = meta?.bundle_stable === false;
  const readOnly = !canChangeConfig() || Boolean(connConfirmation);

  const bannerEl = el('conn-bundle-warn');
  if (bannerEl) {
    if (bundleBlocked) {
      bannerEl.textContent = meta.bundle_warning || '当前仅可预览，请移入「应用程序」后重新打开。';
      bannerEl.hidden = false;
    } else {
      bannerEl.textContent = '';
      bannerEl.hidden = true;
    }
  }

  const listEl = el('conn-list');
  const rows = DEFAULT_ROSTER.map((item) => {
    const info = connStatus?.[item.key];
    const cfg = info?.configured || {};
    const configured = Boolean(cfg.installed);
    const anyInstalled = Boolean(cfg.any_installed);
    const partial = Boolean(cfg.partial);
    const disabledByConfig = Boolean(cfg.disabled_by_config);
    const hasError = Boolean(cfg.error);
    const repairable = hasError && cfg.repairable === true;
    const received = (info?.events_received ?? 0) > 0;
    const row = document.createElement('div');
    row.className = 'conn-row';
    row.dataset.agent = item.key;

    const head = document.createElement('div');
    head.className = 'conn-row-head';
    const dot = document.createElement('i');
    dot.className = 'tab-dot';
    dot.style.background = prefs.agents[item.key].color;
    const name = document.createElement('strong');
    name.textContent = item.label;
    const badges = document.createElement('span');
    badges.className = 'conn-badges';
    const cfgBadge = document.createElement('em');
    cfgBadge.className = 'conn-badge';
    if (!info) {
      cfgBadge.textContent = connReadFailed ? '未知' : '核对中';
    } else if (hasError) {
      cfgBadge.dataset.state = 'err';
      cfgBadge.textContent = '配置异常';
    } else if (disabledByConfig) {
      cfgBadge.dataset.state = 'warn';
      cfgBadge.textContent = '已禁用';
    } else if (configured) {
      cfgBadge.dataset.on = 'true';
      cfgBadge.textContent = '已配置';
    } else if (partial) {
      cfgBadge.dataset.state = 'warn';
      cfgBadge.textContent = '部分配置';
    } else {
      cfgBadge.dataset.on = 'false';
      cfgBadge.textContent = '未配置';
    }
    const rxBadge = document.createElement('em');
    rxBadge.className = 'conn-badge';
    const active = configured && !disabledByConfig && !hasError;
    const fresh = active && info.events_received > (previousReceipts.get(item.key) || 0);
    rxBadge.dataset.on = String(fresh);
    rxBadge.textContent = received
      ? `${fresh ? '已收到' : '历史'} ${info.events_received} 次`
      : '未收到事件';
    badges.append(cfgBadge);
    if (info) badges.append(rxBadge);
    head.append(dot, name, badges);

    const hintInfo = formatRowHint(item.key, info, home);
    const hint = document.createElement('p');
    hint.className = 'conn-hint';
    if (hintInfo.state) hint.dataset.state = hintInfo.state;
    hint.textContent = hintInfo.text;
    hint.title = hintInfo.text;

    const foot = document.createElement('div');
    foot.className = 'conn-row-foot';
    const age = document.createElement('span');
    age.className = 'conn-age';
    age.textContent = info ? ageText(info.last_event_age_ms) : '';
    if (repairable) age.textContent = '请重新连接桌宠入口';
    else if (hasError) age.textContent = '请先修复配置文件';
    else if (disabledByConfig) age.textContent = '请在原工具启用 Hook';
    else if (active && !fresh) age.textContent = item.key === 'codex' ? '用 /hooks 审核后新开会话' : '请在原工具新开会话测试';
    const btnGroup = document.createElement('span');
    btnGroup.className = 'conn-row-btns';
    if (!configured && anyInstalled) {
      const discBtn = document.createElement('button');
      discBtn.type = 'button';
      discBtn.className = 'pill-btn conn-btn conn-btn-ghost';
      discBtn.disabled = readOnly;
      discBtn.textContent = '断开已接';
      discBtn.title = hasError && !repairable ? '断开已接入且正常的配置，跳过格式异常文件' : '断开已接入的配置';
      discBtn.onclick = () => connAction('disconnect', item.key, hasError && !repairable ? { skip_invalid: true } : {});
      btnGroup.append(discBtn);
    }
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'pill-btn conn-btn';
    const nextAction = configured ? 'disconnect' : 'connect';
    btn.disabled = readOnly || (!configured && ((hasError && !repairable) || disabledByConfig));
    btn.textContent = connBusy === item.key
      ? '处理中…'
      : configured ? '断开' : repairable ? '修复接入' : partial ? '补全接入' : '连接';
    if (bundleBlocked) {
      btn.title = meta?.bundle_warning || '请先将应用移入「应用程序」文件夹';
    }
    btn.onclick = () => {
      if (nextAction === 'connect' && (connStatus[item.key].configured.needs_directory ?? !connStatus[item.key].configured.detected)) confirmConnAction('connect', item.key);
      else connAction(nextAction, item.key);
    };
    btnGroup.append(btn);
    foot.append(age, btnGroup);

    row.append(head, hint, foot);
    return row;
  });
  // Updating an event's age must not detach a focused button.
  rows.forEach((row, index) => {
    const previous = listEl.children[index];
    if (!previous) {
      listEl.append(row);
      return;
    }
    previous.querySelector('.conn-age').textContent = row.querySelector('.conn-age').textContent;
    if (!previous.isEqualNode(row)) previous.replaceWith(row);
  });

  const noteEl = el('conn-note');
  const dismissEl = el('conn-note-dismiss');
  const confirm = el('conn-confirm');
  const cancel = el('conn-cancel');
  confirm.hidden = cancel.hidden = !connConfirmation;
  confirm.disabled = cancel.disabled = !connConfirmation;
  dismissEl.hidden = true;
  if (connConfirmation) {
    noteEl.textContent = connConfirmation.text;
    noteEl.dataset.kind = 'warn';
    confirm.dataset.kind = connConfirmation.kind;
    confirm.textContent = connConfirmation.kind === 'uninstall' ? '确认卸载' : '创建并连接';
  } else if (connReadFailed) {
    noteEl.textContent = '暂时读不到本机配置，正在重试。若持续失败，请在菜单栏刷新连接。';
    noteEl.dataset.kind = 'warn';
  } else if (connActionMsg) {
    noteEl.textContent = connActionMsg.text;
    noteEl.dataset.kind = connActionMsg.kind;
    dismissEl.hidden = false;
  } else {
    noteEl.textContent = '「已配置」表示已写入 Hook。「已收到」统计本次启动以来的事件。桌宠只显示脱敏状态，不代批权限。';
    noteEl.dataset.kind = '';
  }

  const uninstallBtn = el('conn-uninstall');
  uninstallBtn.disabled = readOnly;
  uninstallBtn.textContent = connBusy === 'all' ? '卸载中…' : '全部卸载';
  if (syncHeight) syncConnPanelHeight();
}

function selectDrawerAgent(key) {
  activeAgentKey = key;
  for (const [k, pet] of pets) {
    pet.card.classList.toggle('is-selected', drawerOpen && k === activeAgentKey);
  }
  renderDrawer();
}

function applyAgentAppearance(key) {
  const cfg = prefs.agents[key];
  const pet = pets.get(key);
  if (!pet) return;
  pet.card.style.setProperty('--coat', cfg.color);
  pet.avatar.update({
    definition: DEFS[cfg.defId],
    material: MATERIALS[cfg.mat],
    color: cfg.color,
  });
  pet.lastRenderKey = '';
  scheduleSavePrefs();
  renderDrawer();
}

function renderDrawer() {
  if (!drawerOpen) return;
  const cur = prefs.agents[activeAgentKey];

  const tabsEl = el('agent-tabs');
  tabsEl.replaceChildren(
    ...DEFAULT_ROSTER.map((item) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'agent-tab';
      btn.role = 'tab';
      btn.setAttribute('aria-selected', String(item.key === activeAgentKey));
      const dot = document.createElement('i');
      dot.className = 'tab-dot';
      dot.style.background = prefs.agents[item.key].color;
      btn.append(dot, item.label);
      btn.onclick = () => selectDrawerAgent(item.key);
      return btn;
    }),
  );

  const gridEl = el('avatar-grid');
  gridEl.replaceChildren(
    ...GALLERY_DEFS.map((def) => {
      const cell = document.createElement('button');
      cell.type = 'button';
      cell.className = 'av-cell';
      cell.role = 'option';
      cell.setAttribute('aria-selected', String(cur.defId === def.id));
      const thumb = document.createElement('span');
      thumb.className = 'av-thumb';
      thumb.innerHTML = renderAvatarSvg(def, {
        color: AVATAR_COLORS[def.id] || '#ff6a1a',
        eyeColor: '#242030',
        size: 24,
        still: true,
      });
      const label = document.createElement('span');
      label.className = 'av-name';
      label.textContent = AVATAR_LABELS[def.id] || def.name;
      cell.append(thumb, label);
      cell.onclick = () => {
        prefs.agents[activeAgentKey].defId = def.id;
        applyAgentAppearance(activeAgentKey);
      };
      return cell;
    }),
  );

  document.querySelectorAll('[data-mat]').forEach((btn) => {
    btn.setAttribute('aria-pressed', String(btn.dataset.mat === cur.mat));
  });

  const paletteEl = el('palette-group');
  const swatches = PALETTE.map((hex) => {
    const sw = document.createElement('button');
    sw.type = 'button';
    sw.className = 'swatch';
    sw.style.background = hex;
    sw.title = hex;
    sw.setAttribute('aria-pressed', String(cur.color.toLowerCase() === hex.toLowerCase()));
    sw.onclick = () => {
      prefs.agents[activeAgentKey].color = hex.toLowerCase();
      applyAgentAppearance(activeAgentKey);
    };
    return sw;
  });

  const pickerWrap = document.createElement('label');
  pickerWrap.className = 'color-custom';
  pickerWrap.title = '自定义任意颜色';
  const pickerInput = document.createElement('input');
  pickerInput.type = 'color';
  pickerInput.value = cur.color;
  pickerInput.oninput = (ev) => {
    prefs.agents[activeAgentKey].color = ev.target.value.toLowerCase();
    applyAgentAppearance(activeAgentKey);
  };
  pickerWrap.append(pickerInput);
  paletteEl.replaceChildren(...swatches, pickerWrap);
}

function bindControls() {
  hudEl.addEventListener('pointerenter', showHud);
  hudEl.addEventListener('pointerleave', scheduleHideHud);
  drawerEl.addEventListener('pointerenter', showHud);
  resizeHandleEl.addEventListener('pointerenter', showHud);
  resizeHandleEl.addEventListener('pointerleave', scheduleHideHud);

  el('toggle-drawer').onclick = () => setDrawerOpen(!drawerOpen);
  el('close-drawer').onclick = () => setDrawerOpen(false);
  el('toggle-conn').onclick = () => setConnOpen(!connOpen);
  el('close-conn').onclick = () => setConnOpen(false);
  connEl.addEventListener('pointerenter', showHud);
  // A fast reply can put Disconnect directly under a second Connect click.
  // Capture on the stable parent because replacing a button resets click.detail.
  let lastPointerClick;
  el('conn-list').addEventListener('click', (ev) => {
    if (!ev.detail) return; // keyboard
    const agent = ev.target.closest('button')?.closest('.conn-row')?.dataset.agent;
    if (!agent) return;
    if (agent === lastPointerClick?.agent && ev.timeStamp - lastPointerClick.time < 500) {
      ev.stopPropagation();
      return;
    }
    lastPointerClick = { agent, time: ev.timeStamp };
  }, true);
  el('conn-uninstall').onclick = () => confirmConnAction('uninstall');
  el('conn-confirm').onclick = () => {
    if (!connConfirmation) return;
    const { kind, agent } = connConfirmation;
    connAction(kind, agent, kind === 'uninstall' ? { confirm: true } : { confirm_missing: true });
  };
  el('conn-cancel').onclick = () => {
    cancelConfirmation();
    renderConnPanel();
  };
  el('conn-note-dismiss').onclick = () => {
    connActionMsg = null;
    renderConnPanel();
  };
  window.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape' && connConfirmation) el('conn-cancel').click();
  });
  el('close-app').onclick = () => {
    window.webkit?.messageHandlers?.windowAction?.postMessage({ type: 'close' });
  };

  document.querySelectorAll('[data-mat]').forEach((btn) => {
    btn.onclick = () => {
      prefs.agents[activeAgentKey].mat = btn.dataset.mat;
      applyAgentAppearance(activeAgentKey);
    };
  });

  const namesBtn = el('toggle-names');
  const applyShowNames = (show, { save = true } = {}) => {
    prefs.showNames = Boolean(show);
    document.body.classList.toggle('names-hidden', !prefs.showNames);
    if (namesBtn) {
      namesBtn.textContent = prefs.showNames ? '藏名' : '显名';
      namesBtn.setAttribute('aria-pressed', String(prefs.showNames));
      namesBtn.title = prefs.showNames
        ? '隐藏宠物名字（隐藏后鼠标悬停单只仍会临时显示）'
        : '恢复常驻显示所有宠物名字';
    }
    if (save) scheduleSavePrefs();
    collectHitRects(true);
  };
  applyShowNames(prefs.showNames, { save: false });
  if (namesBtn) {
    namesBtn.onclick = () => applyShowNames(!prefs.showNames);
  }

  const formationBtn = el('toggle-formation');
  const syncFormationLabel = () => {
    formationBtn.textContent = prefs.formation === 'cluster' ? '↺ 散开' : '↺ 聚拢';
  };
  syncFormationLabel();
  formationBtn.onclick = () => {
    prefs.formation = prefs.formation === 'cluster' ? 'huddle' : 'cluster';
    for (const item of DEFAULT_ROSTER) {
      const target = FORMATIONS[prefs.formation][item.key];
      prefs.agents[item.key].x = target.x;
      prefs.agents[item.key].y = target.y;
      applySpritePosition(pets.get(item.key));
    }
    syncFormationLabel();
    scheduleSavePrefs();
    collectHitRects(true);
  };

  el('reset-all').onclick = () => {
    prefs.formation = 'huddle';
    for (const item of DEFAULT_ROSTER) {
      const target = FORMATIONS.huddle[item.key];
      prefs.agents[item.key] = {
        defId: item.defId,
        mat: item.mat,
        color: item.color,
        x: target.x,
        y: target.y,
      };
      applyAgentAppearance(item.key);
    }
    syncFormationLabel();
    applyShowNames(true, { save: false });
    applyScale(DEFAULT_SCALE, { notifySwift: true, save: true, animate: true });
  };

  // Unified live-scale gesture state & finalizer (slider, resize handle, blur, panel toggle, native cancel).
  let sliderDrag = null;
  let resizeDrag = null;
  const SLIDER_THUMB_HALF = 5.5;

  finishScaleGesture = ({ sendEndScale = true, save = true } = {}) => {
    if (!sliderDrag && !resizeDrag && !liveScaling) return;
    sliderDrag = null;
    resizeDrag = null;
    liveScaling = false;
    activeDragging = false;
    if (activeGesture === 'slider' || activeGesture === 'resize') {
      activeGesture = null;
    }
    for (const pet of pets.values()) applySpritePosition(pet);
    applyHudOverhang();
    collectHitRects(true);
    if (save) {
      scheduleSavePrefs({ immediate: true });
    }
    if (sendEndScale) {
      window.webkit?.messageHandlers?.windowAction?.postMessage({ type: 'endScale' });
    }
    if (!drawerOpen && !connOpen) scheduleHideHud();
  };

  // Scale slider in HUD — track immutable ev.screenX so window resizing never causes slider feedback jitter.
  scaleSliderEl.addEventListener('pointerdown', (ev) => {
    if (ev.button !== 0) return;
    ev.preventDefault();
    cancelActiveGesture('slider');
    cancelPendingSavePrefs();
    try { scaleSliderEl.setPointerCapture(ev.pointerId); } catch {}
    const rect = scaleSliderEl.getBoundingClientRect();
    const usableW = Math.max(16, rect.width - SLIDER_THUMB_HALF * 2);
    const curFrac = (prefs.scale - MIN_SCALE) / (MAX_SCALE - MIN_SCALE);
    const thumbCenterX = rect.left + SLIDER_THUMB_HALF + curFrac * usableW;
    let initialScale = prefs.scale;
    if (Math.abs(ev.clientX - thumbCenterX) > SLIDER_THUMB_HALF + 3) {
      const frac = Math.max(0, Math.min(1, (ev.clientX - (rect.left + SLIDER_THUMB_HALF)) / usableW));
      initialScale = clampScale(MIN_SCALE + frac * (MAX_SCALE - MIN_SCALE));
    }
    sliderDrag = { pointerId: ev.pointerId, startScreenX: ev.screenX, startScale: initialScale, usableW };
    activeGesture = 'slider';
    activeDragging = true;
    liveScaling = true;
    showHud();
    if (Math.abs(initialScale - prefs.scale) >= 0.004) {
      applyScale(initialScale, { notifySwift: true, save: false, animate: false, live: true });
    }
    collectHitRects(true);
  });
  scaleSliderEl.addEventListener('pointermove', (ev) => {
    if (!sliderDrag || ev.pointerId !== sliderDrag.pointerId) return;
    const dx = ev.screenX - sliderDrag.startScreenX;
    const next = sliderDrag.startScale + (dx / sliderDrag.usableW) * (MAX_SCALE - MIN_SCALE);
    applyScale(next, { notifySwift: true, save: false, animate: false, live: true });
  });
  const endSlider = (ev) => {
    if (!sliderDrag || (ev?.pointerId != null && ev.pointerId !== sliderDrag.pointerId)) return;
    finishScaleGesture({ sendEndScale: true, save: true });
  };
  scaleSliderEl.addEventListener('pointerup', endSlider);
  scaleSliderEl.addEventListener('pointercancel', endSlider);
  scaleSliderEl.addEventListener('lostpointercapture', endSlider);
  // Keyboard accessibility fallback
  scaleSliderEl.addEventListener('input', () => {
    if (sliderDrag) return;
    applyScale(Number(scaleSliderEl.value) / 100, { notifySwift: true, save: true, animate: false, live: false });
  });

  // Corner resize handle drag
  resizeHandleEl.addEventListener('pointerdown', (ev) => {
    if (ev.button !== 0) return;
    ev.preventDefault();
    cancelActiveGesture('resize');
    cancelPendingSavePrefs();
    try { resizeHandleEl.setPointerCapture(ev.pointerId); } catch {}
    resizeDrag = { pointerId: ev.pointerId, startX: ev.screenX, startScale: prefs.scale };
    activeGesture = 'resize';
    activeDragging = true;
    liveScaling = true;
    showHud();
    collectHitRects(true);
  });
  resizeHandleEl.addEventListener('pointermove', (ev) => {
    if (!resizeDrag || ev.pointerId !== resizeDrag.pointerId) return;
    const dx = ev.screenX - resizeDrag.startX;
    applyScale(resizeDrag.startScale + dx / 360, { notifySwift: true, save: false, animate: false, live: true });
  });
  const endResizeDrag = (ev) => {
    if (!resizeDrag || (ev?.pointerId != null && ev.pointerId !== resizeDrag.pointerId)) return;
    finishScaleGesture({ sendEndScale: true, save: true });
  };
  resizeHandleEl.addEventListener('pointerup', endResizeDrag);
  resizeHandleEl.addEventListener('pointercancel', endResizeDrag);
  resizeHandleEl.addEventListener('lostpointercapture', endResizeDrag);

  window.addEventListener('blur', () => {
    if (connConfirmation) el('conn-cancel').click();
    if (liveScaling) {
      finishScaleGesture({ sendEndScale: true, save: true });
    } else if (activeDragging) {
      window.__cancelAllDrags();
    }
  });
}

mountColony();
applyScale(prefs.scale, { notifySwift: false, save: false });
bindControls();

// Dev/test convenience: ?open=drawer|conn opens a panel on load (used by
// screenshot capture); harmless in normal use.
const openParam = new URLSearchParams(location.search).get('open');
if (openParam === 'drawer') setDrawerOpen(true);
if (openParam === 'conn') setConnOpen(true);
updateSocialAndRender();
collectHitRects(true);

if (typeof ResizeObserver !== 'undefined') {
  new ResizeObserver(() => {
    for (const pet of pets.values()) applySpritePosition(pet);
    applyHudOverhang();
    if (!liveScaling) {
      collectHitRects(true);
    }
  }).observe(document.body);
}
setInterval(updateSocialAndRender, 250);

const stream = new EventSource('/events');
function applyStreamSnapshot(agents) {
  linkEl.dataset.up = String(Boolean(agents));
  linkEl.title = agents ? '本地桥接：在线' : '本地桥接：等待恢复';
  for (const [key, pet] of pets) {
    const next = agents?.[key];
    pet.state = typeof next?.state === 'string' && Object.hasOwn(STATE_META, next.state) ? next.state : 'idle';
    pet.tool = typeof next?.tool === 'string' ? next.tool : '';
    pet.card.dataset.state = pet.state;
    pet.card.style.setProperty('--state', STATE_META[pet.state][1]);
  }
  updateSocialAndRender();
}

stream.onerror = () => applyStreamSnapshot(null);
stream.onmessage = ({ data }) => {
  let agents;
  try {
    agents = JSON.parse(data)?.agents;
  } catch {
    // A broken snapshot must not leave a stale action request on screen.
  }
  applyStreamSnapshot(agents);
};

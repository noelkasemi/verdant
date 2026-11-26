/* Verdant · 12 November · a present for you.
   Wakes up only on 12 November (any year). Add ?birthday to the address to preview it on any other day.
   Everything is drawn here with canvas + SVG + Web Audio, so it works in every theme and needs nothing from the internet. */
(function () {
  'use strict';
  var NOW = new Date();
  var FORCE = /[?&]birthday(=|&|#|$)/.test(location.search);
  if (!FORCE && !(NOW.getMonth() === 10 && NOW.getDate() === 12)) return;
  if (window.verdantBirthday) return;

  var R = Math.random, PI2 = Math.PI * 2, PI = Math.PI;
  function rnd(a, b) { return a + R() * (b - a); }
  function pick(a) { return a[(R() * a.length) | 0]; }
  function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }
  function el(tag, cls, html) { var e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; }
  function store(k, v) { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { return null; } }
  var REDUCED = !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);
  var Q = REDUCED ? 0.55 : ((navigator.hardwareConcurrency || 8) <= 4 ? 0.7 : 1);

  /* ------------------------------------------------------------------ gift artwork */
  var DEFS = '<svg class="bday-defs" aria-hidden="true" focusable="false"><defs>' +
    '<linearGradient id="bdgBox" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ff86bf"/><stop offset="1" stop-color="#e42f7e"/></linearGradient>' +
    '<linearGradient id="bdgLid" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ff9ccb"/><stop offset="1" stop-color="#ef4a92"/></linearGradient>' +
    '<linearGradient id="bdgGold" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff3b8"/><stop offset=".5" stop-color="#ffcf55"/><stop offset="1" stop-color="#ee9f26"/></linearGradient>' +
    '<linearGradient id="bdgGloss" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity=".42"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>' +
    '<radialGradient id="bdgKnot" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#fff6c8"/><stop offset=".6" stop-color="#ffc94d"/><stop offset="1" stop-color="#e99a22"/></radialGradient>' +
    '<linearGradient id="bdgCakeA" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffa9d2"/><stop offset="1" stop-color="#ff6fae"/></linearGradient>' +
    '<linearGradient id="bdgCakeB" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff4fa"/><stop offset="1" stop-color="#ffd2e8"/></linearGradient>' +
    '<linearGradient id="bdgCream" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#ffe9f4"/></linearGradient>' +
    '<radialGradient id="bdgFlame" cx=".5" cy=".7" r=".6"><stop offset="0" stop-color="#fff7c4"/><stop offset=".55" stop-color="#ffc83d"/><stop offset="1" stop-color="#ff7a2d"/></radialGradient>' +
    '<radialGradient id="bdgHalo"><stop offset="0" stop-color="#ffd98a" stop-opacity=".85"/><stop offset="1" stop-color="#ffd98a" stop-opacity="0"/></radialGradient>' +
    '<linearGradient id="bdgCrown" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff3b8"/><stop offset=".55" stop-color="#ffcf55"/><stop offset="1" stop-color="#e8961f"/></linearGradient>' +
    '</defs></svg>';

  var LID_PARTS =
    '<rect x="14" y="46" width="92" height="22" rx="8" fill="url(#bdgLid)"/>' +
    '<rect x="52" y="46" width="16" height="22" fill="url(#bdgGold)"/>' +
    '<rect x="14" y="46" width="92" height="7" rx="3.5" fill="#fff" opacity=".24"/>' +
    '<g transform="translate(60 46)"><g class="bday-bowg">' +
    '<path d="M0 0C-6-22-36-31-35-14C-34-3-14-2 0 0Z" fill="url(#bdgGold)"/><path d="M0 0C6-22 36-31 35-14C34-3 14-2 0 0Z" fill="url(#bdgGold)"/>' +
    '<path d="M-5-4C-13-13-25-18-29-14M5-4C13-13 25-18 29-14" stroke="#e29a20" stroke-width="2" fill="none" opacity=".7" stroke-linecap="round"/>' +
    '<circle cy="-1" r="7" fill="url(#bdgKnot)"/></g></g>';
  var BODY_PARTS =
    '<rect x="20" y="62" width="80" height="56" rx="9" fill="url(#bdgBox)"/>' +
    '<rect x="20" y="62" width="30" height="56" rx="9" fill="url(#bdgGloss)"/>' +
    '<rect x="52" y="62" width="16" height="56" fill="url(#bdgGold)"/>' +
    '<g fill="#fff" opacity=".3"><circle cx="32" cy="77" r="2.4"/><circle cx="31" cy="100" r="2"/><circle cx="42" cy="110" r="2.6"/><circle cx="89" cy="79" r="2.2"/><circle cx="80" cy="99" r="2.6"/><circle cx="91" cy="109" r="2"/><circle cx="40" cy="90" r="1.6"/><circle cx="82" cy="88" r="1.6"/></g>' +
    '<path d="M20 108H100V109a9 9 0 0 1-9 9H29a9 9 0 0 1-9-9Z" fill="#7a0a46" opacity=".16"/>';
  function giftSVG() {
    return '<svg class="bday-box" viewBox="0 0 120 130" aria-hidden="true" focusable="false"><ellipse cx="60" cy="121" rx="37" ry="5.5" fill="#1a0030" opacity=".28"/>' +
      BODY_PARTS + '<g class="bday-lidg">' + LID_PARTS + '</g></svg>';
  }
  function lidSVG() {
    return '<svg class="bday-piece" viewBox="0 8 120 64" aria-hidden="true" focusable="false">' + LID_PARTS.replace(/bday-bowg/g, '') + '</svg>';
  }
  function drips(x0, y, w, n, h) {
    var out = '', step = w / n;
    for (var i = 0; i < n; i++) out += '<rect x="' + (x0 + i * step + step * 0.18).toFixed(1) + '" y="' + y + '" width="' + (step * 0.64).toFixed(1) + '" height="' + (h * (i % 2 ? 0.62 : 1)).toFixed(1) + '" rx="' + (step * 0.32).toFixed(1) + '" fill="url(#bdgCream)"/>';
    return out;
  }
  var CAKE =
    '<svg class="bday-cake" viewBox="0 0 200 178" aria-hidden="true" focusable="false">' +
    '<ellipse cx="100" cy="166" rx="92" ry="9" fill="#efe4fb"/><ellipse cx="100" cy="163" rx="92" ry="9" fill="#fff"/>' +
    '<rect x="22" y="104" width="156" height="56" rx="11" fill="url(#bdgCakeA)"/>' +
    '<rect x="22" y="102" width="156" height="14" rx="7" fill="url(#bdgCream)"/>' + drips(22, 108, 156, 12, 22) +
    '<g fill="#ffe27a"><circle cx="44" cy="140" r="2.6"/><circle cx="72" cy="148" r="2.6"/><circle cx="104" cy="141" r="2.6"/><circle cx="136" cy="149" r="2.6"/><circle cx="160" cy="139" r="2.6"/></g>' +
    '<g fill="#8fe6ff"><circle cx="58" cy="144" r="2.4"/><circle cx="88" cy="153" r="2.4"/><circle cx="120" cy="146" r="2.4"/><circle cx="148" cy="153" r="2.4"/></g>' +
    '<rect x="48" y="64" width="104" height="44" rx="10" fill="url(#bdgCakeB)"/>' +
    '<rect x="48" y="62" width="104" height="13" rx="6.5" fill="#fff"/>' + drips(48, 68, 104, 8, 18) +
    '<g fill="#ff6fae"><circle cx="70" cy="96" r="2.6"/><circle cx="96" cy="101" r="2.6"/><circle cx="124" cy="96" r="2.6"/><circle cx="140" cy="102" r="2.6"/></g>' +
    '<g fill="#ff4b6e"><circle cx="100" cy="62" r="6"/><circle cx="76" cy="63" r="5"/><circle cx="124" cy="63" r="5"/></g>' +
    '<g stroke="#2f8f4e" stroke-width="2" stroke-linecap="round"><path d="M100 56q1-4 5-6"/><path d="M76 58q1-3 4-5"/><path d="M124 58q1-3 4-5"/></g>' +
    [[76, 'f1'], [100, 'f2'], [124, 'f3']].map(function (c) {
      var x = c[0];
      return '<rect x="' + (x - 3.2) + '" y="30" width="6.4" height="30" rx="2" fill="#fff"/>' +
        '<path d="M' + (x - 3.2) + ' 36l6.4-3.2v5l-6.4 3.2zM' + (x - 3.2) + ' 46l6.4-3.2v5l-6.4 3.2zM' + (x - 3.2) + ' 56l6.4-3.2v5l-6.4 3.2z" fill="#ff7fb8"/>' +
        '<circle class="bday-halo" cx="' + x + '" cy="22" r="15" fill="url(#bdgHalo)"/>' +
        '<path class="bday-flame ' + c[1] + '" d="M' + x + ' 11c4 5 6 8 6 12a6 6 0 0 1-12 0c0-4 2-7 6-12Z" fill="url(#bdgFlame)"/>' +
        '<g fill="#e6e0f0"><circle class="bday-smoke s1" cx="' + x + '" cy="22" r="3"/><circle class="bday-smoke s2" cx="' + (x + 3) + '" cy="16" r="2.4"/><circle class="bday-smoke s3" cx="' + (x - 3) + '" cy="12" r="2"/></g>';
    }).join('') +
    '</svg>';
  var CROWN = '<svg class="bday-crown" viewBox="0 0 100 74" aria-hidden="true" focusable="false">' +
    '<path d="M8 62 L2 14 L28 36 L50 4 L72 36 L98 14 L92 62Z" fill="url(#bdgCrown)" stroke="#f3a929" stroke-width="2" stroke-linejoin="round"/>' +
    '<rect x="8" y="58" width="84" height="12" rx="5" fill="url(#bdgCrown)" stroke="#f3a929" stroke-width="2"/>' +
    '<circle cx="2" cy="14" r="5" fill="#ff6fae"/><circle cx="50" cy="4" r="5.5" fill="#8fe6ff"/><circle cx="98" cy="14" r="5" fill="#ff6fae"/>' +
    '<circle cx="28" cy="64" r="3.6" fill="#ff6fae"/><circle cx="50" cy="64" r="3.6" fill="#8fe6ff"/><circle cx="72" cy="64" r="3.6" fill="#ff6fae"/></svg>';

  /* ------------------------------------------------------------------ state */
  var wrap, btn, stage, sky, cvFx, cvBack, cvFront, fx, bk, fr, title, cakeBtn, ctl, muteBtn;
  var W = 0, H = 0, DPR = 1, FXD = 1;
  var busy = false, live = false, raf = 0, last = 0, T0 = 0, tnow = 0, closing = false;
  var sched = [], rockets = [], sparks = [], flashes = [], balloons = [], conf = [], glints = [], rings = [], stars = [], bokeh = [], shooters = [];
  var HUE_SETS = { light: [345, 42, 200, 150, 275, 22, 320], dark: [340, 45, 190, 140, 265, 25, 310], pink: [330, 345, 305, 48, 285, 200, 320] };
  var HUES = HUE_SETS.light, SP = {}, nextAuto = 0, nextShoot = 0, nextGlint = 0, lastTrail = 0, lastPX = -99, lastPY = -99;
  function theme() { return document.documentElement.getAttribute('data-theme') || 'light'; }

  /* ------------------------------------------------------------------ sound (Web Audio, all synthesised) */
  var AC = null, MASTER = null, NB = null, muted = store('verdant_bday_mute') === '1';
  function audio() {
    if (AC) return AC;
    try {
      var C = window.AudioContext || window.webkitAudioContext; if (!C) return null;
      AC = new C(); MASTER = AC.createGain(); MASTER.gain.value = muted ? 0 : 0.85;
      var comp = AC.createDynamicsCompressor(); MASTER.connect(comp); comp.connect(AC.destination);
      var len = AC.sampleRate * 1.5, buf = AC.createBuffer(1, len, AC.sampleRate), d = buf.getChannelData(0);
      for (var i = 0; i < len; i++) d[i] = Math.random() * 2 - 1;
      NB = buf;
    } catch (e) { AC = null; }
    return AC;
  }
  function dest(pan) {
    if (pan == null || !AC.createStereoPanner) return MASTER;
    var p = AC.createStereoPanner(); p.pan.value = clamp(pan, -1, 1); p.connect(MASTER); return p;
  }
  function noise(t0, dur, type, f0, f1, q, peak, att, pan) {
    var s = AC.createBufferSource(); s.buffer = NB;
    var f = AC.createBiquadFilter(); f.type = type; f.Q.value = q; f.frequency.setValueAtTime(f0, t0);
    if (f1) f.frequency.exponentialRampToValueAtTime(f1, t0 + dur);
    var g = AC.createGain(); g.gain.setValueAtTime(0.0001, t0);
    g.gain.exponentialRampToValueAtTime(peak, t0 + att); g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
    s.connect(f); f.connect(g); g.connect(dest(pan)); s.start(t0, Math.random() * 0.5); s.stop(t0 + dur + 0.05);
  }
  function tone(t0, type, f0, f1, dur, peak, att, pan) {
    var o = AC.createOscillator(); o.type = type; o.frequency.setValueAtTime(f0, t0);
    if (f1) o.frequency.exponentialRampToValueAtTime(f1, t0 + dur);
    var g = AC.createGain(); g.gain.setValueAtTime(0.0001, t0);
    g.gain.exponentialRampToValueAtTime(peak, t0 + att); g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
    o.connect(g); g.connect(dest(pan)); o.start(t0); o.stop(t0 + dur + 0.05);
  }
  var SFX = {
    pop: function (pan, v) { if (!AC) return; var t = AC.currentTime; noise(t, 0.09, 'bandpass', 2400, 0, 0.8, 0.5 * v, 0.002, pan); tone(t, 'sine', 540, 90, 0.12, 0.4 * v, 0.002, pan); },
    boom: function (pan, v, delay) { if (!AC) return; var t = AC.currentTime + (delay || 0); tone(t, 'sine', 118, 38, 0.6, 0.5 * v, 0.004, pan); noise(t, 0.55, 'lowpass', 900, 120, 0.7, 0.3 * v, 0.004, pan); noise(t + 0.02, 0.25, 'highpass', 3000, 0, 0.5, 0.06 * v, 0.004, pan); },
    whoosh: function (pan) { if (!AC) return; var t = AC.currentTime; noise(t, 0.85, 'bandpass', 420, 2800, 1.4, 0.16, 0.3, pan); },
    charge: function (dur) { if (!AC) return; var t = AC.currentTime; tone(t, 'sawtooth', 140, 900, dur, 0.1, dur * 0.8, 0); tone(t, 'triangle', 280, 1800, dur, 0.07, dur * 0.8, 0); },
    tada: function () { if (!AC) return; var t = AC.currentTime; [523.25, 659.25, 783.99, 1046.5, 1318.5].forEach(function (f, i) { tone(t + i * 0.055, 'triangle', f, 0, 1.1, 0.13, 0.008, 0); tone(t + i * 0.055, 'sine', f * 2, 0, 0.8, 0.05, 0.008, 0); }); },
    chimes: function () { if (!AC) return; var t = AC.currentTime; [880, 1108.7, 1318.5, 1760, 2093].forEach(function (f, i) { tone(t + i * 0.09, 'sine', f, 0, 1.2, 0.09, 0.006, (i - 2) * 0.25); }); },
    puff: function () { if (!AC) return; var t = AC.currentTime; noise(t, 0.6, 'bandpass', 1400, 300, 0.9, 0.22, 0.04, 0); },
    crackle: function (pan) { if (!AC) return; var t = AC.currentTime; for (var i = 0; i < 5; i++) noise(t + 0.05 + i * rnd(0.04, 0.1), 0.03, 'highpass', 4000, 0, 0.6, 0.07, 0.002, pan); }
  };
  var MELODY = [[392, .75], [392, .25], [440, 1], [392, 1], [523.25, 1], [493.88, 2], [392, .75], [392, .25], [440, 1], [392, 1], [587.33, 1], [523.25, 2],
    [392, .75], [392, .25], [783.99, 1], [659.25, 1], [523.25, 1], [493.88, 1], [440, 1], [698.46, .75], [698.46, .25], [659.25, 1], [523.25, 1], [587.33, 1], [523.25, 2]];
  function musicBox(delay) {
    if (!AC) return;
    var t = AC.currentTime + delay, beat = 0.42;
    MELODY.forEach(function (n) {
      tone(t, 'sine', n[0], 0, 1.1, 0.16, 0.004, -0.15);
      tone(t, 'sine', n[0] * 2, 0, 0.55, 0.06, 0.004, 0.15);
      tone(t, 'sine', n[0] * 3, 0, 0.3, 0.025, 0.004, 0);
      t += n[1] * beat;
    });
  }
  function setMuted(m) {
    muted = m; store('verdant_bday_mute', m ? '1' : '0');
    if (MASTER) MASTER.gain.setTargetAtTime(m ? 0 : 0.85, AC.currentTime, 0.04);
    if (muteBtn) { muteBtn.classList.toggle('muted', m); muteBtn.setAttribute('aria-pressed', m ? 'true' : 'false'); muteBtn.setAttribute('aria-label', m ? 'Turn the sound on' : 'Turn the sound off'); }
  }

  /* ------------------------------------------------------------------ glow sprites (so thousands of sparks stay cheap) */
  function sprite(h, s, l) {
    h = Math.round(h / 6) * 6 % 360; if (h < 0) h += 360;
    var k = h + '_' + s + '_' + l; if (SP[k]) return SP[k];
    var c = document.createElement('canvas'); c.width = c.height = 48; var x = c.getContext('2d');
    var g = x.createRadialGradient(24, 24, 0, 24, 24, 24);
    g.addColorStop(0, 'rgba(255,255,255,1)'); g.addColorStop(0.16, 'hsla(' + h + ',' + s + '%,' + Math.min(96, l + 22) + '%,.95)');
    g.addColorStop(0.42, 'hsla(' + h + ',' + s + '%,' + l + '%,.42)'); g.addColorStop(1, 'hsla(' + h + ',' + s + '%,' + l + '%,0)');
    x.fillStyle = g; x.fillRect(0, 0, 48, 48);
    return (SP[k] = c);
  }
  var WHITE_GLOW = null;
  function glowSprite() { return WHITE_GLOW || (WHITE_GLOW = sprite(45, 100, 80)); }

  /* ------------------------------------------------------------------ fireworks */
  var MAXS = 2600;
  function spark(x, y, vx, vy, life, h, o) {
    if (sparks.length > MAXS) return;
    o = o || {};
    sparks.push({ x: x, y: y, vx: vx, vy: vy, l: life, L: life, d: o.d || 0.985, g: o.g == null ? 95 : o.g, s: o.s || 9, h: h, sat: o.sat || 100, lum: o.lum || 60, tw: o.tw ? 1 : 0, ph: R() * 6, split: o.split || 0 });
  }
  function explode(x, y, type, h1, h2, silent) {
    var sc = clamp(Math.min(W, H) / 880, 0.7, 1.45), n, i, a, sp, k;
    flashes.push({ x: x, y: y, l: 0.22, L: 0.22, h: h1 });
    if (!silent) { var pan = (x / W - 0.5) * 1.5, dist = 1 - y / H; SFX.boom(pan, 0.5 + 0.5 * dist, 0.02); if (R() < 0.45) SFX.crackle(pan); }
    switch (type) {
      case 'ring': case 'double':
        var rings_ = type === 'double' ? 2 : 1;
        for (k = 0; k < rings_; k++) {
          n = Math.round((k ? 46 : 70) * Q); var tilt = rnd(0, PI), sq = rnd(0.35, 1), S = (k ? 190 : 330) * sc, hh = k ? h2 : h1;
          for (i = 0; i < n; i++) { a = i / n * PI2; var vx = Math.cos(a) * S, vy = Math.sin(a) * S * sq; spark(x, y, vx * Math.cos(tilt) - vy * Math.sin(tilt), vx * Math.sin(tilt) + vy * Math.cos(tilt), rnd(1.5, 1.9), hh + rnd(-6, 6), { d: 0.972, g: 70, tw: 1 }); }
        }
        break;
      case 'heart':
        n = Math.round(96 * Q);
        for (i = 0; i < n; i++) {
          a = i / n * PI2; var hx = 16 * Math.pow(Math.sin(a), 3), hy = -(13 * Math.cos(a) - 5 * Math.cos(2 * a) - 2 * Math.cos(3 * a) - Math.cos(4 * a)), m = 17.5 * sc;
          spark(x, y, hx * m, hy * m, rnd(1.9, 2.3), 340 + rnd(-8, 8), { d: 0.972, g: 80, s: 8, tw: 1 });
        }
        for (i = 0; i < 26 * Q; i++) { a = rnd(0, PI2); sp = rnd(30, 110) * sc; spark(x, y, Math.cos(a) * sp, Math.sin(a) * sp, rnd(1.1, 1.6), 350, { d: 0.96, g: 40, s: 5, lum: 78 }); }
        break;
      case 'star':
        var V = [], v;
        for (i = 0; i < 10; i++) { v = -PI / 2 + i * PI / 5; V.push([Math.cos(v) * (i % 2 ? 0.46 : 1), Math.sin(v) * (i % 2 ? 0.46 : 1)]); }
        for (i = 0; i < 10; i++) {
          var A = V[i], B = V[(i + 1) % 10];
          for (k = 0; k < 9 * Q + 3; k++) { var u = k / (9 * Q + 3); spark(x, y, (A[0] + (B[0] - A[0]) * u) * 330 * sc, (A[1] + (B[1] - A[1]) * u) * 330 * sc, rnd(1.7, 2), 48 + rnd(-6, 6), { d: 0.972, g: 70, lum: 62, tw: 1 }); }
        }
        break;
      case 'willow':
        n = Math.round(78 * Q);
        for (i = 0; i < n; i++) { a = rnd(0, PI2); sp = rnd(90, 300) * sc; spark(x, y, Math.cos(a) * sp, Math.sin(a) * sp, rnd(2.6, 3.6), 40 + rnd(-5, 8), { d: 0.965, g: 150, s: 6, lum: 62, tw: 1 }); }
        break;
      case 'crossette':
        n = Math.round(20 * Q) + 6;
        for (i = 0; i < n; i++) { a = i / n * PI2 + rnd(-.1, .1); sp = rnd(200, 280) * sc; spark(x, y, Math.cos(a) * sp, Math.sin(a) * sp, rnd(0.55, 0.75), h1, { d: 0.96, g: 60, s: 8, split: 1 }); }
        break;
      case 'multi':
        n = Math.round(130 * Q);
        for (i = 0; i < n; i++) { a = rnd(0, PI2); sp = (0.25 + 0.75 * Math.sqrt(R())) * 360 * sc; spark(x, y, Math.cos(a) * sp, Math.sin(a) * sp, rnd(1.4, 2), pick(HUES) + rnd(-10, 10), { d: 0.975, tw: 1 }); }
        break;
      default: /* peony */
        n = Math.round(120 * Q);
        for (i = 0; i < n; i++) {
          a = rnd(0, PI2); sp = (0.3 + 0.7 * Math.sqrt(R())) * 350 * sc; var inner = sp < 210 * sc;
          spark(x, y, Math.cos(a) * sp, Math.sin(a) * sp, rnd(1.3, 1.95), (inner ? h2 : h1) + rnd(-7, 7), { d: 0.975, tw: 1 });
        }
    }
  }
  var TYPES = ['peony', 'peony', 'peony', 'ring', 'ring', 'double', 'heart', 'heart', 'star', 'willow', 'willow', 'crossette', 'multi'];
  function launch(x0, tx, ty, type, delay) {
    var h1 = pick(HUES), h2 = h1 + pick([40, -40, 150, 180]);
    rockets.push({ x0: x0, y0: H + 12, tx: tx, ty: ty, t: -(delay || 0), T: rnd(0.85, 1.25), type: type || pick(TYPES), h1: h1, h2: h2, x: x0, y: H + 12, started: false });
  }
  function randomLaunch(delay, type) {
    var x = rnd(0.08, 0.92) * W;
    launch(x + rnd(-80, 80), x, rnd(0.1, 0.55) * H, type, delay);
  }
  function volley(n, spread) {
    for (var i = 0; i < n; i++) { var x = (n === 1 ? 0.5 : 0.08 + 0.84 * i / (n - 1)) * W; launch(x + rnd(-60, 60), x + rnd(-spread, spread), rnd(0.1, 0.5) * H, null, i * 0.13 + rnd(0, 0.08)); }
  }

  /* ------------------------------------------------------------------ confetti */
  function addConf(x, y, vx, vy, big) {
    var h = pick(HUES) + rnd(-12, 12), shape = R();
    conf.push({ x: x, y: y, vx: vx, vy: vy, rot: rnd(0, PI2), vr: rnd(-9, 9), w: big ? rnd(8, 14) : rnd(6, 11), h: big ? rnd(5, 9) : rnd(3, 6), fl: rnd(0, PI2), vf: rnd(5, 12),
      kind: shape < 0.6 ? 0 : shape < 0.82 ? 1 : 2, col: 'hsl(' + Math.round(h) + ',' + (R() < 0.2 ? 100 : 92) + '%,' + Math.round(rnd(56, 72)) + '%)' });
  }
  function confettiBurst(x, y, n, spd, ang, spread) {
    n = Math.round(n * Q);
    for (var i = 0; i < n; i++) {
      var a = ang == null ? rnd(0, PI2) : ang + rnd(-spread, spread), s = spd * rnd(0.25, 1);
      addConf(x, y, Math.cos(a) * s, Math.sin(a) * s, true);
    }
  }

  /* ------------------------------------------------------------------ balloons */
  function newBalloon(near, yOff, boost) {
    var sc = clamp(Math.min(W, H) / 850, 0.7, 1.35), r = (near ? rnd(36, 56) : rnd(22, 34)) * sc;
    return { near: near, r: r, ry: r * 1.2, x0: rnd(0.04, 0.96) * W, y: H + r * 2.6 + (yOff || 0), vy: -(near ? rnd(70, 125) : rnd(36, 72)), sway: rnd(10, 30) * sc * (REDUCED ? 0.4 : 1),
      boost: boost || 0, ph: rnd(0, PI2), fq: rnd(0.5, 1), h: pick(HUES) + rnd(-8, 8), heart: R() < 0.17, print: R() < 0.34 ? (R() < 0.5 ? 'heart' : 'star') : '', x: 0, tilt: 0 };
  }
  function heartPath(c, s) { c.moveTo(0, s * 0.95); c.bezierCurveTo(-s * 1.7, -s * 0.05, -s * 0.95, -s * 1.25, 0, -s * 0.38); c.bezierCurveTo(s * 0.95, -s * 1.25, s * 1.7, -s * 0.05, 0, s * 0.95); }
  function starPath(c, s) { for (var i = 0; i < 10; i++) { var a = -PI / 2 + i * PI / 5, r = i % 2 ? s * 0.42 : s; if (i) c.lineTo(Math.cos(a) * r, Math.sin(a) * r); else c.moveTo(Math.cos(a) * r, Math.sin(a) * r); } c.closePath(); }
  function drawBalloon(c, b, t) {
    var x = b.x0 + Math.sin(t * b.fq + b.ph) * b.sway; b.x = x; b.tilt = Math.cos(t * b.fq + b.ph) * 0.1;
    var r = b.r, ry = b.ry, h = Math.round(b.h);
    c.save(); c.translate(x, b.y); c.rotate(b.tilt);
    if (!b.near) c.globalAlpha = 0.82;
    var sl = r * 2.7, y0 = ry + r * 0.18;
    c.strokeStyle = 'rgba(255,255,255,.5)'; c.lineWidth = 1.3; c.beginPath(); c.moveTo(0, y0);
    c.bezierCurveTo(Math.sin(t * 1.7 + b.ph) * r * 0.5, y0 + sl * 0.35, -Math.sin(t * 1.3 + b.ph) * r * 0.5, y0 + sl * 0.7, Math.sin(t * 1.1 + b.ph) * r * 0.35, y0 + sl); c.stroke();
    var g = c.createRadialGradient(-r * 0.36, -ry * 0.42, r * 0.05, -r * 0.1, -ry * 0.1, r * 1.7);
    g.addColorStop(0, 'hsl(' + h + ',95%,80%)'); g.addColorStop(0.42, 'hsl(' + h + ',88%,60%)'); g.addColorStop(1, 'hsl(' + h + ',82%,38%)');
    c.fillStyle = g; c.beginPath();
    if (b.heart) { heartPath(c, r * 0.98); }
    else {
      c.moveTo(0, -ry); c.bezierCurveTo(r * 0.98, -ry, r * 1.14, -ry * 0.1, r * 0.8, ry * 0.55); c.bezierCurveTo(r * 0.5, ry * 0.92, r * 0.14, ry * 0.98, 0, ry);
      c.bezierCurveTo(-r * 0.14, ry * 0.98, -r * 0.5, ry * 0.92, -r * 0.8, ry * 0.55); c.bezierCurveTo(-r * 1.14, -ry * 0.1, -r * 0.98, -ry, 0, -ry);
    }
    c.closePath(); c.fill();
    c.fillStyle = 'hsl(' + h + ',80%,40%)'; c.beginPath(); c.moveTo(0, y0 - r * 0.2); c.lineTo(-r * 0.14, y0 + r * 0.02); c.lineTo(r * 0.14, y0 + r * 0.02); c.closePath(); c.fill();
    if (b.print) { c.fillStyle = 'rgba(255,255,255,.55)'; c.beginPath(); c.save(); c.translate(r * 0.08, ry * 0.1); if (b.print === 'heart') heartPath(c, r * 0.3); else starPath(c, r * 0.34); c.restore(); c.fill(); }
    c.fillStyle = 'rgba(255,255,255,.6)'; c.beginPath(); c.ellipse(-r * 0.44, -ry * 0.52, r * 0.15, r * 0.3, -0.5, 0, PI2); c.fill();
    c.fillStyle = 'rgba(255,255,255,.35)'; c.beginPath(); c.arc(-r * 0.2, -ry * 0.8, r * 0.07, 0, PI2); c.fill();
    c.restore();
  }
  function popBalloon(b, silent) {
    b.dead = true;
    var h = Math.round(b.h);
    for (var i = 0; i < 16 * Q + 4; i++) {
      var a = rnd(0, PI2), s = rnd(120, 420);
      conf.push({ x: b.x, y: b.y, vx: Math.cos(a) * s, vy: Math.sin(a) * s, rot: rnd(0, PI2), vr: rnd(-12, 12), w: rnd(7, 13), h: rnd(5, 9), fl: rnd(0, PI2), vf: rnd(6, 14), kind: 0, col: 'hsl(' + h + ',88%,' + Math.round(rnd(52, 68)) + '%)' });
    }
    rings.push({ x: b.x, y: b.y, l: 0.35, L: 0.35, r: b.r, h: h });
    if (!silent) SFX.pop((b.x / W - 0.5) * 1.4, 0.8);
    if (b.near && R() < 0.35) explode(b.x, b.y, pick(['peony', 'ring', 'heart']), h, h + 40, true);
    setTimeout(function () { if (live) balloons.push(newBalloon(b.near, rnd(0, 120))); }, rnd(500, 1400));
  }
  function hitBalloon(px, py) {
    for (var pass = 0; pass < 2; pass++) {
      for (var i = balloons.length - 1; i >= 0; i--) {
        var b = balloons[i]; if (b.dead || b.near !== (pass === 0)) continue;
        var dx = (px - b.x) / (b.r * 1.12), dy = (py - b.y) / (b.ry * 1.08);
        if (dx * dx + dy * dy <= 1) return b;
      }
    }
    return null;
  }

  /* ------------------------------------------------------------------ the show loop */
  function setupCanvases() {
    DPR = Math.min(2, window.devicePixelRatio || 1); FXD = Math.min(1.5, DPR); W = innerWidth; H = innerHeight;
    [[cvFx, fx, FXD], [cvBack, bk, DPR], [cvFront, fr, DPR]].forEach(function (a) { a[0].width = Math.round(W * a[2]); a[0].height = Math.round(H * a[2]); a[1].setTransform(a[2], 0, 0, a[2], 0, 0); });
  }
  var RAYS = null, rayAlpha = 0;
  function makeRays() {
    var S = 768, c = document.createElement('canvas'); c.width = c.height = S; var x = c.getContext('2d');
    x.translate(S / 2, S / 2); x.fillStyle = 'rgba(255,226,150,.17)';
    for (var a = 0; a < 24; a++) { var a0 = a * PI2 / 24, a1 = a0 + PI2 / 24 * 0.3; x.beginPath(); x.moveTo(0, 0); x.arc(0, 0, S, a0, a1); x.closePath(); x.fill(); }
    x.setTransform(1, 0, 0, 1, 0, 0); x.globalCompositeOperation = 'destination-in';
    var g = x.createRadialGradient(S / 2, S / 2, 0, S / 2, S / 2, S / 2); g.addColorStop(0, 'rgba(0,0,0,1)'); g.addColorStop(0.2, 'rgba(0,0,0,.6)'); g.addColorStop(0.75, 'rgba(0,0,0,0)');
    x.fillStyle = g; x.fillRect(0, 0, S, S); return c;
  }
  function seedBackdrop() {
    stars = []; bokeh = []; RAYS = makeRays(); rayAlpha = 0;
    for (var i = 0; i < Math.round(110 * Q); i++) stars.push({ x: R(), y: R() * 0.8, r: rnd(0.5, 1.7), ph: rnd(0, PI2), sp: rnd(0.8, 2.6), h: pick([0, 200, 45, 320]) });
    for (i = 0; i < 12; i++) bokeh.push({ x: R(), y: R(), r: rnd(30, 90), vy: -rnd(4, 12), h: pick(HUES), a: rnd(0.05, 0.12), ph: rnd(0, PI2) });
  }
  function frame(ts) {
    if (!live) return;
    raf = requestAnimationFrame(frame);
    var dt = Math.min(0.05, (ts - last) / 1000); last = ts; if (dt <= 0) return;
    var t = (ts - T0) / 1000; tnow = t;
    while (sched.length && sched[0].t <= t) sched.shift().f();
    if (!closing) autoShow(t, dt);
    var i, p, b, a;

    /* fireworks layer: fade the old frame so sparks leave trails */
    fx.globalCompositeOperation = 'destination-out'; fx.globalAlpha = 1 - Math.exp(-dt * 7.5); fx.fillStyle = '#000'; fx.fillRect(0, 0, W, H);
    fx.globalCompositeOperation = 'lighter'; fx.globalAlpha = 1;
    var wg = glowSprite();
    for (i = rockets.length - 1; i >= 0; i--) {
      p = rockets[i]; p.t += dt; if (p.t < 0) continue;
      if (!p.started) { p.started = true; SFX.whoosh((p.x0 / W - 0.5) * 1.4); }
      var u = Math.min(1, p.t / p.T), e = 1 - (1 - u) * (1 - u);
      p.x = p.x0 + (p.tx - p.x0) * (u * 0.9 + 0.1 * e) + Math.sin(u * 9 + p.x0) * 6 * (1 - u); p.y = p.y0 + (p.ty - p.y0) * e;
      for (var k = 0; k < 2; k++) spark(p.x + rnd(-2, 2), p.y + rnd(0, 6), rnd(-18, 18), rnd(20, 70), rnd(0.35, 0.6), 42, { d: 0.95, g: 40, s: 4.5, lum: 66 });
      fx.drawImage(wg, p.x - 9, p.y - 9, 18, 18);
      if (u >= 1) { explode(p.x, p.y, p.type, p.h1, p.h2); rockets.splice(i, 1); }
    }
    for (i = flashes.length - 1; i >= 0; i--) {
      p = flashes[i]; p.l -= dt; if (p.l <= 0) { flashes.splice(i, 1); continue; }
      var fa = p.l / p.L, fs = 150 + 90 * (1 - fa); fx.globalAlpha = 0.34 * fa; fx.drawImage(sprite(p.h, 100, 62), p.x - fs, p.y - fs, fs * 2, fs * 2);
    }
    for (i = sparks.length - 1; i >= 0; i--) {
      p = sparks[i]; p.l -= dt;
      if (p.l <= 0) {
        if (p.split) { for (var q = 0; q < 5; q++) { var qa = rnd(0, PI2), qs = rnd(70, 150); spark(p.x, p.y, Math.cos(qa) * qs, Math.sin(qa) * qs, rnd(0.5, 0.8), p.h, { d: 0.95, g: 80, s: 5, tw: 1 }); } if (R() < 0.3) SFX.crackle((p.x / W - 0.5) * 1.4); }
        sparks[i] = sparks[sparks.length - 1]; sparks.pop(); continue;
      }
      var kdr = Math.pow(p.d, dt * 60); p.vx *= kdr; p.vy = p.vy * kdr + p.g * dt; p.x += p.vx * dt; p.y += p.vy * dt;
      a = p.l / p.L; a = a > 0.35 ? 1 : a / 0.35; if (p.tw && a < 1) a *= 0.65 + 0.35 * Math.sin(t * 38 + p.ph);
      var sz = p.s * (0.7 + 0.3 * a); fx.globalAlpha = a < 0 ? 0 : a; fx.drawImage(sprite(p.h, p.sat, p.lum), p.x - sz, p.y - sz, sz * 2, sz * 2);
    }
    fx.globalAlpha = 1;

    /* back layer: stars, bokeh, far balloons, shooting stars */
    bk.clearRect(0, 0, W, H); bk.globalCompositeOperation = 'lighter';
    if (RAYS) { rayAlpha = Math.min(1, rayAlpha + dt * 0.5); var RS = Math.max(W, H * 1.5) * 2.5; bk.save(); bk.globalAlpha = rayAlpha; bk.translate(W / 2, H * 0.45); bk.rotate(t * 0.0785); bk.drawImage(RAYS, -RS / 2, -RS / 2, RS, RS); bk.restore(); }
    for (i = 0; i < stars.length; i++) { p = stars[i]; bk.globalAlpha = 0.25 + 0.6 * (0.5 + 0.5 * Math.sin(t * p.sp + p.ph)); bk.fillStyle = 'hsl(' + p.h + ',70%,88%)'; bk.fillRect(p.x * W, p.y * H, p.r, p.r); }
    for (i = 0; i < bokeh.length; i++) {
      p = bokeh[i]; p.y += p.vy * dt / H; if (p.y < -0.15) p.y = 1.15;
      bk.globalAlpha = p.a * (0.7 + 0.3 * Math.sin(t * 0.8 + p.ph)); var bs = p.r; bk.drawImage(sprite(p.h, 90, 62), p.x * W - bs, p.y * H - bs, bs * 2, bs * 2);
    }
    for (i = shooters.length - 1; i >= 0; i--) {
      p = shooters[i]; p.l -= dt; if (p.l <= 0) { shooters.splice(i, 1); continue; }
      p.x += p.vx * dt; p.y += p.vy * dt; var sa = Math.sin(clamp(p.l / p.L, 0, 1) * PI), tl = 160;
      var gr = bk.createLinearGradient(p.x, p.y, p.x - p.vx / 900 * tl, p.y - p.vy / 900 * tl); gr.addColorStop(0, 'rgba(255,255,255,' + sa + ')'); gr.addColorStop(1, 'rgba(255,255,255,0)');
      bk.globalAlpha = 1; bk.strokeStyle = gr; bk.lineWidth = 2; bk.lineCap = 'round'; bk.beginPath(); bk.moveTo(p.x, p.y); bk.lineTo(p.x - p.vx / 900 * tl, p.y - p.vy / 900 * tl); bk.stroke();
    }
    bk.globalCompositeOperation = 'source-over'; bk.globalAlpha = 1;
    for (i = balloons.length - 1; i >= 0; i--) {
      b = balloons[i]; b.y += (b.vy + b.boost) * dt; if (b.boost) b.boost *= Math.pow(0.25, dt); if (b.dead) { balloons.splice(i, 1); continue; }
      if (b.y < -b.ry - b.r * 3) { balloons[i] = newBalloon(b.near, rnd(0, 200)); continue; }
      if (!b.near) drawBalloon(bk, b, t);
    }

    /* front layer: near balloons, confetti, sparkles on the title, pop rings */
    fr.clearRect(0, 0, W, H);
    for (i = 0; i < balloons.length; i++) if (balloons[i].near) drawBalloon(fr, balloons[i], t);
    for (i = conf.length - 1; i >= 0; i--) {
      p = conf[i]; p.vx += -2.2 * p.vx * dt + Math.sin(t * 2 + p.fl) * 40 * dt; p.vy += (430 - 2.3 * p.vy) * dt; p.x += p.vx * dt; p.y += p.vy * dt; p.rot += p.vr * dt; p.fl += p.vf * dt;
      if (p.y > H + 30 || p.x < -40 || p.x > W + 40) { conf[i] = conf[conf.length - 1]; conf.pop(); continue; }
      fr.save(); fr.translate(p.x, p.y); fr.rotate(p.rot); fr.scale(1, Math.cos(p.fl)); fr.fillStyle = p.col;
      if (p.kind === 1) { fr.beginPath(); fr.arc(0, 0, p.h * 0.7, 0, PI2); fr.fill(); } else if (p.kind === 2) fr.fillRect(-p.w, -1.4, p.w * 2, 2.8); else fr.fillRect(-p.w / 2, -p.h / 2, p.w, p.h);
      fr.restore();
    }
    fr.globalCompositeOperation = 'lighter';
    for (i = glints.length - 1; i >= 0; i--) {
      p = glints[i]; p.l -= dt; if (p.l <= 0) { glints.splice(i, 1); continue; }
      var ga = Math.sin((1 - p.l / p.L) * PI), gs = p.s * ga; fr.globalAlpha = ga;
      fr.drawImage(wg, p.x - gs, p.y - gs, gs * 2, gs * 2);
      fr.fillStyle = '#fff'; fr.beginPath(); fr.moveTo(p.x - gs * 1.6, p.y); fr.lineTo(p.x, p.y - gs * 0.16); fr.lineTo(p.x + gs * 1.6, p.y); fr.lineTo(p.x, p.y + gs * 0.16); fr.fill();
      fr.beginPath(); fr.moveTo(p.x, p.y - gs * 1.6); fr.lineTo(p.x + gs * 0.16, p.y); fr.lineTo(p.x, p.y + gs * 1.6); fr.lineTo(p.x - gs * 0.16, p.y); fr.fill();
    }
    for (i = rings.length - 1; i >= 0; i--) {
      p = rings[i]; p.l -= dt; if (p.l <= 0) { rings.splice(i, 1); continue; }
      var ra = p.l / p.L; fr.globalAlpha = ra; fr.strokeStyle = 'hsl(' + p.h + ',100%,78%)'; fr.lineWidth = 3 * ra + 1; fr.beginPath(); fr.arc(p.x, p.y, p.r * (1.1 + (1 - ra) * 1.6), 0, PI2); fr.stroke();
    }
    fr.globalCompositeOperation = 'source-over'; fr.globalAlpha = 1;
  }
  function autoShow(t, dt) {
    var calm = t > 75;
    if (t >= nextAuto) { randomLaunch(0); if (R() < (calm ? 0.1 : 0.3)) randomLaunch(rnd(0.1, 0.3)); nextAuto = t + (calm ? rnd(1.6, 3) : rnd(0.55, 1.25)); }
    if (t >= nextShoot) { var sx = rnd(0.05, 0.6) * W, sy = rnd(0.02, 0.28) * H; shooters.push({ x: sx, y: sy, vx: rnd(700, 950), vy: rnd(250, 420), l: 0.9, L: 0.9 }); nextShoot = t + rnd(6, 11); }
    if (t > 1 && title && t >= nextGlint) {
      var tr = title.getBoundingClientRect(), gl = rnd(0.55, 0.9); glints.push({ x: tr.left + R() * tr.width, y: tr.top + R() * tr.height, l: gl, L: gl, s: rnd(8, 18) * clamp(W / 1200, 0.7, 1.3) }); nextGlint = t + rnd(0.07, 0.2);
    }
    if (t > 0.9) { var rate = (t < 28 ? 70 : 28) * Q; var n = rate * dt + (R() < (rate * dt) % 1 ? 1 : 0); for (var i = 0; i < Math.floor(n); i++) addConf(rnd(-20, W + 20), -14, rnd(-40, 40), rnd(40, 160), false); }
  }

  /* ------------------------------------------------------------------ building the stage */
  function cv(extra) { var c = el('canvas', 'bday-cv'); c.setAttribute('aria-hidden', 'true'); return c; }
  function runHTML(txt, glow, startDelay, step, rot) {
    var h = '', idx = 0;
    txt.split(' ').forEach(function (w, wi) {
      h += (wi ? ' ' : '') + '<span class="bday-w">';
      for (var i = 0; i < w.length; i++, idx++) {
        var ch = w.charAt(i);
        h += glow ? '<span class="bday-g">' + ch + '</span>' :
          '<span class="bday-c" style="--dl:' + (startDelay + idx * step).toFixed(2) + 's;--r:' + Math.round(rnd(-rot, rot)) + 'deg"><span class="bday-b" style="--bd:-' + (idx * 0.31).toFixed(2) + 's">' + ch + '</span></span>';
      }
      h += '</span>';
    });
    return h;
  }
  function lineHTML(cls, txt, d0, step, rot) {
    return '<div class="bday-line ' + cls + '"><span class="bday-run" aria-hidden="true">' + runHTML(txt, true) + '</span><span class="bday-run" data-main>' + runHTML(txt, false, d0, step, rot) + '</span></div>';
  }
  function offsetIn(n, anc) { var x = 0, y = 0; while (n && n !== anc) { x += n.offsetLeft; y += n.offsetTop; n = n.offsetParent; } return [x, y]; }
  function layoutTitle() {
    if (!title) return;
    Array.prototype.forEach.call(title.querySelectorAll('.bday-line'), function (ln) {
      var run = ln.querySelector('[data-main]'); if (!run) return;
      var w = run.offsetWidth;
      Array.prototype.forEach.call(run.querySelectorAll('.bday-b'), function (b) { b.style.setProperty('--bw', w + 'px'); b.style.setProperty('--bx', offsetIn(b, run)[0] + 'px'); });
    });
    var crown = title.querySelector('.bday-crown'), d = title.querySelector('.bday-l2 [data-main] .bday-c');
    if (crown && d) {
      var pos = offsetIn(d, title), fs = parseFloat(getComputedStyle(d).fontSize) || 200, cw = d.offsetWidth * 0.56;
      crown.style.setProperty('--cw', cw + 'px');
      crown.style.setProperty('--cx', (pos[0] - d.offsetWidth * 0.04) + 'px');
      crown.style.setProperty('--cy', (pos[1] + fs * 0.2 - cw * 0.7) + 'px');
    }
  }
  function buildStage() {
    closing = false;
    stage = el('div', 'bday bday-stage'); stage.setAttribute('data-nopink', ''); stage.setAttribute('data-t', theme());
    stage.setAttribute('role', 'dialog'); stage.setAttribute('aria-label', 'Happy birthday');
    sky = el('div', 'bday-sky'); stage.appendChild(sky);
    cvFx = cv(); cvBack = cv(); cvFront = cv();
    fx = cvFx.getContext('2d'); bk = cvBack.getContext('2d'); fr = cvFront.getContext('2d');
    stage.appendChild(cvFx); stage.appendChild(cvBack);
    title = el('div', 'bday-title');
    title.innerHTML = lineHTML('bday-l1', 'Happy Birthday', 0.9, 0.055, 22) + lineHTML('bday-l2', 'You', 1.7, 0.2, 14) +
      '<div class="bday-sub">Gëzuar ditëlindjen <b>✦</b> 12 November</div>' + CROWN;
    stage.appendChild(title); stage.appendChild(cvFront);
    cakeBtn = el('button', 'bday-cakewrap', '<span class="bday-cap">Make a wish ✦ blow out the candles</span>' + CAKE);
    cakeBtn.type = 'button'; cakeBtn.setAttribute('aria-label', 'Make a wish and blow out the candles');
    stage.appendChild(cakeBtn);
    ctl = el('div', 'bday-ctl');
    muteBtn = el('button', 'bday-btn icon', '<svg class="snd-on" viewBox="0 0 24 24"><path d="M11 5 6 9H3v6h3l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/></svg><svg class="snd-off" viewBox="0 0 24 24"><path d="M11 5 6 9H3v6h3l5 4z"/><path d="m16 9 5 6M21 9l-5 6"/></svg>');
    muteBtn.type = 'button';
    var closeBtn = el('button', 'bday-btn txt', '<span>Back to Verdant</span><svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></svg>'); closeBtn.type = 'button'; closeBtn.setAttribute('aria-label', 'Close the celebration');
    ctl.appendChild(muteBtn); ctl.appendChild(closeBtn); stage.appendChild(ctl);
    setMuted(muted);
    document.body.appendChild(stage);
    setupCanvases(); layoutTitle();
    stage.addEventListener('pointerdown', onPointer);
    stage.addEventListener('pointermove', onMove);
    muteBtn.addEventListener('click', function (e) { e.stopPropagation(); setMuted(!muted); });
    closeBtn.addEventListener('click', function (e) { e.stopPropagation(); close(); });
    cakeBtn.addEventListener('click', function (e) { e.stopPropagation(); blow(); });
    cakeBtn.addEventListener('pointerdown', function (e) { e.stopPropagation(); });
    ctl.addEventListener('pointerdown', function (e) { e.stopPropagation(); });
  }
  function onPointer(e) {
    if (!live || closing) return;
    var b = hitBalloon(e.clientX, e.clientY);
    if (b) { popBalloon(b); return; }
    var x = e.clientX, y = e.clientY;
    launch(clamp(x + rnd(-120, 120), 30, W - 30), x, y, null, 0);
    for (var i = 0; i < 8 * Q; i++) { var a = rnd(0, PI2), s = rnd(40, 160); spark(x, y, Math.cos(a) * s, Math.sin(a) * s, rnd(0.3, 0.6), pick(HUES), { d: 0.95, g: 120, s: 5 }); }
  }
  function onMove(e) {
    if (!live || closing) return;
    var b = hitBalloon(e.clientX, e.clientY); stage.style.cursor = b ? 'pointer' : '';
    var dx = e.clientX - lastPX, dy = e.clientY - lastPY;
    if (dx * dx + dy * dy < 100) return; lastPX = e.clientX; lastPY = e.clientY;
    for (var i = 0; i < 2; i++) spark(e.clientX + rnd(-4, 4), e.clientY + rnd(-4, 4), rnd(-30, 30), rnd(-20, 50), rnd(0.4, 0.8), pick([45, 330, 190, 280]), { d: 0.94, g: 90, s: 4.2, tw: 1 });
  }
  function blow() {
    if (!cakeBtn || cakeBtn.classList.contains('out') || closing) return;
    cakeBtn.classList.remove('relit'); cakeBtn.classList.add('out');
    SFX.puff(); setTimeout(SFX.chimes, 350);
    volley(9, 120);
    setTimeout(function () { if (live) volley(6, 200); }, 900);
    var y = H * 0.9;
    confettiBurst(0, y, 130, 1100, -PI / 3, 0.35); confettiBurst(W, y, 130, 1100, -PI * 2 / 3, 0.35);
    setTimeout(function () { if (!live || !cakeBtn) return; cakeBtn.classList.remove('out'); cakeBtn.classList.add('relit'); }, 6200);
  }

  /* ------------------------------------------------------------------ the present: idle, charge, pop */
  function buildGift() {
    var n = 12, sp = '';
    for (var i = 0; i < n; i++) {
      var a = i / n * PI2 + rnd(-0.3, 0.3), rr = rnd(44, 72), s = rnd(7, 15);
      sp += '<i style="--x:' + Math.round(Math.cos(a) * rr * 0.95) + 'px;--y:' + Math.round(Math.sin(a) * rr * 0.9) + 'px;--s:' + s.toFixed(1) + 'px;--d:' + rnd(1.6, 3).toFixed(2) + 's;--dl:-' + rnd(0, 3).toFixed(2) + 's"></i>';
    }
    wrap = el('div', 'bday bday-gift-wrap'); wrap.setAttribute('data-nopink', '');
    wrap.innerHTML = '<span class="bday-hint">Open me ♡</span><button class="bday-gift" type="button" aria-label="A birthday present for you. Click to open it"><span class="bday-aura"></span><span class="bday-sparks">' + sp + '</span>' + giftSVG() + '</button>';
    document.body.appendChild(wrap);
    btn = wrap.querySelector('.bday-gift');
    btn.addEventListener('click', open);
    var box = wrap.querySelector('.bday-box');
    function dots() {
      if (!wrap || wrap.hidden || busy) return;
      var r = btn.getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height * 0.45;
      for (var i = 0; i < 7; i++) {
        var d = el('i', 'bday-dot'); d.style.left = cx - 3 + 'px'; d.style.top = cy - 3 + 'px'; d.style.background = 'hsl(' + pick([330, 45, 190, 280, 150]) + ',95%,66%)'; document.body.appendChild(d);
        var a = rnd(-PI, 0), s = rnd(40, 95);
        var an = d.animate([{ transform: 'translate(0,0) scale(1)', opacity: 1 }, { transform: 'translate(' + Math.cos(a) * s + 'px,' + (Math.sin(a) * s - 10) + 'px) scale(1)', opacity: 1, offset: .55 }, { transform: 'translate(' + Math.cos(a) * s * 1.2 + 'px,' + (Math.sin(a) * s + 50) + 'px) scale(.2)', opacity: 0 }], { duration: rnd(800, 1200), easing: 'cubic-bezier(.2,.7,.4,1)' });
        an.onfinish = (function (n) { return function () { n.remove(); }; })(d);
      }
    }
    if (box && !REDUCED) { var tm = null; var cyc = function () { clearTimeout(tm); tm = setTimeout(dots, 2250); }; box.addEventListener('animationstart', function (e) { if (e.animationName === 'bdayShake') cyc(); }); box.addEventListener('animationiteration', function (e) { if (e.animationName === 'bdayShake') cyc(); }); }
  }
  function open() {
    if (busy) return; busy = true; store('verdant_bday_seen', String(NOW.getFullYear()));
    audio(); if (AC && AC.state === 'suspended') AC.resume();
    HUES = HUE_SETS[theme()] || HUE_SETS.light;
    buildStage();
    var rect = btn.getBoundingClientRect(), cx = rect.left + rect.width / 2, cy = rect.top + rect.height / 2;
    var tx = innerWidth / 2 - cx, ty = innerHeight * 0.47 - cy, S = clamp(innerHeight * 0.44 / 104, 2.2, 4.2);
    wrap.classList.add('charging'); wrap.style.zIndex = 9200;
    sky.style.opacity = 0.55; sky.style.transition = 'opacity 2s ease'; stage.classList.add('pre');
    SFX.charge(2.05);
    var N = 70, kf = [], DUR = REDUCED ? 1200 : 2100;
    for (var i = 0; i <= N; i++) {
      var p = i / N, e = p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2, sc = 1 + (S - 1) * Math.pow(p, 1.8), amp = REDUCED ? 0 : 2 + 16 * Math.pow(p, 1.4), ph = PI2 * (5 * p + 11 * p * p);
      var jx = REDUCED ? 0 : Math.sin(ph * 1.37) * 4 * p, jy = REDUCED ? 0 : Math.cos(ph * 1.11) * 3 * p;
      if (p > 0.88) sc *= 1 + 0.22 * Math.sin((p - 0.88) / 0.12 * PI / 2);
      kf.push({ transform: 'translate(' + (tx * e + jx).toFixed(1) + 'px,' + (ty * e + jy).toFixed(1) + 'px) rotate(' + (Math.sin(ph) * amp).toFixed(2) + 'deg) scale(' + sc.toFixed(3) + ')', offset: p });
    }
    var an = wrap.animate(kf, { duration: DUR, easing: 'linear', fill: 'forwards' });
    an.onfinish = function () { pop(S); };
  }
  function pop(S) {
    var cx = innerWidth / 2, cy = innerHeight * 0.47;
    wrap.style.visibility = 'hidden';
    var pxu = 96 / 120 * S;                                           // pixels per artwork unit at full size
    var lid = el('div', 'bday-pop', lidSVG());
    lid.style.cssText = 'left:' + (cx - 60 * pxu) + 'px;top:' + (cy - 57 * pxu) + 'px;width:' + (120 * pxu) + 'px;height:' + (64 * pxu) + 'px;z-index:6';
    stage.appendChild(lid);
    var dir = R() < 0.5 ? -1 : 1;
    lid.animate([{ transform: 'translate(0,0) rotate(0)', opacity: 1 }, { transform: 'translate(' + dir * 160 + 'px,-' + innerHeight * 0.42 + 'px) rotate(' + dir * 220 + 'deg)', opacity: 1, offset: 0.42, easing: 'cubic-bezier(.4,0,.9,.6)' },
      { transform: 'translate(' + dir * 330 + 'px,' + innerHeight * 0.5 + 'px) rotate(' + dir * 520 + 'deg)', opacity: 0 }], { duration: 1500, easing: 'cubic-bezier(.1,.7,.3,1)', fill: 'forwards' }).onfinish = function () { lid.remove(); };
    var f = el('div', 'bday-pop bday-flash'); f.style.left = cx + 'px'; f.style.top = cy + 'px'; stage.appendChild(f);
    f.animate([{ transform: 'scale(.05)', opacity: 1 }, { transform: 'scale(.7)', opacity: .9, offset: .3 }, { transform: 'scale(1.1)', opacity: 0 }], { duration: 900, easing: 'ease-out', fill: 'forwards' }).onfinish = function () { f.remove(); };
    [['', 0, 1100], ['pink', 120, 1300]].forEach(function (r) {
      var ring = el('div', 'bday-pop bday-ring ' + r[0]); ring.style.left = cx + 'px'; ring.style.top = cy + 'px'; stage.appendChild(ring);
      ring.animate([{ transform: 'scale(.4)', opacity: 1 }, { transform: 'scale(' + Math.max(innerWidth, innerHeight) / 30 + ')', opacity: 0 }], { duration: r[2], delay: r[1], easing: 'cubic-bezier(.1,.7,.2,1)', fill: 'both' }).onfinish = function () { ring.remove(); };
    });
    if (!REDUCED) { var app = document.getElementById('app'); if (app) app.animate([{ transform: 'translate(0,0)' }, { transform: 'translate(-9px,6px)' }, { transform: 'translate(8px,-7px)' }, { transform: 'translate(-6px,-4px)' }, { transform: 'translate(4px,4px)' }, { transform: 'translate(0,0)' }], { duration: 420, easing: 'ease-out' }); }
    sky.style.transition = ''; stage.classList.add('live', 'on'); stage.classList.remove('pre'); sky.style.opacity = '';
    document.title = '🎂 Happy Birthday!'; document.documentElement.style.overflow = 'hidden';
    SFX.pop(0, 1); SFX.boom(0, 1, 0.02); SFX.tada();
    live = true; sched = []; rockets = []; sparks = []; flashes = []; balloons = []; conf = []; glints = []; rings = []; shooters = [];
    seedBackdrop(); layoutTitle();
    confettiBurst(cx, cy, 260, 1500, null, 0);
    explode(cx, cy, 'peony', 45, 330, true);
    nextAuto = 4.2; nextShoot = 3; nextGlint = 1.2;
    var T = function (t, f) { sched.push({ t: t, f: f }); };
    T(0.25, function () { launch(W * 0.5, W * 0.5, H * 0.2, 'heart', 0); launch(W * 0.2, W * 0.22, H * 0.34, 'ring', 0.18); launch(W * 0.8, W * 0.78, H * 0.34, 'peony', 0.32); });
    T(0.9, function () { volley(5, 80); });
    T(0.55, function () { for (var i = 0; i < Math.round(26 * Q); i++) balloons.push(newBalloon(i % 3 === 0, i * rnd(14, 38), -rnd(380, 640))); for (i = 0; i < 8; i++) balloons.push(newBalloon(true, 700 + i * rnd(120, 220))); });
    T(1.1, function () { musicBox(0); });
    for (var g = 6; g < 600; g += 7.5) (function (tt) { T(tt, function () { volley(7, 150); if (R() < 0.5) confettiBurst(R() < 0.5 ? 0 : W, H * 0.92, 70, 1000, R() < 0.5 ? -PI / 3 : -PI * 2 / 3, 0.35); }); })(g);
    title.classList.add('on');
    last = performance.now(); T0 = last; cancelAnimationFrame(raf); raf = requestAnimationFrame(frame);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(layoutTitle);
    document.addEventListener('keydown', onKey);
  }
  function onKey(e) { if (e.key === 'Escape') close(); }
  function close() {
    if (!live || closing) return; closing = true;
    document.removeEventListener('keydown', onKey);
    if (AC && MASTER) { MASTER.gain.cancelScheduledValues(AC.currentTime); MASTER.gain.setTargetAtTime(0, AC.currentTime, 0.15); }
    stage.style.transition = 'opacity .8s ease'; stage.style.opacity = 0; stage.style.pointerEvents = 'none';
    setTimeout(function () {
      live = false; cancelAnimationFrame(raf);
      if (stage) stage.remove(); stage = null; title = null; cakeBtn = null;
      document.title = TITLE0; document.documentElement.style.overflow = '';
      if (AC) { try { AC.close(); } catch (e) { } AC = null; MASTER = null; }
      sched = []; rockets = []; sparks = []; flashes = []; balloons = []; conf = []; glints = []; rings = []; shooters = [];
      wrap.getAnimations().forEach(function (a) { a.cancel(); });
      wrap.classList.remove('charging'); wrap.style.zIndex = ''; wrap.style.visibility = '';
      wrap.style.animation = 'none'; void wrap.offsetWidth; wrap.style.animation = ''; busy = false; closing = false;
    }, 850);
  }

  /* ------------------------------------------------------------------ start */
  var TITLE0 = document.title;
  window.verdantBirthday = {
    open: function () { if (btn) btn.click(); }, close: close, active: function () { return live; },
    balloons: function () { return balloons.filter(function (b) { return !b.dead && b.y > 20 && b.y < H - 20 && b.x > 20 && b.x < W - 20; }).map(function (b) { return { x: b.x, y: b.y, near: b.near }; }); },
    counts: function () { return { balloons: balloons.length, sparks: sparks.length, conf: conf.length, rockets: rockets.length }; }
  };
  var link = el('link'); link.rel = 'stylesheet'; link.href = '/birthday.css';
  var started = false;
  function start() {
    if (started) return; started = true;
    document.body.appendChild(el('div', '', DEFS).firstChild);
    buildGift();
    try { if (document.fonts && document.fonts.load) document.fonts.load('700 64px Pink', 'Happy Birthday You ëë'); } catch (e) { }
    window.addEventListener('resize', function () { if (!stage) return; setupCanvases(); layoutTitle(); });
    window.addEventListener('pagehide', function () { if (AC) { try { AC.close(); } catch (e) { } } });
  }
  link.onload = start; link.onerror = start; document.head.appendChild(link); setTimeout(start, 1500);
})();

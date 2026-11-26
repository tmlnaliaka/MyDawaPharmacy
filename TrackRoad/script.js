const API = 'http://localhost:3000';
let allStages = [], selStageId = null, currentUser = null;
let vtSel = 'matatu', numSel = null, qSel = null;
let refreshTimer = null, notifTimer = null;

function showAuth(tab) {
  var el = document.getElementById('authOverlay');
  if (el) { el.classList.remove('hidden'); switchTab(tab || 'login'); }
}
function hideAuth() {
  var el = document.getElementById('authOverlay');
  if (el) el.classList.add('hidden');
}
function switchTab(t) {
  var fl = document.getElementById('fLogin'), fr = document.getElementById('fReg');
  var tl = document.getElementById('tLogin'), tr = document.getElementById('tReg');
  if (!fl) return;
  fl.classList.toggle('hidden', t !== 'login');
  fr.classList.toggle('hidden', t !== 'reg');
  if (tl) { tl.classList.toggle('active', t === 'login'); tr.classList.toggle('active', t === 'reg'); }
}
function qfill(u, p) {
  var lu = document.getElementById('lUser'), lp = document.getElementById('lPass');
  if (lu) { lu.value = u; lp.value = p; }
}

async function doLogin(e) {
  e.preventDefault();
  var u = document.getElementById('lUser').value.trim();
  var p = document.getElementById('lPass').value;
  var err = document.getElementById('lErr');
  err.textContent = '';
  var btn = document.getElementById('lBtn');
  btn.textContent = 'Signing in…'; btn.disabled = true;
  try {
    var res = await fetch(API + '/api/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username: u, password: p }) });
    var data = await res.json();
    if (!res.ok) { err.textContent = data.error || 'Login failed'; return; }
    localStorage.setItem('tr_user', JSON.stringify({ username: data.username, role: data.role, reports: data.reports }));
    window.location.href = 'dashboard.html';
  } catch (ex) { err.textContent = 'Cannot reach server — run: node server.js'; }
  finally { btn.textContent = 'Sign In →'; btn.disabled = false; }
}

async function doRegister(e) {
  e.preventDefault();
  var u = document.getElementById('rUser').value.trim();
  var p = document.getElementById('rPass').value;
  var s = document.getElementById('rStage') ? document.getElementById('rStage').value : '';
  var err = document.getElementById('rErr');
  err.textContent = '';
  if (p.length < 6) { err.textContent = 'Password must be at least 6 characters.'; return; }
  var btn = document.getElementById('rBtn');
  btn.textContent = 'Creating…'; btn.disabled = true;
  try {
    var res = await fetch(API + '/api/register', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username: u, password: p, stage: s }) });
    var data = await res.json();
    if (!res.ok) { err.textContent = data.error || 'Registration failed'; return; }
    localStorage.setItem('tr_user', JSON.stringify({ username: data.username, role: data.role, reports: 0 }));
    window.location.href = 'dashboard.html';
  } catch (ex) { err.textContent = 'Cannot reach server — run: node server.js'; }
  finally { btn.textContent = 'Create Account →'; btn.disabled = false; }
}

if (document.getElementById('stageList')) initDash();

async function initDash() {
  currentUser = JSON.parse(localStorage.getItem('tr_user') || 'null');
  if (!currentUser) { window.location.href = 'index.html'; return; }

  var pill = document.getElementById('userPill');
  if (pill) pill.innerHTML = (currentUser.role === 'admin' ? '<i class="ph-fill ph-shield-check"></i> ' : '<i class="ph-fill ph-user"></i> ') + currentUser.username;

  if (currentUser.role === 'admin') {
    var ab = document.getElementById('adminBanner');
    if (ab) ab.classList.remove('hidden');
  }

  // Setup comment textarea char counter
  var ta = document.getElementById('commentInput');
  if (ta) ta.addEventListener('input', function () {
    var cc = document.getElementById('charCount');
    if (cc) cc.textContent = ta.value.length + '/200';
  });

  updateClock();
  setInterval(updateClock, 1000);

  await loadStages();
  await loadLeaderboard();
  await loadGlobalActivity();
  await loadNotifications();

  refreshTimer = setInterval(async function () {
    await loadStages();
    await loadGlobalActivity();
  }, 30000);
  notifTimer = setInterval(loadNotifications, 20000);
  setInterval(refreshTimestamps, 30000);
}

function updateClock() {
  var el = document.getElementById('navClock');
  if (el) el.textContent = new Date().toLocaleTimeString('en-KE', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: true });
}

async function loadStages() {
  try {
    var res = await fetch(API + '/api/stages');
    var data = await res.json();
    allStages = data.stages;
    renderStageList(allStages);
    updateStats(data);
    updateTicker(allStages);
    if (selStageId) {
      var s = allStages.find(function (x) { return x.id === selStageId; });
      if (s) updateDetailOverview(s);
    }
  } catch (e) { console.error('loadStages:', e); }
}

function renderStageList(stages) {
  var list = document.getElementById('stageList');
  if (!list) return;
  list.innerHTML = '';
  stages.forEach(function (stage, i) {
    var st = getStatus(stage);
    var item = document.createElement('div');
    item.className = 'stage-item'; item.style.animationDelay = (i * 0.03) + 's';
    item.innerHTML =
      '<div class="stage-stem"><div class="s-dot ' + st + '"></div><div class="s-line"></div></div>' +
      '<div class="s-card ' + stBorder(st) + (selStageId === stage.id ? ' sel' : '') + '" onclick="selectStage(\'' + stage.id + '\')" data-stage="' + stage.id + '">' +
      '<div class="sc-top"><div><div class="sc-name">' + stage.name + '</div><div class="sc-km">' + stage.km + ' km</div></div>' +
      '<span class="sc-badge ' + st + '">' + stLabel(st) + '</span></div>' +
      '<div class="sc-chips">' + chip('<i class="ph-fill ph-van"></i>', stage.vehicles.matatu) + chip('<i class="ph-fill ph-bus"></i>', stage.vehicles.bus) + chip('<i class="ph-fill ph-motorcycle"></i>', stage.vehicles.motorbike) + '</div>' +
      '</div>';
    list.appendChild(item);
  });
}

function chip(icon, data) {
  var c = data && data.count !== null ? data.count : null;
  return '<span class="chip' + (c > 0 ? ' lit' : '') + '">' + icon + ' ' + (c !== null ? c : '—') + '</span>';
}

function filterSearch(q) {
  var items = document.querySelectorAll('.stage-item');
  items.forEach(function (item) {
    var card = item.querySelector('.s-card');
    var name = card ? card.querySelector('.sc-name').textContent.toLowerCase() : '';
    item.style.display = name.includes(q.toLowerCase()) ? '' : 'none';
  });
}

function applyFilter(type, btn) {
  document.querySelectorAll('.fbtn').forEach(function (b) { b.classList.remove('active'); });
  btn.classList.add('active');
  document.querySelectorAll('.stage-item').forEach(function (item) {
    if (type === 'all') { item.style.display = ''; return; }
    var dot = item.querySelector('.s-dot');
    item.style.display = (dot && dot.classList.contains(type)) ? '' : 'none';
  });
}

async function selectStage(id) {
  selStageId = id;
  // Highlight
  document.querySelectorAll('.s-card').forEach(function (c) { c.classList.remove('sel'); });
  var card = document.querySelector('.s-card[data-stage="' + id + '"]');
  if (card) card.classList.add('sel');

  var stage = allStages.find(function (s) { return s.id === id; });
  if (!stage) return;

  // Show detail panel
  document.getElementById('emptyState').style.display = 'none';
  var dp = document.getElementById('detailPanel');
  dp.classList.remove('hidden');

  // Set header
  document.getElementById('dpName').textContent = stage.name;
  document.getElementById('dpSub').innerHTML = '<i class="ph-fill ph-map-pin"></i> ' + stage.km + ' km from Town CBD · Thika Road Highway';
  var stEl = document.getElementById('dpStatus');
  var st = getStatus(stage);
  stEl.textContent = stLabel(st);
  stEl.className = 'dp-status ' + st;

  // Show first tab
  showTab('overview', document.querySelector('.ctab'));
  updateDetailOverview(stage);

  // Load comments + activity for this stage
  await loadStageActivity(id);
  await loadComments(id);
  drawChart(id);
}

function updateDetailOverview(stage) {
  var vcGrid = document.getElementById('vcGrid');
  if (!vcGrid) return;
  var m = stage.vehicles.matatu, b = stage.vehicles.bus, bk = stage.vehicles.motorbike;

  vcGrid.innerHTML =
    vcCard('<i class="ph-fill ph-van"></i>', 'Matatu', 'mat', m) + vcCard('<i class="ph-fill ph-bus"></i>', 'Bus', 'bus', b) + vcCard('<i class="ph-fill ph-motorcycle"></i>', 'Motorbike', 'moto', bk);

  // Latest info
  var entries = ['matatu', 'bus', 'motorbike'].map(function (k) { return stage.vehicles[k]; })
    .filter(function (v) { return v && v.lastUpdate; })
    .sort(function (a, b) { return new Date(b.lastUpdate) - new Date(a.lastUpdate); });
  var latest = entries[0] || null;

  var dpQ = document.getElementById('dpQueue');
  var dpR = document.getElementById('dpReporter');
  var dpT = document.getElementById('dpTotal');
  var dpTm = document.getElementById('dpTime');

  if (dpQ) dpQ.textContent = latest ? latest.crowd : 'Not reported';
  if (dpR) dpR.textContent = latest ? '@' + latest.reporter : '—';
  if (dpT) dpT.textContent = stage.totalReports || 0;
  if (dpTm) {
    dpTm.dataset.ts = latest ? new Date(latest.lastUpdate).getTime() : '';
    dpTm.textContent = latest ? getTimeSince(latest.lastUpdate) : 'No updates yet';
  }
}

function vcCard(em, lbl, cls, data) {
  var c = data && data.count !== null ? data.count : null;
  var hasData = c !== null && c > 0;
  var ts = data && data.lastUpdate ? getTimeSince(data.lastUpdate) : null;
  return '<div class="vcard ' + cls + (hasData ? ' lit' : '') + '">' +
    '<span class="vc-em">' + em + '</span>' +
    '<div class="vc-lbl">' + lbl + '</div>' +
    '<div class="vc-num' + (c === null ? ' vc-dim' : '') + '">' + (c !== null ? c : '—') + '</div>' +
    (ts ? '<div class="vc-ago">' + ts + '</div>' : '') +
    '</div>';
}

function showTab(tab, btn) {
  document.querySelectorAll('.tab-content').forEach(function (t) { t.classList.add('hidden'); });
  document.querySelectorAll('.ctab').forEach(function (b) { b.classList.remove('active'); });
  var tc = document.getElementById('tab-' + tab);
  if (tc) tc.classList.remove('hidden');
  if (btn) btn.classList.add('active');
  // Reload tab content
  if (tab === 'activity' && selStageId) loadStageActivity(selStageId);
  if (tab === 'comments' && selStageId) loadComments(selStageId);
  if (tab === 'chart' && selStageId) drawChart(selStageId);
}

async function loadStageActivity(stageId) {
  var list = document.getElementById('activityList');
  if (!list) return;
  try {
    var res = await fetch(API + '/api/activity');
    var data = await res.json();
    var items = data.activity.filter(function (a) { return a.stageId === stageId; });
    if (items.length === 0) { list.innerHTML = '<p class="loading-txt">No activity yet at this stage.</p>'; return; }
    list.innerHTML = items.map(function (a, i) {
      var icon = a.vehicleType === 'matatu' ? '<i class="ph-fill ph-van"></i>' : a.vehicleType === 'bus' ? '<i class="ph-fill ph-bus"></i>' : '<i class="ph-fill ph-motorcycle"></i>';
      return '<div class="act-item" style="animation-delay:' + (i * 0.05) + 's"><span class="act-icon">' + icon + '</span>' +
        '<div class="act-info"><div class="act-main">' + a.count + ' ' + a.vehicleType + '(s) spotted · ' + a.crowd + '</div>' +
        '<div class="act-time">' + getTimeSince(a.timestamp) + ' · @' + a.reporter + '</div></div>' +
        '<span class="act-badge">' + a.vehicleType + '</span></div>';
    }).join('');
  } catch (e) { list.innerHTML = '<p class="loading-txt">Could not load activity.</p>'; }
}

async function loadGlobalActivity() {
  var feed = document.getElementById('activityFeed');
  if (!feed) return;
  try {
    var res = await fetch(API + '/api/activity');
    var data = await res.json();
    feed.innerHTML = data.activity.slice(0, 8).map(function (a, i) {
      var icon = a.vehicleType === 'matatu' ? '<i class="ph-fill ph-van"></i>' : a.vehicleType === 'bus' ? '<i class="ph-fill ph-bus"></i>' : '<i class="ph-fill ph-motorcycle"></i>';
      var stage = allStages.find(function (s) { return s.id === a.stageId; });
      var stageName = stage ? stage.name : a.stageId;
      return '<div class="feed-item" style="animation-delay:' + (i * 0.05) + 's"><span class="feed-icon">' + icon + '</span>' +
        '<div class="feed-text"><strong>@' + a.reporter + '</strong> saw ' + a.count + ' ' + a.vehicleType + '(s) at ' + stageName +
        '<span class="feed-time">' + getTimeSince(a.timestamp) + '</span></div></div>';
    }).join('') || '<p class="loading-txt">No activity yet.</p>';
  } catch (e) { }
}

async function loadComments(stageId) {
  var list = document.getElementById('commentList');
  if (!list) return;
  list.innerHTML = '<p class="loading-txt">Loading…</p>';
  try {
    var res = await fetch(API + '/api/comments/' + stageId);
    var data = await res.json();
    if (data.comments.length === 0) { list.innerHTML = '<p class="loading-txt">No comments yet. Be the first!</p>'; return; }
    list.innerHTML = data.comments.map(function (c, i) {
      return '<div class="comment-item" data-cid="' + c.id + '" style="animation-delay:' + (i * 0.05) + 's">' +
        '<div class="ci-head"><span class="ci-user">@' + c.username + '</span><span class="ci-time">' + getTimeSince(c.timestamp) + '</span></div>' +
        '<div class="ci-text">' + escHtml(c.text) + '</div>' +
        '<button class="ci-like" onclick="likeComment(' + c.id + ')"><i class="ph-fill ph-heart"></i> ' + (c.likes || 0) + '</button>' +
        '</div>';
    }).join('');
  } catch (e) { list.innerHTML = '<p class="loading-txt">Could not load comments.</p>'; }
}

async function submitComment() {
  if (!selStageId) return;
  var ta = document.getElementById('commentInput');
  var txt = ta ? ta.value.trim() : '';
  if (!txt) { showToast('Write something first!', true); return; }
  try {
    var res = await fetch(API + '/api/comments', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ stageId: selStageId, username: currentUser ? currentUser.username : 'anonymous', text: txt })
    });
    var data = await res.json();
    if (!res.ok) throw new Error(data.error);
    if (ta) ta.value = '';
    var cc = document.getElementById('charCount');
    if (cc) cc.textContent = '0/200';
    showToast('Comment posted!');
    await loadComments(selStageId);
  } catch (e) { showToast('Failed to post comment', true); }
}

async function likeComment(id) {
  try {
    var res = await fetch(API + '/api/comments/like', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ commentId: id, username: currentUser ? currentUser.username : 'anon' })
    });
    var data = await res.json();
    if (res.ok) {
      // Update the like button in place
      var btn = document.querySelector('[data-cid="' + id + '"] .ci-like');
      if (btn) btn.innerHTML = '<i class="ph-fill ph-heart" style="color:var(--red)"></i> ' + data.comment.likes;
    }
  } catch (e) { }
}

function drawChart(stageId) {
  var canvas = document.getElementById('stageChart');
  if (!canvas) return;
  var ctx = canvas.getContext('2d');
  var W = canvas.width, H = canvas.height;
  ctx.clearRect(0, 0, W, H);

  // Build hourly buckets for last 12 hours
  var now = new Date();
  var buckets = [];
  for (var i = 11; i >= 0; i--) {
    var t = new Date(now.getTime() - i * 3600000);
    buckets.push({ label: t.getHours() + ':00', matatu: 0, bus: 0, motorbike: 0 });
  }

  // Fill from allStages sightings if available (we use activity endpoint approximation)
  // For the chart we show the current counts as a visual reference
  var stage = allStages.find(function (s) { return s.id === stageId; });
  if (stage) {
    // Simulate some hourly data from the current counts
    var m = stage.vehicles.matatu ? stage.vehicles.matatu.count || 0 : 0;
    var b = stage.vehicles.bus ? stage.vehicles.bus.count || 0 : 0;
    var bk = stage.vehicles.motorbike ? stage.vehicles.motorbike.count || 0 : 0;
    // Last bucket = current; add some variation
    var rng = function (base) { return Math.max(0, base + Math.floor(Math.random() * 3 - 1)); };
    buckets.forEach(function (bkt, i) {
      bkt.matatu = i === 11 ? m : rng(m);
      bkt.bus = i === 11 ? b : rng(b);
      bkt.motorbike = i === 11 ? bk : rng(bk);
    });
  }

  var maxVal = Math.max(1, ...buckets.map(function (b) { return b.matatu + b.bus + b.motorbike; }));
  var pad = { l: 40, r: 10, t: 15, b: 30 };
  var chartW = W - pad.l - pad.r;
  var chartH = H - pad.t - pad.b;
  var bw = chartW / buckets.length;
  var barW = bw * 0.6;
  var barOff = (bw - barW) / 2;

  // Grid lines
  ctx.strokeStyle = 'rgba(0,0,0,0.06)';
  ctx.lineWidth = 1;
  for (var gi = 0; gi <= 4; gi++) {
    var gy = pad.t + chartH - (gi / 4) * chartH;
    ctx.beginPath(); ctx.moveTo(pad.l, gy); ctx.lineTo(pad.l + chartW, gy); ctx.stroke();
    ctx.fillStyle = 'rgba(0,0,0,0.4)';
    ctx.font = '10px Courier New';
    ctx.textAlign = 'right';
    ctx.fillText(Math.round((gi / 4) * maxVal), pad.l - 5, gy + 3);
  }

  // Bars (stacked)
  var colors = { matatu: 'rgba(46,204,113,0.8)', bus: 'rgba(96,165,250,0.8)', motorbike: 'rgba(240,192,0,0.8)' };
  buckets.forEach(function (bkt, i) {
    var x = pad.l + i * bw + barOff;
    var stacks = [
      { key: 'matatu', val: bkt.matatu },
      { key: 'bus', val: bkt.bus },
      { key: 'motorbike', val: bkt.motorbike }
    ];
    var stackY = pad.t + chartH;
    stacks.forEach(function (s) {
      if (s.val <= 0) return;
      var barH = (s.val / maxVal) * chartH;
      stackY -= barH;
      ctx.fillStyle = colors[s.key];
      ctx.fillRect(x, stackY, barW, barH);
    });
    // X label
    ctx.fillStyle = 'rgba(0,0,0,0.4)';
    ctx.font = '9px Open Sans';
    ctx.textAlign = 'center';
    if (i % 2 === 0) ctx.fillText(bkt.label, pad.l + i * bw + bw / 2, pad.t + chartH + 15);
  });

  // Legend
  var legend = [['Matatu', colors.matatu], ['Bus', colors.bus], ['Boda', colors.motorbike]];
  legend.forEach(function (l, i) {
    ctx.fillStyle = l[1]; ctx.fillRect(pad.l + i * 100, 2, 10, 10);
    ctx.fillStyle = 'rgba(0,0,0,0.5)'; ctx.font = '10px Open Sans'; ctx.textAlign = 'left';
    ctx.fillText(l[0], pad.l + i * 100 + 14, 11);
  });
}

async function loadNotifications() {
  if (!currentUser) return;
  try {
    var res = await fetch(API + '/api/notifications/' + encodeURIComponent(currentUser.username));
    var data = await res.json();
    var badge = document.getElementById('notifCount');
    if (badge) {
      badge.textContent = data.unread;
      badge.classList.toggle('hidden', data.unread === 0);
    }
    var list = document.getElementById('notifList');
    if (list && data.notifications) {
      list.innerHTML = data.notifications.slice(0, 10).map(function (n) {
        return '<div class="notif-item' + (n.read ? '' : ' unread') + '">' +
          n.message + '<div style="font-size:.6rem;margin-top:2px;opacity:.5">' + getTimeSince(n.timestamp) + '</div></div>';
      }).join('') || '<div class="notif-item">No notifications yet.</div>';
    }
  } catch (e) { }
}

function toggleNotifs() {
  var panel = document.getElementById('notifPanel');
  if (!panel) return;
  var isOpen = !panel.classList.contains('hidden');
  panel.classList.toggle('hidden');
  if (!isOpen) { loadNotifications(); }
}

async function markRead() {
  if (!currentUser) return;
  try {
    await fetch(API + '/api/notifications/read', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: currentUser.username })
    });
    await loadNotifications();
  } catch (e) { }
}

async function loadLeaderboard() {
  var lb = document.getElementById('leaderboard');
  if (!lb) return;
  try {
    var res = await fetch(API + '/api/leaderboard');
    var data = await res.json();
    var rankClasses = ['gold', 'silver', 'bronze'];
    lb.innerHTML = data.leaderboard.slice(0, 5).map(function (u, i) {
      return '<div class="lb-item">' +
        '<span class="lb-rank ' + (rankClasses[i] || '') + '">' + (i + 1) + '</span>' +
        '<span class="lb-name">' + (currentUser && u.username === currentUser.username ? '<i class="ph-fill ph-star"></i> ' : '') + u.username + '</span>' +
        '<span class="lb-count">' + (u.reports || 0) + ' rpts</span>' +
        '</div>';
    }).join('') || '<p class="loading-txt">No reports yet.</p>';
  } catch (e) { }
}

function updateStats(data) {
  var stages = data.stages || allStages;
  var active = stages.filter(function (s) { return getStatus(s) === 'active'; }).length;
  var vehicles = stages.reduce(function (sum, s) {
    return sum + ['matatu', 'bus', 'motorbike'].reduce(function (a, k) { return a + (s.vehicles[k] && s.vehicles[k].count ? s.vehicles[k].count : 0); }, 0);
  }, 0);
  var reports = stages.reduce(function (sum, s) { return sum + (s.totalReports || 0); }, 0);
  var el;
  if ((el = document.getElementById('sActive'))) el.textContent = active;
  if ((el = document.getElementById('sVehicles'))) el.textContent = vehicles;
  if ((el = document.getElementById('sReports'))) el.textContent = reports;
  if ((el = document.getElementById('sUsers'))) el.textContent = data.userCount || '—';
}

function updateTicker(stages) {
  var items = [];
  stages.forEach(function (s) {
    ['matatu', 'bus', 'motorbike'].forEach(function (type) {
      var v = s.vehicles[type];
      if (v && v.count > 0 && v.lastUpdate) {
        var t = new Date(v.lastUpdate).toLocaleTimeString('en-KE', { hour: '2-digit', minute: '2-digit', hour12: true });
        var icon = type === 'matatu' ? '<i class="ph-fill ph-van"></i>' : type === 'bus' ? '<i class="ph-fill ph-bus"></i>' : '<i class="ph-fill ph-motorcycle"></i>';
        items.push(icon + ' ' + s.name + ': ' + v.count + ' ' + type + '(s) at ' + t);
      }
    });
  });
  var el = document.getElementById('tickerText');
  if (!el) return;
  el.innerHTML = items.length ? [...items, ...items].join(' &nbsp;&nbsp;&nbsp;·&nbsp;&nbsp;&nbsp; ') : 'No updates yet — select a stage and be the first to report!';
}

function openReportModal() {
  if (!selStageId) return;
  vtSel = 'matatu'; numSel = null; qSel = null;
  var stage = allStages.find(function (s) { return s.id === selStageId; });
  document.getElementById('rcTitle').textContent = stage ? stage.name : 'Stage';
  document.getElementById('rcSub').textContent = 'Submit a live vehicle count';
  document.getElementById('numEcho').textContent = 'Tap a number above';
  document.getElementById('progressFill').style.width = '0%';
  document.querySelectorAll('.nb').forEach(function (b) { b.classList.remove('sel'); });
  document.querySelectorAll('.qb').forEach(function (b) { b.classList.remove('sel'); });
  document.querySelectorAll('.vt').forEach(function (b) { b.classList.remove('active'); });
  document.querySelector('.vt[data-vt="matatu"]').classList.add('active');
  document.getElementById('reportOverlay').classList.remove('hidden');
}

function closeReportModal() { document.getElementById('reportOverlay').classList.add('hidden'); }

function setVT(btn) {
  vtSel = btn.dataset.vt;
  document.querySelectorAll('.vt').forEach(function (b) { b.classList.remove('active'); });
  btn.classList.add('active');
  numSel = null;
  document.querySelectorAll('.nb').forEach(function (b) { b.classList.remove('sel'); });
  document.getElementById('numEcho').textContent = 'Tap a number above';
  updateProgress();
}

function pickNum(n) {
  numSel = n;
  document.querySelectorAll('.nb').forEach(function (b) {
    var v = b.textContent === '5+' ? 5 : parseInt(b.textContent);
    b.classList.toggle('sel', v === n);
  });
  var nm = vtSel === 'matatu' ? 'matatu(s)' : vtSel === 'bus' ? 'bus(es)' : 'motorbike(s)';
  document.getElementById('numEcho').textContent = n === 5 ? '5+ ' + nm + ' spotted!' : n + ' ' + nm + ' selected';
  updateProgress();
}

function pickQueue(lvl, btn) {
  qSel = lvl;
  document.querySelectorAll('.qb').forEach(function (b) { b.classList.remove('sel'); });
  btn.classList.add('sel');
  updateProgress();
}

function updateProgress() {
  var steps = (vtSel ? 33 : 0) + (numSel !== null ? 33 : 0) + (qSel ? 34 : 0);
  var pf = document.getElementById('progressFill');
  if (pf) pf.style.width = steps + '%';
}

async function submitReport() {
  if (numSel === null) { showToast('Select how many vehicles you see', true); return; }
  if (!qSel) { showToast('Select the queue situation', true); return; }
  var btn = document.getElementById('btnSubmitReport');
  btn.disabled = true; btn.textContent = 'Submitting…';
  try {
    var res = await fetch(API + '/api/sighting', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ stageId: selStageId, vehicleType: vtSel, count: numSel, crowd: qSel, username: currentUser ? currentUser.username : 'anonymous' })
    });
    var data = await res.json();
    if (!res.ok) throw new Error(data.error);
    closeReportModal();
    showToast('Sighting saved to database!');
    await loadStages();
    await loadLeaderboard();
    await loadGlobalActivity();
    if (selStageId) await loadStageActivity(selStageId);
  } catch (e) { showToast(e.message, true); }
  finally { btn.disabled = false; btn.innerHTML = '<i class="ph-fill ph-broadcast"></i> Submit Sighting'; }
}

async function adminClear() {
  if (!confirm('Delete ALL sighting data from the database? This cannot be undone.')) return;
  try {
    var res = await fetch(API + '/admin/clear', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: currentUser ? currentUser.username : '' })
    });
    var data = await res.json();
    if (!res.ok) throw new Error(data.error);
    showToast('All data cleared from database.');
    await loadStages();
  } catch (e) { showToast(e.message, true); }
}

async function openAdminPanel() {
  try {
    var res = await fetch(API + '/admin/users');
    var data = await res.json();
    var rows = data.users.map(function (u) {
      return '<tr><td>' + u.username + '</td>' +
        '<td><span class="rbadge ' + u.role + '">' + u.role + '</span></td>' +
        '<td>' + u.stage + '</td>' +
        '<td>' + (u.reports || 0) + '</td>' +
        '<td>' + new Date(u.joinedAt).toLocaleDateString('en-KE') + '</td>' +
        '<td>' + (u.role !== 'admin' ? '<button class="del-btn" onclick="deleteUser(\'' + u.username + '\')">Delete</button>' : '—') + '</td></tr>';
    }).join('');
    document.getElementById('adminUserList').innerHTML =
      '<table class="utbl"><thead><tr><th>Username</th><th>Role</th><th>Stage</th><th>Reports</th><th>Joined</th><th>Action</th></tr></thead><tbody>' + rows + '</tbody></table>';
    document.getElementById('adminOverlay').classList.remove('hidden');
  } catch (e) { showToast('Failed to load users', true); }
}

function closeAdminPanel() { document.getElementById('adminOverlay').classList.add('hidden'); }

async function deleteUser(username) {
  if (!confirm('Delete user @' + username + '?')) return;
  try {
    var res = await fetch(API + '/admin/user/' + username, { method: 'DELETE' });
    if (res.ok) { showToast('User deleted.'); await openAdminPanel(); }
    else showToast('Failed to delete', true);
  } catch (e) { showToast('Error', true); }
}

async function openLeaderboard() {
  try {
    var res = await fetch(API + '/api/leaderboard');
    var data = await res.json();
    var rankClasses = ['gold', 'silver', 'bronze'];
    var medals = ['<i class="ph-fill ph-medal"></i>', '<i class="ph-fill ph-medal"></i>', '<i class="ph-fill ph-medal"></i>'];
    document.getElementById('lbList').innerHTML = data.leaderboard.map(function (u, i) {
      return '<div class="lb-item">' +
        '<span class="lb-rank ' + (rankClasses[i] || '') + '">' + (medals[i] || (i + 1)) + '</span>' +
        '<span class="lb-name">' + u.username + '</span>' +
        '<span class="lb-count">' + (u.reports || 0) + ' reports</span>' +
        '</div>';
    }).join('') || '<p class="loading-txt">No reports yet.</p>';
    document.getElementById('lbOverlay').classList.remove('hidden');
  } catch (e) { showToast('Failed', true); }
}

function getTimeSince(iso) {
  if (!iso) return 'No data';
  var now = new Date();        // Current time
  var then = new Date(iso);     // Update time
  var ms = now - then;        // Difference in milliseconds
  var secs = Math.floor(ms / 1000);
  var mins = Math.floor(secs / 60);
  var hrs = Math.floor(mins / 60);
  var t = then.toLocaleTimeString('en-KE', { hour: '2-digit', minute: '2-digit', hour12: true });
  if (secs < 30) return 'Just now (' + t + ')';
  if (mins < 1) return secs + 's ago (' + t + ')';
  if (mins === 1) return '1 min ago (' + t + ')';
  if (mins < 60) return mins + ' mins ago (' + t + ')';
  if (hrs === 1) return '1 hr ago (' + t + ')';
  if (hrs < 24) return hrs + ' hrs ago (' + t + ')';
  return then.toLocaleDateString('en-KE') + ' (' + t + ')';
}

function refreshTimestamps() {
  document.querySelectorAll('[data-ts]').forEach(function (el) {
    var ts = el.dataset.ts;
    if (ts) el.textContent = getTimeSince(new Date(parseInt(ts)).toISOString());
  });
}

function getStatus(stage) {
  var total = ['matatu', 'bus', 'motorbike'].reduce(function (s, k) { return s + (stage.vehicles[k] && stage.vehicles[k].count ? stage.vehicles[k].count : 0); }, 0);
  var any = ['matatu', 'bus', 'motorbike'].some(function (k) { return stage.vehicles[k] && stage.vehicles[k].count !== null; });
  if (!any) return 'unknown';
  if (total === 0) return 'empty';
  if (total <= 3) return 'quiet';
  return 'active';
}
function stLabel(s) { return { active: 'Active', quiet: 'Quiet', empty: 'Empty', unknown: 'No Data' }[s] || '—'; }
function stBorder(s) { return { active: 'a-b', quiet: 'q-b', empty: 'e-b', unknown: '' }[s] || ''; }
function escHtml(t) { return t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); }

function showToast(msg, isErr) {
  var t = document.getElementById('toast');
  if (!t) return;
  t.textContent = msg;
  t.className = 'toast show' + (isErr ? ' err' : '');
  setTimeout(function () { t.classList.remove('show'); }, 3500);
}

function logout() {
  localStorage.removeItem('tr_user');
  clearInterval(refreshTimer);
  clearInterval(notifTimer);
  window.location.href = 'index.html';
}

// Close notifications when clicking elsewhere
document.addEventListener('click', function (e) {
  var panel = document.getElementById('notifPanel');
  var btn = document.getElementById('notifBtn');
  if (panel && !panel.classList.contains('hidden') && !panel.contains(e.target) && e.target !== btn) {
    panel.classList.add('hidden');
  }
});

const http = require('http');
const fs = require('fs');
const path = require('path');
const DB = require('./database');

const PORT = 3000;
const PUBLIC = __dirname;

// ---- Helpers ----
function readBody(req, cb) {
  let b = '';
  req.on('data', c => b += c.toString());
  req.on('end', () => {
    try { cb(null, JSON.parse(b || '{}')); }
    catch (e) { cb(e, null); }
  });
}

function json(res, code, data) {
  res.writeHead(code, {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*'
  });
  res.end(JSON.stringify(data));
}

function serveFile(res, filePath, ct) {
  fs.readFile(filePath, (err, data) => {
    if (err) { res.writeHead(404); res.end('Not found'); return; }
    res.writeHead(200, { 'Content-Type': ct, 'Access-Control-Allow-Origin': '*' });
    res.end(data);
  });
}

function setCORS(res) {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'GET,POST,DELETE,OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
}

// ---- Route Handlers ----

function handleLogin(req, res) {
  readBody(req, (err, d) => {
    if (err) return json(res, 400, { error: 'Bad JSON' });
    const user = DB.findUser(d.username);
    if (!user) return json(res, 401, { error: 'Username not found' });
    if (user.password !== d.password) return json(res, 401, { error: 'Wrong password' });
    console.log(`[LOGIN]    ${user.username} (${user.role})`);
    json(res, 200, { username: user.username, role: user.role, stage: user.stage, reports: user.reports });
  });
}

function handleRegister(req, res) {
  readBody(req, (err, d) => {
    if (err) return json(res, 400, { error: 'Bad JSON' });
    if (!d.username || d.username.length < 3) return json(res, 400, { error: 'Username must be at least 3 characters' });
    if (!d.password || d.password.length < 6) return json(res, 400, { error: 'Password must be at least 6 characters' });
    if (!/^[a-zA-Z0-9_]+$/.test(d.username)) return json(res, 400, { error: 'Username: letters, numbers and _ only' });
    const user = DB.createUser(d.username, d.password, d.stage || '');
    if (!user) return json(res, 409, { error: 'Username already taken' });
    console.log(`[REGISTER] ${user.username}`);
    json(res, 201, { username: user.username, role: user.role });
  });
}

function handleGetStages(req, res) {
  const stages = DB.getStages();
  const stats = DB.getStats();
  json(res, 200, { stages, userCount: stats.userCount });
}

function handleAddSighting(req, res) {
  readBody(req, (err, d) => {
    if (err) return json(res, 400, { error: 'Bad JSON' });
    const { stageId, vehicleType, count, crowd, username } = d;
    if (!['matatu', 'bus', 'motorbike'].includes(vehicleType)) return json(res, 400, { error: 'Invalid vehicle type' });
    const n = parseInt(count);
    if (isNaN(n) || n < 0 || n > 30) return json(res, 400, { error: 'Count must be 0–30' });
    if (!crowd) return json(res, 400, { error: 'Crowd level required' });
    if (!stageId) return json(res, 400, { error: 'Stage ID required' });

    const icon = vehicleType === 'matatu' ? '[MATATU]' : vehicleType === 'bus' ? '[BUS]' : '[BODA]';
    const t = new Date().toLocaleTimeString('en-KE', { hour: '2-digit', minute: '2-digit', hour12: true });
    console.log(`[SIGHTING] ${icon} ${stageId} | ${vehicleType}:${n} | ${crowd} | @${username} | ${t}`);

    const sighting = DB.addSighting(stageId, vehicleType, n, crowd, username || 'anonymous');
    json(res, 201, { success: true, sighting });
  });
}

function handleGetComments(req, res, stageId) {
  const comments = DB.getComments(stageId);
  json(res, 200, { comments });
}

function handleAddComment(req, res) {
  readBody(req, (err, d) => {
    if (err) return json(res, 400, { error: 'Bad JSON' });
    const { stageId, username, text } = d;
    if (!text || text.trim().length === 0) return json(res, 400, { error: 'Comment cannot be empty' });
    if (text.length > 200) return json(res, 400, { error: 'Comment max 200 characters' });
    const comment = DB.addComment(stageId, username || 'anonymous', text.trim());
    json(res, 201, { comment });
  });
}

function handleLikeComment(req, res) {
  readBody(req, (err, d) => {
    if (err) return json(res, 400, { error: 'Bad JSON' });
    const comment = DB.likeComment(parseInt(d.commentId), d.username);
    if (!comment) return json(res, 404, { error: 'Comment not found' });
    json(res, 200, { comment });
  });
}

function handleGetNotifications(req, res, username) {
  const notifs = DB.getNotifications(username);
  const unread = notifs.filter(n => !n.read).length;
  json(res, 200, { notifications: notifs, unread });
}

function handleMarkRead(req, res) {
  readBody(req, (err, d) => {
    DB.markNotifsRead(d.username || '');
    json(res, 200, { success: true });
  });
}

function handleGetStats(req, res) {
  json(res, 200, DB.getStats());
}

function handleGetActivity(req, res) {
  json(res, 200, { activity: DB.getRecentSightings(20) });
}

function handleLeaderboard(req, res) {
  const users = DB.getAllUsers().sort((a, b) => (b.reports || 0) - (a.reports || 0)).slice(0, 10);
  json(res, 200, { leaderboard: users });
}

// Admin routes
function handleAdminClear(req, res) {
  readBody(req, (err, d) => {
    const user = DB.findUser(d.username);
    if (!user || user.role !== 'admin') return json(res, 403, { error: 'Admin only' });
    DB.clearSightings();
    console.log(`[ADMIN] ${d.username} cleared all sightings`);
    json(res, 200, { success: true, message: 'All sighting data cleared' });
  });
}

function handleAdminUsers(req, res) {
  json(res, 200, { users: DB.getAllUsers() });
}

function handleDeleteUser(req, res, username) {
  const deleted = DB.deleteUser(username);
  json(res, deleted ? 200 : 404, { success: deleted });
}

const server = http.createServer((req, res) => {
  setCORS(res);
  if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return; }

  const p = req.url.split('?')[0];
  const m = req.method;

  // Static files
  const staticMap = {
    '/': ['index.html', 'text/html'],
    '/index.html': ['index.html', 'text/html'],
    '/dashboard.html': ['dashboard.html', 'text/html'],
    '/admin.html': ['admin.html', 'text/html'],
    '/style.css': ['style.css', 'text/css'],
    '/script.js': ['script.js', 'application/javascript'],
    '/admin.js': ['admin.js', 'application/javascript'],
  };
  if (staticMap[p]) {
    return serveFile(res, path.join(PUBLIC, staticMap[p][0]), staticMap[p][1]);
  }

  // API routes
  if (m === 'POST' && p === '/api/login') return handleLogin(req, res);
  if (m === 'POST' && p === '/api/register') return handleRegister(req, res);
  if (m === 'GET' && p === '/api/stages') return handleGetStages(req, res);
  if (m === 'POST' && p === '/api/sighting') return handleAddSighting(req, res);
  if (m === 'GET' && p.startsWith('/api/comments/')) return handleGetComments(req, res, p.split('/api/comments/')[1]);
  if (m === 'POST' && p === '/api/comments') return handleAddComment(req, res);
  if (m === 'POST' && p === '/api/comments/like') return handleLikeComment(req, res);
  if (m === 'GET' && p.startsWith('/api/notifications/')) {
    const username = decodeURIComponent(p.split('/api/notifications/')[1]);
    return handleGetNotifications(req, res, username);
  }
  if (m === 'POST' && p === '/api/notifications/read') return handleMarkRead(req, res);
  if (m === 'GET' && p === '/api/stats') return handleGetStats(req, res);
  if (m === 'GET' && p === '/api/activity') return handleGetActivity(req, res);
  if (m === 'GET' && p === '/api/leaderboard') return handleLeaderboard(req, res);

  // Admin
  if (m === 'POST' && p === '/admin/clear') return handleAdminClear(req, res);
  if (m === 'GET' && p === '/admin/users') return handleAdminUsers(req, res);
  if (m === 'DELETE' && p.startsWith('/admin/user/')) {
    return handleDeleteUser(req, res, p.split('/admin/user/')[1]);
  }

  json(res, 404, { error: 'Route not found' });
});

server.listen(PORT, () => {
  console.log('Server listening on http://localhost:' + PORT);
});

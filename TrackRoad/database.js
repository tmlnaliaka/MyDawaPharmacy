// ============================================================
//  TrackRoad — database.js
//  Persistent JSON file database (simulates SQLite/MySQL)
//  Reads/writes to database.json — survives server restarts
// ============================================================

const fs = require('fs');
const path = require('path');

const DB_FILE = path.join(__dirname, 'database.json');

// ---- Schema (what the DB looks like) ----
const DEFAULT_DB = {
  users: [
    { id: 1, username: 'admin', password: 'admin123', role: 'admin', stage: 'Roysambu', joinedAt: new Date().toISOString(), reports: 0 },
    { id: 2, username: 'wanjiku', password: 'pass123', role: 'user', stage: 'Githurai 44', joinedAt: new Date().toISOString(), reports: 0 },
    { id: 3, username: 'kamau', password: 'pass123', role: 'user', stage: 'Kasarani', joinedAt: new Date().toISOString(), reports: 0 }
  ],
  stages: [
    { id: 'cbd', name: 'Town CBD (GPO)', km: 0, order: 1 },
    { id: 'pangani', name: 'Pangani Stage', km: 3, order: 2 },
    { id: 'muthaiga', name: 'Muthaiga', km: 5, order: 3 },
    { id: 'roysambu', name: 'Roysambu', km: 9, order: 4 },
    { id: 'mirema', name: 'Mirema', km: 10, order: 5 },
    { id: 'kasarani', name: 'Kasarani', km: 11, order: 6 },
    { id: 'githurai44', name: 'Githurai 44', km: 13, order: 7 },
    { id: 'githurai45', name: 'Githurai 45', km: 14, order: 8 },
    { id: 'kahawawest', name: 'Kahawa West', km: 16, order: 9 },
    { id: 'kahawasukari', name: 'Kahawa Sukari', km: 17, order: 10 },
    { id: 'claycity', name: 'Clay City', km: 19, order: 11 },
    { id: 'ruiru', name: 'Ruiru', km: 26, order: 12 },
    { id: 'juja', name: 'Juja', km: 34, order: 13 },
    { id: 'thika', name: 'Thika Town', km: 45, order: 14 }
  ],
  // sightings: { stageId, vehicleType, count, crowd, reporter, timestamp }
  sightings: [],
  // comments: { id, stageId, username, text, timestamp, likes }
  comments: [],
  // notifications: { id, username, message, read, timestamp }
  notifications: [],
  // upvotes: { username, stageId, vehicleType, timestamp }
  upvotes: [],
  nextId: { user: 4, comment: 1, notif: 1 }
};

// ---- Load DB from file (or create fresh) ----
function load() {
  try {
    if (fs.existsSync(DB_FILE)) {
      const raw = fs.readFileSync(DB_FILE, 'utf8');
      return JSON.parse(raw);
    }
  } catch (e) {
    console.warn('[DB] Could not read database.json, starting fresh:', e.message);
  }
  return JSON.parse(JSON.stringify(DEFAULT_DB));
}

// ---- Save DB to file ----
function save(db) {
  try {
    fs.writeFileSync(DB_FILE, JSON.stringify(db, null, 2), 'utf8');
  } catch (e) {
    console.error('[DB] Save failed:', e.message);
  }
}

// ---- Initialize DB in memory ----
let db = load();

// Seed demo sightings if empty
if (db.sightings.length === 0) {
  const now = new Date();
  const ago = (n) => new Date(now.getTime() - n * 60000).toISOString();

  const demos = [
    { stageId: 'cbd', vehicleType: 'matatu', count: 4, crowd: 'Long 😤', reporter: 'kamau', timestamp: ago(3) },
    { stageId: 'cbd', vehicleType: 'bus', count: 2, crowd: 'Long 😤', reporter: 'kamau', timestamp: ago(5) },
    { stageId: 'pangani', vehicleType: 'matatu', count: 3, crowd: 'Moderate 😐', reporter: 'wanjiku', timestamp: ago(8) },
    { stageId: 'pangani', vehicleType: 'motorbike', count: 6, crowd: 'Short 😊', reporter: 'wanjiku', timestamp: ago(8) },
    { stageId: 'roysambu', vehicleType: 'matatu', count: 5, crowd: 'Short 😊', reporter: 'admin', timestamp: ago(2) },
    { stageId: 'roysambu', vehicleType: 'bus', count: 1, crowd: 'Moderate 😐', reporter: 'admin', timestamp: ago(4) },
    { stageId: 'kasarani', vehicleType: 'matatu', count: 0, crowd: 'Empty', reporter: 'admin', timestamp: ago(22) },
    { stageId: 'githurai44', vehicleType: 'matatu', count: 2, crowd: 'Long 😤', reporter: 'wanjiku', timestamp: ago(14) },
    { stageId: 'githurai44', vehicleType: 'motorbike', count: 4, crowd: 'Short 😊', reporter: 'wanjiku', timestamp: ago(14) },
    { stageId: 'githurai45', vehicleType: 'matatu', count: 3, crowd: 'Moderate 😐', reporter: 'kamau', timestamp: ago(6) },
    { stageId: 'claycity', vehicleType: 'matatu', count: 1, crowd: 'Short 😊', reporter: 'wanjiku', timestamp: ago(18) },
    { stageId: 'thika', vehicleType: 'matatu', count: 4, crowd: 'Moderate 😐', reporter: 'admin', timestamp: ago(11) },
    { stageId: 'thika', vehicleType: 'bus', count: 3, crowd: 'Short 😊', reporter: 'admin', timestamp: ago(11) },
    { stageId: 'thika', vehicleType: 'motorbike', count: 8, crowd: 'Short 😊', reporter: 'kamau', timestamp: ago(9) },
  ];

  db.sightings = demos;
  if (db.comments.length === 0) {
    db.comments = [
      { id: 1, stageId: 'roysambu', username: 'kamau', text: 'Very fast today, got in 5 minutes!', timestamp: ago(5), likes: 3 },
      { id: 2, stageId: 'cbd', username: 'wanjiku', text: 'Long queue, leave early commuters.', timestamp: ago(12), likes: 7 },
      { id: 3, stageId: 'githurai44', username: 'admin', text: 'Route 44 and 45 both running well.', timestamp: ago(20), likes: 2 },
    ];
    db.nextId.comment = 4;
  }
  save(db);
  console.log('[DB] Seeded demo data into database.json');
}

// ============================================================
//  DB QUERY FUNCTIONS (like SQL but using JS arrays)
// ============================================================

const DB = {

  // ---- USERS ----
  findUser(username) {
    db = load();
    return db.users.find(u => u.username.toLowerCase() === (username || '').toLowerCase()) || null;
  },

  createUser(username, password, stage) {
    db = load();
    if (db.users.find(u => u.username.toLowerCase() === username.toLowerCase())) return null;
    const user = { id: db.nextId.user++, username, password, role: 'user', stage: stage || '', joinedAt: new Date().toISOString(), reports: 0 };
    db.users.push(user);
    save(db);
    return user;
  },

  getAllUsers() {
    db = load();
    return db.users.map(u => ({ id: u.id, username: u.username, role: u.role, stage: u.stage, joinedAt: u.joinedAt, reports: u.reports }));
  },

  deleteUser(username) {
    db = load();
    const before = db.users.length;
    db.users = db.users.filter(u => u.username !== username || u.role === 'admin');
    save(db);
    return db.users.length < before;
  },

  incrementUserReports(username) {
    db = load();
    const u = db.users.find(u => u.username === username);
    if (u) { u.reports = (u.reports || 0) + 1; save(db); }
  },

  // ---- STAGES ----
  getStages() {
    db = load();
    // Build stage objects with latest sighting per vehicle type
    return db.stages.sort((a, b) => a.order - b.order).map(stage => {
      const vehicles = {};
      ['matatu', 'bus', 'motorbike'].forEach(type => {
        const latest = db.sightings
          .filter(s => s.stageId === stage.id && s.vehicleType === type)
          .sort((a, b) => new Date(b.timestamp) - new Date(a.timestamp))[0] || null;
        vehicles[type] = latest ? {
          count: latest.count,
          crowd: latest.crowd,
          lastUpdate: latest.timestamp,
          reporter: latest.reporter
        } : { count: null, crowd: null, lastUpdate: null, reporter: null };
      });
      const totalReports = db.sightings.filter(s => s.stageId === stage.id).length;
      return { ...stage, vehicles, totalReports };
    });
  },

  // ---- SIGHTINGS ----
  addSighting(stageId, vehicleType, count, crowd, reporter) {
    db = load();
    const sighting = { stageId, vehicleType, count, crowd, reporter, timestamp: new Date().toISOString() };
    db.sightings.push(sighting);
    save(db);
    this.incrementUserReports(reporter);
    // Create notification for other users
    this.addNotification(null, `📡 ${reporter} spotted ${count} ${vehicleType}(s) at ${stageId}`);
    return sighting;
  },

  getRecentSightings(limit = 20) {
    db = load();
    return db.sightings
      .sort((a, b) => new Date(b.timestamp) - new Date(a.timestamp))
      .slice(0, limit);
  },

  clearSightings() {
    db = load();
    db.sightings = [];
    save(db);
  },

  // ---- COMMENTS ----
  getComments(stageId) {
    db = load();
    return db.comments
      .filter(c => c.stageId === stageId)
      .sort((a, b) => new Date(b.timestamp) - new Date(a.timestamp));
  },

  addComment(stageId, username, text) {
    db = load();
    const comment = { id: db.nextId.comment++, stageId, username, text, timestamp: new Date().toISOString(), likes: 0 };
    db.comments.push(comment);
    save(db);
    return comment;
  },

  likeComment(commentId, username) {
    db = load();
    const c = db.comments.find(c => c.id === commentId);
    if (!c) return null;
    c.likes = (c.likes || 0) + 1;
    save(db);
    return c;
  },

  // ---- NOTIFICATIONS ----
  addNotification(username, message) {
    db = load();
    const notif = { id: db.nextId.notif++, username, message, read: false, timestamp: new Date().toISOString() };
    db.notifications.push(notif);
    if (db.notifications.length > 100) db.notifications = db.notifications.slice(-100);
    save(db);
    return notif;
  },

  getNotifications(username) {
    db = load();
    return db.notifications
      .filter(n => n.username === null || n.username === username)
      .sort((a, b) => new Date(b.timestamp) - new Date(a.timestamp))
      .slice(0, 30);
  },

  markNotifsRead(username) {
    db = load();
    db.notifications.forEach(n => { if (!n.username || n.username === username) n.read = true; });
    save(db);
  },

  // ---- STATS ----
  getStats() {
    db = load();
    const stages = this.getStages();
    const activeStages = stages.filter(s => {
      const total = ['matatu', 'bus', 'motorbike'].reduce((sum, k) => sum + (s.vehicles[k]?.count || 0), 0);
      const any = ['matatu', 'bus', 'motorbike'].some(k => s.vehicles[k]?.count !== null);
      return any && total > 0;
    }).length;
    const totalVehicles = db.sightings.reduce((sum, s) => sum + s.count, 0);
    const todayStart = new Date(); todayStart.setHours(0, 0, 0, 0);
    const todayReports = db.sightings.filter(s => new Date(s.timestamp) >= todayStart).length;
    const topReporter = db.users.sort((a, b) => (b.reports || 0) - (a.reports || 0))[0];
    return { activeStages, totalVehicles, todayReports, userCount: db.users.length, topReporter: topReporter?.username || '—' };
  }
};

module.exports = DB;

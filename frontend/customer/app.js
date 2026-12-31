const API_BASE_URL = "http://127.0.0.1:5000";

const MENU = [
  { label: "Dashboard", icon: "fa-house", href: "dashboard.html", ready: true },
  { label: "My Events", icon: "fa-calendar-days", href: "events.html", ready: true },
  { label: "Find Services", icon: "fa-store", href: "services.html", ready: true },
  { label: "Find Venues", icon: "fa-building-columns", href: "venues.html", ready: true },
  { label: "My Bookings", icon: "fa-clipboard-list", href: "bookings.html", ready: true },
  { label: "Event Tasks", icon: "fa-list-check", href: "tasks.html", ready: true },
  { label: "Event Plans", icon: "fa-pen-ruler", href: "plans.html", ready: true },
  { label: "Budget", icon: "fa-wallet", href: "budget.html", ready: true },
];

const EVENT_TYPES = ["wedding", "engagement", "birthday", "bridal_shower", "baptism", "anniversary", "baby_shower", "housewarming"];

// ---------- Session ----------
function getToken() {
  return localStorage.getItem("occasio_token") || sessionStorage.getItem("occasio_token");
}

function getUser() {
  const raw = localStorage.getItem("occasio_user") || sessionStorage.getItem("occasio_user");
  return raw ? JSON.parse(raw) : null;
}

function clearSession() {
  ["occasio_token", "occasio_user"].forEach((key) => {
    localStorage.removeItem(key);
    sessionStorage.removeItem(key);
  });
}

function goToLogin() {
  window.location.href = "../login.html";
}

function logout() {
  clearSession();
  goToLogin();
}

// Returns the signed-in customer, or sends them to the login page
function requireCustomer() {
  const user = getUser();
  if (!getToken() || !user || user.role !== "customer") {
    goToLogin();
    return null;
  }
  return user;
}

// ---------- API ----------
async function api(path, options = {}) {
  const { method = "GET", body = null } = options;
  const headers = { "Content-Type": "application/json" };
  const token = getToken();
  if (token) headers["Authorization"] = `Bearer ${token}`;

  let response;
  try {
    response = await fetch(API_BASE_URL + path, {
      method,
      headers,
      body: body ? JSON.stringify(body) : null,
    });
  } catch (networkError) {
    throw new Error("Could not reach the server. Is the Python backend running?");
  }

  if (response.status === 401) {
    clearSession();
    goToLogin();
    throw new Error("Your session has expired. Please sign in again.");
  }

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(data.error || "Something went wrong. Please try again.");
    error.status = response.status;
    throw error;
  }
  return data;
}

// ---------- Helpers ----------
function esc(value) {
  const div = document.createElement("div");
  div.textContent = value ?? "";
  return div.innerHTML;
}

function labelize(text) {
  return String(text || "").replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

function formatDate(value) {
  if (!value) return "Date not set";
  return new Date(value + "T00:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

function daysUntil(value) {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  return Math.ceil((new Date(value + "T00:00:00") - today) / 86400000);
}

function money(amount) {
  return "₹" + Number(amount || 0).toLocaleString("en-IN");
}

function showPageError(message) {
  const el = document.getElementById("page-alert");
  if (!el) return;
  el.className = "alert alert-danger";
  el.textContent = message;
}

function hidePageError() {
  const el = document.getElementById("page-alert");
  if (el) el.className = "alert d-none";
}

// ---------- Shared layout (sidebar + top bar) ----------
// Items reached from the avatar menu instead of the sidebar
const ACCOUNT_MENU = [
  { label: "My profile", icon: "fa-user", href: "profile.html" },
  { label: "Complaints", icon: "fa-flag", href: "complaints.html" },
];

function injectNavStyles() {
  if (document.getElementById("nav-style")) return;
  const style = document.createElement("style");
  style.id = "nav-style";
  style.textContent = `
    .avatar-btn { background: none; border: none; padding: 0; margin-right: 10px; }
    .avatar-btn:focus-visible { outline: 2px solid #C9A8AC; border-radius: 50%; }
    .avatar-btn .avatar-circle { cursor: pointer; }
    .account-menu { min-width: 240px; border: 1px solid #C9A8AC; border-radius: 12px; padding: 6px; }
    .account-head { padding: 8px 12px 10px; border-bottom: 1px solid #EDE4DC; margin-bottom: 6px; }
    .account-menu .dropdown-item { border-radius: 8px; padding: 8px 12px; color: #34272A; }
    .account-menu .dropdown-item:hover { background: #EDE4DC; color: #5A333D; }
    .avatar-circle img { width: 100%; height: 100%; border-radius: 50%; object-fit: cover; display: block; }
    .top-name { font-weight: 500; }
    .collapse-btn { display: flex; align-items: center; gap: 10px; width: 100%; margin-top: 12px;
      background: transparent; border: none; color: #E8DDE0; padding: 8px 14px; border-radius: 10px; font-size: 0.9rem; }
    .collapse-btn:hover { background: rgba(255,255,255,0.08); }
    .nav-collapsed .sidebar { width: 84px !important; min-width: 84px !important; flex-basis: 84px !important; }
    .nav-collapsed .nav-label, .nav-collapsed .soon { display: none !important; }
    .nav-collapsed .brand-block img { width: 46px; }
    .nav-collapsed .nav-link-occ { justify-content: center; padding-left: 0; padding-right: 0; }
    .nav-collapsed .nav-link-occ i { margin: 0; }
    .nav-collapsed .collapse-btn, .nav-collapsed .logout-btn { justify-content: center; }
    @media (max-width: 991.98px) {
      .collapse-btn { display: none; }
      .nav-collapsed .sidebar { width: auto !important; min-width: 0 !important; flex-basis: auto !important; }
      .nav-collapsed .nav-label { display: inline !important; }
    }
    @media (max-width: 575.98px) { .top-name { display: none; } }
  `;
  document.head.appendChild(style);
}

function renderLayout(activeHref, user) {
  injectNavStyles();

  const links = MENU.map((item) => {
    if (!item.ready) {
      return `<span class="nav-link-occ disabled" title="${item.label}"><i class="fa-solid ${item.icon}"></i><span class="nav-label">${item.label}</span><span class="soon">Soon</span></span>`;
    }
    const active = item.href === activeHref ? " active" : "";
    return `<a class="nav-link-occ${active}" href="${item.href}" title="${item.label}"><i class="fa-solid ${item.icon}"></i><span class="nav-label">${item.label}</span></a>`;
  }).join("");

  document.getElementById("sidebar").innerHTML = `
    <div class="brand-block">
      <img src="../assets/logo-transparent.png" alt="Occasio logo" onerror="this.src='../assets/logo.jpg'">
      <div class="brand-name nav-label">Occasio</div>
    </div>
    <nav class="side-nav">${links}</nav>
    <button class="collapse-btn" id="collapse-btn" type="button" title="Collapse menu"></button>
    <button class="logout-btn" id="logout-btn" title="Logout"><i class="fa-solid fa-right-from-bracket"></i><span class="nav-label ms-2">Logout</span></button>`;

  document.getElementById("logout-btn").addEventListener("click", logout);

  // Collapse to icons only; the choice is remembered on this computer
  const collapseBtn = document.getElementById("collapse-btn");
  const setCollapsed = (on) => {
    document.body.classList.toggle("nav-collapsed", on);
    localStorage.setItem("occasio_nav_collapsed", on ? "1" : "0");
    collapseBtn.innerHTML = on
      ? `<i class="fa-solid fa-angles-right"></i>`
      : `<i class="fa-solid fa-angles-left"></i><span class="nav-label">Collapse</span>`;
    collapseBtn.title = on ? "Expand menu" : "Collapse menu";
  };
  collapseBtn.addEventListener("click", () => setCollapsed(!document.body.classList.contains("nav-collapsed")));
  setCollapsed(localStorage.getItem("occasio_nav_collapsed") === "1");

  const initials = user.full_name.split(" ").map((p) => p[0]).slice(0, 2).join("").toUpperCase();
  const accountItems = ACCOUNT_MENU.map((item) =>
    `<li><a class="dropdown-item" href="${item.href}"><i class="fa-solid ${item.icon} me-2"></i>${item.label}</a></li>`
  ).join("");

  document.getElementById("topbar").innerHTML = `
    <div class="top-title">${esc(document.title.split("|")[0].trim())}</div>
    <div class="top-user">
      <div class="dropdown">
        <button class="avatar-btn" type="button" data-bs-toggle="dropdown" aria-expanded="false" aria-label="Account menu">
          <span class="avatar-circle">${avatarHtml(user)}</span>
        </button>
        <ul class="dropdown-menu dropdown-menu-end account-menu">
          <li class="account-head">
            <div class="fw-medium">${esc(user.full_name)}</div>
            <div class="small text-muted">${esc(user.email || "")}</div>
            <div class="small text-muted" id="account-location">${esc(user.location || "")}</div>
          </li>
          ${accountItems}
          <li><hr class="dropdown-divider"></li>
          <li><button class="dropdown-item text-danger" id="menu-logout" type="button"><i class="fa-solid fa-right-from-bracket me-2"></i>Logout</button></li>
        </ul>
      </div>
      <span class="top-name">${esc(user.full_name)}</span>
    </div>`;

  document.getElementById("menu-logout").addEventListener("click", logout);
  if (user.profile_photo === undefined) refreshSessionAvatar();
}

// Photo and initials for the avatar
function avatarHtml(user) {
  if (user.profile_photo) {
    return `<img src="${API_BASE_URL}/uploads/${esc(user.profile_photo)}" alt="Profile photo">`;
  }
  return esc(user.full_name.split(" ").map((p) => p[0]).slice(0, 2).join("").toUpperCase());
}

// Loads the photo and location for sessions saved before those fields existed
async function refreshSessionAvatar() {
  try {
    const profile = await api("/api/profile/me");
    const user = getUser() || {};
    const updated = { ...user, full_name: profile.full_name, phone: profile.phone,
      location: profile.location, profile_photo: profile.profile_photo };
    ["localStorage", "sessionStorage"].forEach((where) => {
      if (window[where].getItem("occasio_user")) window[where].setItem("occasio_user", JSON.stringify(updated));
    });
    const circle = document.querySelector(".avatar-btn .avatar-circle");
    if (circle) circle.innerHTML = avatarHtml(updated);
    const loc = document.getElementById("account-location");
    if (loc) loc.textContent = updated.location || "";
  } catch (err) {
    // Keep the initials if the profile can't be loaded
  }
}


// ---------- Notification bell (top bar) ----------
function addNotificationBell() {
  const topUser = document.querySelector("#topbar .top-user");
  if (!topUser) return;

  if (!document.getElementById("bell-style")) {
    const style = document.createElement("style");
    style.id = "bell-style";
    style.textContent = `
      .bell-wrap { position: relative; margin-right: 14px; }
      .bell-btn { position: relative; background: #fff; border: 1px solid #C9A8AC; border-radius: 50%;
        width: 42px; height: 42px; color: #5A333D; display: inline-flex; align-items: center;
        justify-content: center; font-size: 1.05rem; cursor: pointer; }
      .bell-btn:hover { background: #EDE4DC; }
      .bell-badge { position: absolute; top: -4px; right: -4px; background: #d64545; color: #fff;
        border-radius: 999px; font-size: 0.65rem; min-width: 18px; height: 18px; padding: 0 5px;
        display: inline-flex; align-items: center; justify-content: center; font-weight: 600; }
      .bell-menu { width: 320px; border: 1px solid #C9A8AC; border-radius: 12px; overflow: hidden; padding: 0; }
      .bell-head { font-family: Georgia, serif; color: #5A333D; padding: 12px 16px; border-bottom: 1px solid #EDE4DC; }
      .bell-item { padding: 10px 16px; border-bottom: 1px solid #f1e6e4; font-size: 0.88rem; }
      .bell-item.unread { background: #fbf5f4; font-weight: 500; }
      .bell-time { font-size: 0.75rem; color: #6d5c60; margin-top: 2px; }
      .bell-empty { padding: 16px; color: #6d5c60; font-size: 0.9rem; }
      .bell-foot { display: block; text-align: center; padding: 10px; color: #5A333D; font-weight: 600;
        text-decoration: none; background: #FAF6F2; }
      .bell-foot:hover { background: #EDE4DC; }
    `;
    document.head.appendChild(style);
  }

  const bell = document.createElement("div");
  bell.className = "dropdown bell-wrap";
  bell.innerHTML = `
    <button class="bell-btn" id="bell-btn" data-bs-toggle="dropdown" aria-expanded="false" aria-label="Notifications">
      <i class="fa-regular fa-bell"></i>
      <span class="bell-badge d-none" id="bell-badge">0</span>
    </button>
    <div class="dropdown-menu dropdown-menu-end bell-menu p-0">
      <div class="bell-head">Notifications</div>
      <div id="bell-list"><div class="bell-empty">Loading...</div></div>
      <a class="bell-foot" href="notifications.html">View all notifications</a>
    </div>`;

  topUser.insertBefore(bell, topUser.firstElementChild);
  document.getElementById("bell-btn").addEventListener("click", loadBell);
  loadBell();
}

async function loadBell() {
  const list = document.getElementById("bell-list");
  const badge = document.getElementById("bell-badge");
  if (!list || !badge) return;

  try {
    const notes = await api("/api/notifications");
    const unread = notes.filter((n) => !n.is_read).length;

    badge.textContent = unread > 9 ? "9+" : unread;
    badge.classList.toggle("d-none", unread === 0);

    list.innerHTML = notes.length
      ? notes.slice(0, 5).map((n) => `
          <div class="bell-item ${n.is_read ? "" : "unread"}">
            <div>${esc(n.message)}</div>
            <div class="bell-time">${esc(String(n.created_at).slice(0, 16))}</div>
          </div>`).join("")
      : `<div class="bell-empty">No notifications yet.</div>`;
  } catch (err) {
    list.innerHTML = `<div class="bell-empty">Could not load notifications.</div>`;
  }
}
document.addEventListener("DOMContentLoaded", () => {
  if (document.getElementById("topbar") && !document.getElementById("bell-btn")) {
    addNotificationBell();
  }
});
// ---------- Mobile menu (three dots opens the sidebar) ----------
function setupMobileMenu() {
  const topbar = document.getElementById("topbar");
  const sidebar = document.getElementById("sidebar");
  if (!topbar || !sidebar || document.querySelector(".menu-toggle")) return;

  const toggle = document.createElement("button");
  toggle.type = "button";
  toggle.className = "menu-toggle";
  toggle.setAttribute("aria-label", "Open menu");
  toggle.innerHTML = '<i class="fa-solid fa-ellipsis-vertical"></i>';
  topbar.insertBefore(toggle, topbar.firstElementChild);

  const backdrop = document.createElement("div");
  backdrop.className = "nav-backdrop";
  document.body.appendChild(backdrop);

  const closeMenu = () => document.body.classList.remove("nav-open");
  toggle.addEventListener("click", () => document.body.classList.toggle("nav-open"));
  backdrop.addEventListener("click", closeMenu);
  sidebar.addEventListener("click", (e) => {
    if (e.target.closest("a")) closeMenu();
  });
}
document.addEventListener("DOMContentLoaded", setupMobileMenu);

// Organization-only helpers. Loaded after ../customer/app.js.

const ORG_MENU = [
  { label: "Dashboard", icon: "fa-house", href: "dashboard.html", ready: true },
  { label: "Business Profile", icon: "fa-id-card", href: "profile.html", ready: true },
  { label: "Packages", icon: "fa-box-open", href: "packages.html", ready: true },
  { label: "Booking Requests", icon: "fa-inbox", href: "bookings.html", ready: true },
  { label: "Availability", icon: "fa-calendar-check", href: "availability.html", ready: true },
  { label: "Event Plans", icon: "fa-pen-ruler", href: "plans.html", ready: true },
  { label: "Reviews", icon: "fa-star", href: "reviews.html", ready: true },
];

const REQUEST_LABELS = {
  pending: "New request",
  clarification_requested: "Clarification sent",
  accepted: "Accepted",
  quoted: "Quote sent",
  confirmed: "Confirmed",
  rejected: "Declined",
};

function requireOrganization() {
  const user = getUser();
  if (!getToken() || !user || user.role !== "organization") {
    goToLogin();
    return null;
  }
  return user;
}

function requestBadgeClass(status) {
  if (status === "confirmed" || status === "accepted") return "status-confirmed";
  if (status === "rejected") return "status-cancelled";
  if (status === "quoted") return "status-completed";
  return "status-planning";
}

function requestBadge(status) {
  return `<span class="status-badge ${requestBadgeClass(status)}">${esc(REQUEST_LABELS[status] || labelize(status))}</span>`;
}

function renderOrgLayout(activeHref, user) {
  const links = ORG_MENU.map((item) => {
    if (!item.ready) {
      return `<span class="nav-link-occ disabled"><i class="fa-solid ${item.icon}"></i>${item.label}<span class="soon">Soon</span></span>`;
    }
    const active = item.href === activeHref ? " active" : "";
    return `<a class="nav-link-occ${active}" href="${item.href}"><i class="fa-solid ${item.icon}"></i>${item.label}</a>`;
  }).join("");

  document.getElementById("sidebar").innerHTML = `
    <div class="brand-block">
      <img src="../assets/logo-transparent.png" alt="Occasio logo" onerror="this.src='../assets/logo.jpg'">
      <div class="brand-name">Occasio</div>
    </div>
    <nav class="side-nav">${links}</nav>
    <button class="logout-btn" id="logout-btn"><i class="fa-solid fa-right-from-bracket me-2"></i>Logout</button>`;

  document.getElementById("logout-btn").addEventListener("click", logout);

  const initials = user.full_name.split(" ").map((p) => p[0]).slice(0, 2).join("").toUpperCase();
  document.getElementById("topbar").innerHTML = `
    <div class="top-title">${esc(document.title.split("|")[0].trim())}</div>
    <div class="top-user">
      <a class="avatar-circle text-decoration-none" href="account.html" title="View or edit profile" aria-label="View or edit profile">${esc(initials)}</a>
      <span>${esc(user.full_name)}</span>
    </div>`;

  addOrgBell();
}

// ---------- Notification bell (top bar) ----------
function addOrgBell() {
  const topUser = document.querySelector("#topbar .top-user");
  if (!topUser || document.getElementById("bell-btn")) return;

  const style = document.createElement("style");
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

  const wrap = document.createElement("div");
  wrap.className = "dropdown bell-wrap";
  wrap.innerHTML = `
    <button class="bell-btn" id="bell-btn" data-bs-toggle="dropdown" aria-expanded="false" aria-label="Notifications">
      <i class="fa-regular fa-bell"></i>
      <span class="bell-badge d-none" id="bell-badge">0</span>
    </button>
    <div class="dropdown-menu dropdown-menu-end bell-menu">
      <div class="bell-head">Notifications</div>
      <div id="bell-list"><div class="bell-empty">Loading...</div></div>
      <a class="bell-foot" href="notifications.html">View all notifications</a>
    </div>`;

  topUser.insertBefore(wrap, topUser.firstElementChild);
  document.getElementById("bell-btn").addEventListener("click", loadOrgBell);
  loadOrgBell();
}

async function loadOrgBell() {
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

function saveSession(token, user) {
  localStorage.setItem("occasio_token", token);
  localStorage.setItem("occasio_user", JSON.stringify(user));
}

function getToken() {
  return localStorage.getItem("occasio_token");
}

function getUser() {
  const saved = localStorage.getItem("occasio_user");
  return saved ? JSON.parse(saved) : null;
}

function logout() {
  localStorage.removeItem("occasio_token");
  localStorage.removeItem("occasio_user");
  window.location.href = "login.html";
}

// Call this at the top of any protected page
function requireLogin(allowedRoles = []) {
  const user = getUser();
  if (!getToken() || !user) {
    window.location.href = "login.html";
    return null;
  }
  if (allowedRoles.length && !allowedRoles.includes(user.role)) {
    window.location.href = "login.html";
    return null;
  }
  return user;
}
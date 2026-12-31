const loginForm = document.getElementById("login-form");
const alertBox = document.getElementById("alert-box");
const loginBtn = document.getElementById("login-btn");
const spinner = document.getElementById("spinner");
const btnText = document.getElementById("btn-text");

function showAlert(message, type) {
  alertBox.className = `alert alert-${type}`;
  alertBox.textContent = message;
}

function hideAlert() {
  alertBox.className = "alert d-none";
  alertBox.textContent = "";
}

function setLoading(isLoading) {
  loginBtn.disabled = isLoading;
  spinner.classList.toggle("d-none", !isLoading);
  btnText.textContent = isLoading ? "Logging in..." : "Log in";
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  hideAlert();

  const email = document.getElementById("email").value.trim();
  const password = document.getElementById("password").value;

  if (!email || !password) {
    showAlert("Please enter your email and password.", "warning");
    return;
  }

  setLoading(true);
  try {
    const data = await apiRequest("/api/auth/login", {
      method: "POST",
      body: { email: email, password: password },
      auth: false,
    });

    saveSession(data.token, data.user);

    if (data.user.role === "customer") {
      window.location.href = "customer/dashboard.html";
    } else {
      showAlert(`Logged in as ${data.user.role}. This dashboard is coming next.`, "success");
    }
  } catch (error) {
    showAlert(error.message, "danger");
  } finally {
    setLoading(false);
  }
});
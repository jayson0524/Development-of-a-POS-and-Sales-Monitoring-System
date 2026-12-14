document.addEventListener("change", (event) => {
  const toggle = event.target.closest("[data-password-toggle]");
  if (!toggle) {
    return;
  }

  const passwordInput = document.getElementById(
    toggle.getAttribute("data-password-toggle")
  );
  if (passwordInput) {
    passwordInput.type = toggle.checked ? "text" : "password";
  }
});

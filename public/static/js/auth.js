"use strict";

(() => {
  const form = document.querySelector(".auth-form");
  if (!form) return;

  // Repeated submissions on the same page should never swap the panels.
  window.addEventListener("pagereveal", event => {
    const previous = window.navigation?.activation?.from?.url;
    if (event.viewTransition && previous && new URL(previous).pathname === location.pathname) {
      // Skipping deliberately rejects ready with AbortError.
      event.viewTransition.ready.catch(() => {});
      event.viewTransition.skipTransition();
    }
  });

  const password = form.elements.password;
  const confirmation = form.elements.confirm_password;
  const submit = form.querySelector(".auth-submit");
  const caption = submit.querySelector("span");
  const action = caption.textContent;
  const toggles = form.querySelectorAll(".auth-reveal");

  function showPassword(toggle, visible) {
    const field = document.getElementById(toggle.getAttribute("aria-controls"));
    field.type = visible ? "text" : "password";
    toggle.setAttribute("aria-pressed", String(visible));
  }

  toggles.forEach(toggle => {
    toggle.hidden = false;
    toggle.addEventListener("click", () => {
      showPassword(toggle, toggle.getAttribute("aria-pressed") !== "true");
    });
  });

  if (confirmation) {
    const hint = document.getElementById("confirm_password-hint");
    const requirement = document.getElementById("password-hint");
    function checkPasswords() {
      const short = password.value && [...password.value.trim()].length < 10;
      password.setCustomValidity(short ? "Use at least 10 characters, excluding spaces at either end." : "");
      const mismatch = confirmation.value && password.value !== confirmation.value;
      confirmation.setCustomValidity(mismatch ? "Passwords do not match." : "");
      confirmation.setAttribute("aria-invalid", String(Boolean(mismatch)));
      const feedback = mismatch ? "Passwords do not match."
        : confirmation.value && !short ? "Passwords match." : "";
      if (hint.textContent !== feedback) hint.textContent = feedback;
      if (!short || password !== document.activeElement) {
        password.setAttribute("aria-invalid", String(Boolean(short)));
        const message = short ? password.validationMessage : "Use 10 to 128 characters.";
        if (requirement.textContent !== message) requirement.textContent = message;
      }
    }
    for (const field of [password, confirmation]) {
      field.addEventListener("input", checkPasswords);
      field.addEventListener("change", checkPasswords);
      field.addEventListener("blur", checkPasswords);
    }
    window.addEventListener("pageshow", checkPasswords);
  }

  form.addEventListener("submit", event => {
    if (submit.hasAttribute("aria-disabled")) {
      event.preventDefault();
      return;
    }
    if (event.defaultPrevented) return;
    toggles.forEach(toggle => showPassword(toggle, false));
    submit.setAttribute("aria-disabled", "true");
    caption.textContent = confirmation ? "Creating account…" : "Signing in…";
  });

  window.addEventListener("pageshow", () => {
    submit.removeAttribute("aria-disabled");
    caption.textContent = action;
    toggles.forEach(toggle => showPassword(toggle, false));
  });

  // Give server feedback a reading position on a full-page POST or redirect.
  const notice = document.querySelector("main .notice");
  if (notice) {
    notice.tabIndex = -1;
    notice.focus({ preventScroll: true });
  }
})();

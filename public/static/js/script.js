"use strict";

document.addEventListener("submit", (event) => {
  const form = event.target;
  if (form.method !== "post") return;
  const message = form.dataset.confirm ||
    (form.elements.status?.value === "cancelled" ? "Save this event as cancelled?" : "");
  if (message && !window.confirm(message)) event.preventDefault();
});

const role = document.querySelector('select[name="role"]');
const department = document.querySelector("#department");
if (department && role) {
  const update = () => { department.hidden = role.value !== "organizer"; };
  role.addEventListener("change", update);
  update();
}

const siteHeader = document.querySelector(".site-header");
if (siteHeader) {
  const onScroll = () => {
    siteHeader.classList.toggle("is-scrolled", window.scrollY > 8);
  };
  window.addEventListener("scroll", onScroll, { passive: true });
  onScroll();
}

const navToggle = document.querySelector(".nav-toggle");
const mainNav = document.querySelector("#main-nav");
if (navToggle && mainNav) {
  const mobileQuery = window.matchMedia("(max-width: 820px)");
  const setMenuOpen = (open) => {
    navToggle.setAttribute("aria-expanded", String(open));
    mainNav.classList.toggle("is-open", open);
    mainNav.classList.toggle("is-collapsed", !open);
  };
  setMenuOpen(!mobileQuery.matches);
  document.addEventListener("click", event => {
    if (mobileQuery.matches && !mainNav.contains(event.target) && !navToggle.contains(event.target)) setMenuOpen(false);
  });
  navToggle.addEventListener("click", () => {
    setMenuOpen(navToggle.getAttribute("aria-expanded") !== "true");
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && mobileQuery.matches && navToggle.getAttribute("aria-expanded") === "true") {
      setMenuOpen(false);
      navToggle.focus();
    }
  });
  mobileQuery.addEventListener("change", (e) => {
    if (!e.matches) setMenuOpen(true);
  });
}

const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
document.querySelectorAll("[data-count]").forEach((el) => {
  const target = Number(el.dataset.count);
  if (!Number.isFinite(target) || target <= 0 || reducedMotion) {
    el.textContent = Number.isFinite(target) ? target.toLocaleString("en-IN") : el.textContent;
    return;
  }
  const duration = 520;
  const start = performance.now();
  const step = (now) => {
    const progress = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - progress, 3);
    el.textContent = Math.round(target * eased).toLocaleString("en-IN");
    if (progress < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
});

const pulseMore = document.querySelector(".pulse-more");
if (pulseMore) {
  const compact = matchMedia("(max-width: 960px)");
  pulseMore.open = !compact.matches;
  compact.addEventListener("change", e => { pulseMore.open = !e.matches; });
}

"use strict";

function node(tag, text, cls) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}

function setupMonth(card) {
  const today = card.dataset.today;
  const grid = card.querySelector(".month-days");
  const label = card.querySelector(".month-controls strong");
  const list = card.querySelector(".day-events");
  const input = document.querySelector("#event-editor input[name=date]");
  const preview = document.querySelector(".availability");
  const names = options => new Intl.DateTimeFormat("en-IN", { ...options, timeZone: "UTC" });
  const monthName = names({ month: "long", year: "numeric" });
  const dateName = names({ weekday: "short", day: "numeric", month: "short" });
  const iso = date => date.toISOString().slice(0, 10);
  const monthStart = month => new Date(month + "-01T00:00:00Z");
  const makeButton = (text, action) => {
    const button = node("button", text);
    button.type = "button";
    button.addEventListener("click", action);
    return button;
  };
  let selected = input?.value || today;
  let month, pending, days, availabilityKnown;
  const eventsOn = date => days.get(date) || [];

  function availability(date) {
    if (!input || !availabilityKnown || input.value !== date) return;
    const count = eventsOn(date).length;
    preview.hidden = false;
    preview.classList.toggle("busy", count > 0);
    preview.textContent = count ?
      count + " other event" + (count === 1 ? "" : "s") + " on this date. Check times and venues before saving." :
      "No other events scheduled on this date.";
    if (!count) return;
    const choices = node("div");
    for (let i = 1; i <= 31 && choices.childElementCount < 3; i++) {
      for (const offset of [i, -i]) {
        const candidate = new Date(date);
        candidate.setUTCDate(candidate.getUTCDate() + offset);
        const key = iso(candidate);
        if (key < today || !key.startsWith(month) || eventsOn(key).length) continue;
        choices.append(makeButton(dateName.format(candidate), () => {
          input.value = key;
          input.focus();
          show(key.slice(0, 7), key);
        }));
        if (choices.childElementCount === 3) break;
      }
    }
    preview.append(node("div", choices.childElementCount ? "Nearby free dates" : "Check the next month for free dates."), choices);
  }

  function choose(date, setInput = false) {
    selected = date;
    grid.querySelectorAll("button").forEach(b => {
      b.setAttribute("aria-pressed", String(b.dataset.date === date));
    });
    if (setInput && input) input.value = date;
    list.replaceChildren();
    if (!date) return;
    const records = eventsOn(date);
    list.append(node("strong", dateName.format(new Date(date))));
    if (!records.length) list.append(node("p", "No events scheduled."));
    for (const event of records) {
      const link = node("a", event.title);
      link.href = event.url;
      const line = node("div", undefined, "slot");
      const times = event.event_time + (event.end_time ? "–" + event.end_time : " · End unknown");
      line.append(link, node("p", times + " · " + event.location));
      line.append(node("span", event.status, "tag " + event.status));
      if (event.joined) line.append(node("strong", "Registered", "joined"));
      list.append(line);
    }
    availability(date);
  }

  function render() {
    const first = monthStart(month);
    const cursor = new Date(first);
    const cells = document.createDocumentFragment();
    for (let i = 0; i < (first.getUTCDay() + 6) % 7; i++) cells.append(node("span"));
    while (cursor.getUTCMonth() === first.getUTCMonth()) {
      const key = iso(cursor);
      const events = eventsOn(key);
      const mine = events.some(event => event.joined);
      const button = makeButton(cursor.getUTCDate(), () => choose(key, true));
      button.dataset.date = key;
      button.setAttribute("aria-label", dateName.format(cursor) + ", " +
        (events.length ? events.length + (events.length === 1 ? " event" : " events") :
          (availabilityKnown ? "free" : "no events listed")) +
        (mine ? ", registered" : ""));
      if (key === today) button.setAttribute("aria-current", "date");
      if (events.length) button.append(node("span", events.length > 1 ? events.length : "", "day-dot"));
      if (mine) button.classList.add("mine");
      cells.append(button);
      cursor.setUTCDate(cursor.getUTCDate() + 1);
    }
    grid.replaceChildren(cells);
    choose(selected);
  }

  async function show(target, date) {
    if (!/^[1-9][0-9]{3}-(0[1-9]|1[0-2])$/.test(target)) return;
    if (month === target && days) return choose(date);
    pending?.abort();
    const controller = new AbortController();
    pending = controller;
    month = target;
    selected = date;
    days = null;
    label.textContent = monthName.format(monthStart(month));
    grid.replaceChildren();
    list.textContent = "Loading schedule…";
    if (input?.value === date) preview.hidden = true;
    try {
      const response = await fetch(card.dataset.url + "?month=" + month, { signal: controller.signal });
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (controller !== pending) return;
      availabilityKnown = data.availability;
      card.querySelector(".vacant").hidden = !availabilityKnown;
      if (input) {
        input.form.querySelector(".actions button").disabled = !availabilityKnown;
        if (!availabilityKnown) {
          preview.hidden = false;
          preview.textContent = "Availability cannot be verified. Reload before scheduling.";
        }
      }
      days = new Map();
      for (const event of data.events) {
        if (String(event.event_id) === card.dataset.exclude || (input && event.status === "completed")) continue;
        if (!days.has(event.date)) days.set(event.date, []);
        days.get(event.date).push(event);
      }
      render();
    } catch (error) {
      if (controller !== pending) return;
      list.textContent = "Schedule unavailable. ";
      list.append(makeButton("Retry", () => show(month, selected)));
    }
  }

  card.querySelectorAll("[data-step]").forEach(button => button.addEventListener("click", () => {
    const target = monthStart(month);
    target.setUTCMonth(target.getUTCMonth() + Number(button.dataset.step));
    show(iso(target).slice(0, 7), null);
  }));
  card.querySelector(".today-link").addEventListener("click", () => show(today.slice(0, 7), today));
  grid.addEventListener("keydown", e => {
    const offset = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[e.key];
    if (!offset || !e.target.dataset.date) return;
    e.preventDefault();
    const target = new Date(e.target.dataset.date);
    target.setUTCDate(target.getUTCDate() + offset);
    grid.querySelector('[data-date="' + iso(target) + '"]')?.focus();
  });
  input?.addEventListener("change", () => {
    preview.hidden = true;
    if (input.value) show(input.value.slice(0, 7), input.value);
  });
  if (!input && matchMedia("(max-width: 850px)").matches) card.open = false;
  if (card.open) show(selected.slice(0, 7), selected);
  card.addEventListener("toggle", () => {
    if (card.open && !month) show(selected.slice(0, 7), selected);
  });
}

function setupInbox(bell) {
  const trigger = bell.querySelector(".bell-open");
  const badge = bell.querySelector(".badge");
  const panel = bell.querySelector("#inbox");
  const all = panel.querySelector("button");
  const messages = panel.querySelector(".messages");
  const status = panel.querySelector(".inbox-status");
  const icons = { created: "＋", confirmed: "✓", registration: "＋", conflict: "!", updated: "↻", cancelled: "×", reminder: "◷" };
  const delay = 90000;
  let busy = false, last = 0, timer, active = true, previous = "";
  function toggle(open) {
    panel.hidden = !open;
    trigger.setAttribute("aria-expanded", String(open));
  }
  function render(data) {
    badge.hidden = !data.unread;
    badge.textContent = data.unread > 99 ? "99+" : data.unread;
    trigger.setAttribute("aria-label", "Notifications, " + data.unread + " unread");
    all.hidden = !data.unread;
    status.textContent = data.items.length ? "" : "You’re all caught up. No notifications yet.";
    const signature = JSON.stringify(data.items);
    if (signature === previous) return;
    previous = signature;
    messages.replaceChildren();
    for (const item of data.items) {
      const notice = node("div", undefined, "notice-row" + (item.unread ? " unread" : ""));
      const icon = node("span", icons[item.kind] || "•", "notice-icon");
      icon.setAttribute("aria-hidden", "true");
      const text = node("div");
      text.append(node("strong", item.title), node("p", item.message),
        node("small", (item.unread ? "Unread" : "Read") + " · " + item.created_at));
      const actions = node("div", undefined, "notice-actions");
      const link = node("a", "View event");
      link.href = item.url;
      actions.append(link);
      if (item.unread) {
        const read = node("button", "Mark as read", "text-action");
        read.type = "button";
        read.addEventListener("click", () => sync("read", item.id));
        actions.append(read);
      }
      text.append(actions);
      notice.append(icon, text);
      messages.append(notice);
    }
  }
  function schedule() {
    clearTimeout(timer);
    if (active && !document.hidden) timer = setTimeout(() => sync(), Math.max(0, delay - (Date.now() - last)));
  }
  async function sync(action = "sync", id = "") {
    if (!active || document.hidden || busy) return;
    busy = true;
    last = Date.now();
    try {
      const body = new URLSearchParams({ action, id, csrf_token: bell.dataset.token });
      const response = await fetch(bell.dataset.url, { method: "POST", body });
      if (response.status === 503 && response.headers.get("Content-Type")?.includes("application/json")) {
        active = false;
        messages.replaceChildren();
        all.hidden = badge.hidden = true;
        status.textContent = "Notifications are temporarily paused. Reload to try again.";
        return;
      }
      if (response.redirected || [400,403].includes(response.status)) {
        active = false;
        messages.replaceChildren();
        all.hidden = badge.hidden = true;
        status.textContent = "Reload to refresh your session.";
        return;
      }
      if (!response.ok) throw new Error();
      render(await response.json());
      if (action !== "sync") trigger.focus();
    } catch {
      status.textContent = "Couldn’t update notifications. Try again shortly.";
    } finally {
      busy = false;
      schedule();
    }
  }
  trigger.addEventListener("click", () => toggle(panel.hidden));
  bell.addEventListener("focusout", e => {
    if (e.relatedTarget && !bell.contains(e.relatedTarget)) toggle(false);
  });
  all.addEventListener("click", () => sync("all"));
  document.addEventListener("click", e => { if (!bell.contains(e.target)) toggle(false); });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && !panel.hidden) { toggle(false); trigger.focus(); }
  });
  document.addEventListener("visibilitychange", schedule);
  schedule();
}

const planner = document.querySelector(".month-card");
if (planner) setupMonth(planner);
const bell = document.querySelector(".bell");
if (bell) setupInbox(bell);
const countdown = document.querySelector("[data-start]");
if (countdown) {
  function tick() {
    const minutes = Math.ceil((Date.parse(countdown.dataset.start) - Date.now()) / 60000);
    const days = Math.floor(minutes / 1440);
    const hours = Math.floor(minutes % 1440 / 60);
    countdown.textContent = minutes <= 0 ? "Start time reached" :
      "Starts in " + (days ? days + "d " : "") + hours + "h " + minutes % 60 + "m";
    if (minutes > 0) setTimeout(tick, 60000);
  }
  tick();
}

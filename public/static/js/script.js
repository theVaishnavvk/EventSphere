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

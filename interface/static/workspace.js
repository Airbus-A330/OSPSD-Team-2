// Section links switch the visible view without replacing the current forms.
const workspace = document.querySelector(".workspace-shell");
if (workspace) {
  const panels = [...workspace.querySelectorAll(".workspace-panel")];
  const links = [...workspace.querySelectorAll("[data-workspace-link]")];
  function showWorkspaceView(focus = false) {
    const target = document.getElementById(window.location.hash.slice(1));
    const panel = target?.closest(".workspace-panel") ??
      panels.find((item) => item.id === workspace.dataset.defaultView);
    if (!panel || (target && !target.closest(".workspace-panel") && focus)) return;
    for (const item of panels) item.hidden = item !== panel;
    for (const link of links) {
      if (link.hash === `#${panel.id}`) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    }
    if (focus) {
      (target?.id === "message" ? target : panel).focus({ preventScroll: true });
    }
    if (target && target !== panel) target.scrollIntoView({ block: "start" });
    else if (target || focus) window.scrollTo({ top: 0 });
  }
  showWorkspaceView();
  window.addEventListener("hashchange", () => showWorkspaceView(true));
  const starters = workspace.querySelector(".starter-options");
  if (starters) starters.hidden = false;
  for (const button of workspace.querySelectorAll("[data-prompt]")) {
    button.addEventListener("click", () => {
      const composer = document.getElementById("message");
      composer.value = button.dataset.prompt;
      composer.focus();
      composer.setSelectionRange(composer.value.length, composer.value.length);
    });
  }
}

// Optional presentation enhancement; the server converts and validates wall times.
const timeInput = document.getElementById("time-input");
if (timeInput) {
  const zone = document.getElementById("event-timezone");
  if (!zone.value) zone.value = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
  function showTimeFields() {
    for (const fields of document.querySelectorAll("[data-time-fields]")) {
      fields.hidden = fields.dataset.timeFields !== timeInput.value;
    }
  }
  timeInput.addEventListener("change", showTimeFields);
  showTimeFields();
}

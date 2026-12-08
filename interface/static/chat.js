// Keep the server-rendered form functional when JavaScript is unavailable.
document.addEventListener("submit", async (event) => {
  const form = event.target;
  if (!form.matches("[data-chat-form]")) return;
  event.preventDefault();
  if (form.hasAttribute("aria-busy")) return;

  const assistant = form.closest("#assistant");
  const input = form.elements.message;
  const send = form.querySelector("button");
  const status = assistant.querySelector("[data-chat-status]");
  const body = new URLSearchParams(new FormData(form));
  body.set("action", "agent_submit");
  form.setAttribute("aria-busy", "true");
  input.readOnly = true;
  send.disabled = true;
  status.textContent = "Waiting for the assistant…";

  try {
    const response = await fetch(form.getAttribute("action"), {
      method: "POST", body, headers: { "X-Workspace-Chat": "1" },
    });
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    const next = page.getElementById("assistant");
    if (!response.ok || !next) {
      status.textContent = page.querySelector('[role="alert"] p')?.textContent ||
        "Open the workspace again to check your session and request.";
      return;
    }
    assistant.replaceChildren(...next.childNodes);
    const composer = assistant.querySelector("#message");
    if (composer) {
      composer.value = "";
      composer.focus({ preventScroll: true });
    }
    assistant.dispatchEvent(new Event("workspace-updated", { bubbles: true }));
  } catch {
    status.textContent = "The response could not be confirmed. Check the workspace before sending again.";
  } finally {
    form.removeAttribute("aria-busy");
    input.readOnly = false;
    send.disabled = false;
  }
});

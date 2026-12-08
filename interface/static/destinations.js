async function destinationNames(kind, parameters = {}) {
  const query = new URLSearchParams(parameters);
  const response = await fetch(`/workspace/destinations/${kind}?${query}`);
  if (!response.ok) throw new Error("Destination lookup failed");
  return response.json();
}

function showDestinationNames(root) {
  for (const element of root.querySelectorAll("[data-destination][data-revision]")) {
    const label = element.querySelector(".proposal-target") ?? element;
    destinationNames(element.dataset.destination, { revision: element.dataset.revision })
      .then(([item]) => { label.textContent = item.name; })
      .catch(() => {
        // Keep any known name or ID that was originally rendered with this proposal.
        label.title = "The provider could not confirm the current destination name.";
      });
  }
}
showDestinationNames(document);
document.addEventListener("workspace-updated", (event) => showDestinationNames(event.target));

const picker = document.querySelector("[data-trello-picker]");
if (picker) {
  picker.hidden = false;
  const load = picker.querySelector("[data-load-boards]");
  const board = picker.querySelector("[data-boards]");
  const list = picker.elements.target;
  const save = picker.querySelector('[value="target"]');
  const status = picker.querySelector("[data-picker-status]");
  const fields = picker.querySelector("[data-picker-fields]");
  function populate(select, choices, placeholder) {
    select.replaceChildren(new Option(placeholder, ""));
    for (const item of choices) select.add(new Option(item.name, item.id));
    select.disabled = !choices.length;
  }
  let listRequest = 0;
  load.addEventListener("click", async () => {
    ++listRequest;
    load.disabled = true;
    fields.hidden = true;
    save.disabled = true;
    populate(list, [], "Choose a list");
    status.textContent = "Loading boards…";
    try {
      const boards = await destinationNames("boards");
      populate(board, boards, "Choose a board");
      fields.hidden = !boards.length;
      status.textContent = boards.length ? "" : "No open boards found in your connected Trello account.";
    } catch {
      status.textContent = "Could not load boards. Try again or enter a list ID manually.";
    } finally {
      load.disabled = false;
    }
  });
  board.addEventListener("change", async () => {
    const request = ++listRequest;
    save.disabled = true;
    populate(list, [], "Choose a list");
    status.textContent = "";
    if (!board.value) return;
    status.textContent = "Loading lists…";
    try {
      const choices = await destinationNames("lists", { board: board.value });
      if (request !== listRequest) return;
      populate(list, choices, "Choose a list");
      status.textContent = choices.length ? "" : "This board has no open lists.";
    } catch {
      if (request === listRequest) status.textContent = "Could not load lists. Try another board or enter a list ID manually.";
    }
  });
  list.addEventListener("change", () => { save.disabled = !list.value; });
}

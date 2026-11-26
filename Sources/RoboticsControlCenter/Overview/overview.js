(() => {
  function item(tag, text = "", style = "") {
    const node = document.createElement(tag);
    node.textContent = text;
    node.className = style;
    return node;
  }

  function chip({ label, state }) {
    return item("span", label, `hb-chip ${state}`);
  }

  function card(data, send) {
    const box = item("article", "", "hb-card");
    const title = item("div", "", "hb-card-title");
    title.append(item("h2", data.title), chip(data.status));
    box.append(title);
    if (Number.isFinite(data.memoryUsedFraction)) {
      const progress = document.createElement("progress");
      progress.max = 1;
      progress.value = data.memoryUsedFraction;
      progress.setAttribute("aria-label", "Memory used");
      box.append(progress);
    }
    for (const [label, value] of data.rows) {
      const row = item("div", "", "hb-row");
      row.append(item("span", label), item("span", value));
      box.append(row);
    }
    if (data.detail) box.append(item("p", data.detail));
    if (data.actions?.length) {
      const controls = item("div", "", "hb-actions");
      for (const action of data.actions) {
        const button = item("button", action.label);
        button.disabled = Boolean(action.disabled);
        button.addEventListener("click", () => send(action.id));
        controls.append(button);
      }
      box.append(controls);
    }
    return box;
  }

  window.renderDarkstarOverview = (target, data, send = () => {}) => {
    const focusedAction = target.contains(document.activeElement)
      ? document.activeElement.textContent : null;
    target.classList.add("hb-overview");
    const header = document.createElement("header");
    const logo = item("img", "", "hb-logo");
    logo.src = data.logo;
    logo.alt = "Darkstar Robotics";
    const badges = item("div", "", "hb-chips");
    badges.append(...data.badges.map(chip));
    header.append(logo, item("div", "COMMAND DECK / 01", "hb-eyebrow"),
      item("h1", "Fleet Overview"), item("p", data.subtitle), badges);
    const grid = item("div", "", "hb-grid");
    grid.append(...data.cards.map((entry) => card(entry, send)));
    target.replaceChildren(header, grid, card(data.resources, send));
    if (focusedAction) {
      [...target.querySelectorAll("button")].find((button) =>
        button.textContent === focusedAction)?.focus({ preventScroll: true });
    }
  };

  window.updateDarkstarOverview = (data) => window.renderDarkstarOverview(
    document.getElementById("overview"), data,
    (action) => window.webkit?.messageHandlers.darkstarAction.postMessage(action)
  );
})();

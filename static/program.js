const filters = document.querySelector(".filters");
if (filters) {
  const results = document.querySelector("#results");
  let pending;
  async function updateProgram() {
    pending?.abort();
    const controller = new AbortController();
    pending = controller;
    const url = new URL(filters.action);
    for (const [key, value] of new FormData(filters)) {
      if (value) url.searchParams.set(key, value);
    }
    results.setAttribute("aria-busy", "true");
    try {
      const response = await fetch(url, {signal: controller.signal});
      if (!response.ok) throw new Error(response.statusText);
      const page = new DOMParser().parseFromString(await response.text(), "text/html");
      if (controller.signal.aborted) return;
      results.replaceChildren(...page.querySelector("#results").childNodes);
      document.querySelector("#count").textContent = page.querySelector("#count").textContent;
      results.removeAttribute("aria-busy");
      document.querySelector("main > .notice")?.remove();
      history.replaceState(null, "", url);
    } catch (error) {
      if (!controller.signal.aborted) location.assign(url);
    }
  }
  filters.addEventListener("change", updateProgram);
  filters.addEventListener("submit", event => {
    event.preventDefault();
    updateProgram();
  });
}

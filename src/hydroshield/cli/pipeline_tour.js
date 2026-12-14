(() => {
  const root = document.getElementById("pipeline-tour");
  const steps = Array.from(root.querySelectorAll("[data-tour-step]"));
  const prev = root.querySelector("#pt-prev");
  const next = root.querySelector("#pt-next");
  const pick = root.querySelector("#pt-scenario");
  const answer = root.querySelector("#pt-return");
  let current = 0;
  const states = {
    match: [answer.querySelector("strong").textContent, answer.querySelector("p").textContent],
    early: ["No matches · HTTP 200", "No procedure was in force at the requested time. The search returned an empty list."],
    wrong: ["Access denied · HTTP 403", "The release did not allow this basin. No procedure was returned."],
    write: ["Rejected before the API", "The input only permits a structured read. The extra command failed validation."]
  };
  pick.addEventListener("change", () => {
    const [heading, summary] = states[pick.value];
    answer.querySelector("strong").textContent = heading;
    answer.querySelector("p").textContent = summary;
  });
  function show(index, focusHeading) {
    if (index < 0 || index >= steps.length) return;
    current = index;
    steps.forEach((button, i) => {
      button.setAttribute("aria-pressed", String(i === index));
      document.getElementById(button.getAttribute("aria-controls")).hidden = i !== index;
    });
    prev.disabled = index === 0;
    next.textContent = index === steps.length - 1 ? "Start again" : "Next step";
    root.querySelector("#pt-progress").textContent = "Step " + (index + 1) + " of " + steps.length;
    if (focusHeading) root.querySelector("#pt-title-" + (index + 1)).focus();
  }
  steps.forEach((button, i) => button.addEventListener("click", () => show(i, false)));
  prev.addEventListener("click", () => show(current - 1, true));
  next.addEventListener("click", () => show((current + 1) % steps.length, true));
})();

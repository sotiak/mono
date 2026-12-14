(() => {
  const code = document.getElementById("demo-code");
  const state = { clig: true, calt: true };

  const applyCodeFeatures = () => {
    code.style.fontFeatureSettings = `"clig" ${state.clig ? 1 : 0}, "calt" ${state.calt ? 1 : 0}`;
  };

  document.querySelectorAll(".switch").forEach((button) => {
    button.addEventListener("click", () => {
      const on = button.getAttribute("aria-pressed") !== "true";
      button.setAttribute("aria-pressed", String(on));
      const feature = button.dataset.feature;

      if (button.dataset.target) {
        document.querySelector(button.dataset.target).style.fontFeatureSettings =
          `"${feature}" ${on ? 1 : 0}`;
        return;
      }

      if (feature === "italic") {
        code.classList.toggle("italic", on);
        return;
      }

      state[feature] = on;
      applyCodeFeatures();
    });
  });

  applyCodeFeatures();
})();

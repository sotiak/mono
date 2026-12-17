(() => {
  const code = document.getElementById("demo-code");
  const state = { dlig: false, calt: true };

  const applyCodeFeatures = () => {
    code.style.fontFeatureSettings = `"dlig" ${state.dlig ? 1 : 0}, "calt" ${state.calt ? 1 : 0}`;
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

(() => {
  const toolbar = document.getElementById("tester-toolbar");
  const sample = document.getElementById("tester-text");
  const size = document.getElementById("tester-size");
  const readout = document.getElementById("tester-size-value");

  const setFace = () => {
    sample.dataset.face = toolbar.querySelector("input[name='tester-face']:checked").value;
  };
  const setSize = () => {
    sample.style.fontSize = `${size.value}px`;
    readout.value = `${size.value} px`;
    size.setAttribute("aria-valuetext", `${size.value}ピクセル`);
  };

  toolbar.querySelector("fieldset").addEventListener("change", setFace);
  size.addEventListener("input", setSize);
  setFace();
  setSize();
  toolbar.hidden = false;
})();

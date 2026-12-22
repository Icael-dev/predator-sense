const MODES = {
  eco: {
    accent: "#4ade80",
    bright: "#86efac",
    dark: "rgba(74, 222, 128, 0.14)",
    glow: "rgba(74, 222, 128, 0.26)",
    img: "screenshots/power-eco.png",
    alt: "PredatorSense Eco Mode",
  },
  quiet: {
    accent: "#2dd4bf",
    bright: "#5eead4",
    dark: "rgba(45, 212, 191, 0.14)",
    glow: "rgba(45, 212, 191, 0.26)",
    img: "screenshots/power-quiet.png",
    alt: "PredatorSense Quiet Mode",
  },
  balanced: {
    accent: "#38bdf8",
    bright: "#7dd3fc",
    dark: "rgba(56, 189, 248, 0.14)",
    glow: "rgba(56, 189, 248, 0.26)",
    img: "screenshots/power-balanced.png",
    alt: "PredatorSense Balanced Mode",
  },
  performance: {
    accent: "#fb923c",
    bright: "#fdba74",
    dark: "rgba(251, 146, 60, 0.14)",
    glow: "rgba(251, 146, 60, 0.28)",
    img: "screenshots/power.png",
    alt: "PredatorSense Performance Mode",
  },
  turbo: {
    accent: "#f43f5e",
    bright: "#fda4af",
    dark: "rgba(244, 63, 94, 0.14)",
    glow: "rgba(244, 63, 94, 0.28)",
    img: "screenshots/power-turbo.png",
    alt: "PredatorSense Turbo Mode",
  },
};

function applyMode(key) {
  const m = MODES[key];
  if (!m) return;
  const root = document.documentElement.style;
  root.setProperty("--accent", m.accent);
  root.setProperty("--accent-bright", m.bright);
  root.setProperty("--accent-dark", m.dark);
  root.setProperty("--accent-glow", m.glow);
  const preview = document.getElementById("modePreviewImg");
  if (preview) {
    preview.src = m.img;
    preview.alt = m.alt;
  }
  document.querySelectorAll(".mode-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.mode === key);
  });
}

document.querySelectorAll(".mode-btn").forEach((btn) => {
  btn.addEventListener("click", () => applyMode(btn.dataset.mode));
});

// Gallery filtering
document.querySelectorAll(".filter-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    const cat = btn.dataset.filter;
    document.querySelectorAll(".filter-btn").forEach((b) => b.classList.toggle("active", b === btn));
    document.querySelectorAll(".shot-card").forEach((card) => {
      const match = cat === "all" || card.dataset.cat === cat;
      card.classList.toggle("hidden", !match);
    });
  });
});

// Lightbox
const lightbox = document.getElementById("lightbox");
const lightboxImg = document.getElementById("lightboxImg");
document.querySelectorAll(".zoomable").forEach((img) => {
  img.addEventListener("click", () => {
    lightboxImg.src = img.src;
    lightboxImg.alt = img.alt;
    lightbox.classList.add("open");
  });
});
lightbox.addEventListener("click", () => lightbox.classList.remove("open"));
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") lightbox.classList.remove("open");
});

// Copy code buttons
document.querySelectorAll(".copy-btn").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const code = btn.nextElementSibling?.textContent || "";
    try {
      await navigator.clipboard.writeText(code.trim());
      const old = btn.textContent;
      btn.textContent = "Copied!";
      setTimeout(() => (btn.textContent = old), 1400);
    } catch {
      btn.textContent = "Error";
    }
  });
});

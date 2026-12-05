/** Applies browser-local display preferences (no credentials are stored here). */
export function applyPrefs() {
  const d = document.documentElement;
  d.dataset.density = localStorage.getItem("prism.density") ?? "comfortable";
  d.dataset.contrast = localStorage.getItem("prism.contrast") ?? "standard";
}

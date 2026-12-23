export function currentRoute() {
  const hash = window.location.hash.replace(/^#/, "") || "/overview";
  return hash.split("?")[0];
}
export function navigate(hash) {
  if (window.location.hash === hash) window.dispatchEvent(new HashChangeEvent("hashchange"));
  else window.location.hash = hash;
}

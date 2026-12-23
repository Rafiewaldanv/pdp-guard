// Ikon SVG monoline lokal, stroke 1.8, viewBox 24. Tanpa emoji, tanpa CDN.
const PATHS = {
  shield: "M12 3l7 3v5c0 4.5-3 8.2-7 10-4-1.8-7-5.5-7-10V6l7-3z M9.5 12l2 2 3.5-4",
  home: "M4 11l8-7 8 7 M6 9.5V20h12V9.5",
  key: "M14 10a4 4 0 1 0 0 8 4 4 0 0 0 0-8z M11 13l-7 7 M7 17l3 3 M4 20l2-2",
  policy: "M7 3h7l4 4v14H7z M14 3v4h4 M10 12h5 M10 16h5",
  server: "M4 5h16v6H4z M4 13h16v6H4z M7 8h.01 M7 16h.01",
  audit: "M5 4h14v16H5z M9 9h6 M9 13h6 M9 17h4",
  compliance: "M12 3l7 3v5c0 4.5-3 8.2-7 10-4-1.8-7-5.5-7-10V6l7-3z M9 12h6",
  incident: "M12 4L2.5 20h19L12 4z M12 10v5 M12 17.8h.01",
  users: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z M3 20c.8-3.2 3.2-5 6-5s5.2 1.8 6 5 M16 5.5a3.5 3.5 0 0 1 0 6.4 M18.5 15.4c1.4.8 2.3 2.3 2.7 4.6",
  user: "M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M5 21c.9-3.6 3.6-5.5 7-5.5s6.1 1.9 7 5.5",
  menu: "M4 7h16 M4 12h16 M4 17h16",
  close: "M6 6l12 12 M18 6L6 18",
  copy: "M9 9h11v11H9z M5 15H4V4h11v1",
  download: "M12 4v11 M7 11l5 5 5-5 M5 20h14",
  plus: "M12 5v14 M5 12h14",
  check: "M5 12.5l4.5 4.5L19 7.5",
  alert: "M12 4L2.5 20h19L12 4z M12 10v5 M12 17.8h.01",
  logout: "M9 5H5v14h4 M16 8l4 4-4 4 M20 12H10",
  moon: "M20 14.5A8.5 8.5 0 1 1 9.5 4a7 7 0 0 0 10.5 10.5z",
  sun: "M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10z M12 2v3 M12 19v3 M2 12h3 M19 12h3 M4.5 4.5l2 2 M17.5 17.5l2 2 M19.5 4.5l-2 2 M6.5 17.5l-2 2",
  refresh: "M20 12a8 8 0 1 1-2.3-5.6 M20 3v5h-5",
  eye: "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
};
export function icon(name, size = 18) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("width", size); svg.setAttribute("height", size);
  svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor"); svg.setAttribute("stroke-width", "1.8");
  svg.setAttribute("stroke-linecap", "round"); svg.setAttribute("stroke-linejoin", "round");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", PATHS[name] || PATHS.shield);
  svg.append(path);
  return svg;
}

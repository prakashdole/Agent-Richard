try {
  var t = localStorage.getItem("richard.theme");
  if (t === "light" || t === "dark") document.documentElement.dataset.theme = t;
} catch (e) {
  /* storage blocked: follow the system theme */
}

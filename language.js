(() => {
const script = document.currentScript;
const url = new URL("ui-copy.json", script.src);
let selected = "白話", dictionary = {};
try { selected = localStorage.getItem("abstract-ui-language") || "白話"; } catch {}
function translate() {
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode, parent = node.parentElement;
    if (!parent || parent.closest("pre,code,.cm-editor,option,script,style,.dialect-controls,#result,#inspection,.doc-article")) continue;
    const raw = node.nodeValue.trim();
    if (dictionary[raw]) node.__original = raw;
    const original = node.__original;
    if (original) node.nodeValue = node.nodeValue.replace(raw, selected === "白話" ? original : dictionary[original]?.[selected] || original);
  }
}
window.translateAbstractUI = translate;
fetch(url).then(r => r.json()).then(data => { dictionary = data; translate(); });
document.addEventListener("DOMContentLoaded", () => {
  const select = document.querySelector("#ui-language");
  select.value = selected;
  select.addEventListener("change", () => {
    selected = select.value;
    try { localStorage.setItem("abstract-ui-language", selected); } catch {}
    translate();
  });
});
})();

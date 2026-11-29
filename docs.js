import "./search.js";

const root = document.querySelector(".docs");
const sidebarSlot = root.querySelector(".sidebar-slot");
const sidebar = sidebarSlot.firstElementChild;
const drawer = root.querySelector(".docs-drawer");
const menu = root.querySelector(".mobile-doc-menu");
const toc = root.querySelector(".page-toc");
const compact = matchMedia("(max-width: 785px)");

if (typeof drawer.showModal === "function") {
  root.classList.add("drawer-enabled");
  menu.addEventListener("click", () => {
    drawer.append(sidebar);
    drawer.showModal();
    menu.setAttribute("aria-expanded", "true");
    sidebar.querySelector("input").focus();
  });
  drawer.querySelector(".drawer-close").addEventListener("click", () => drawer.close());
  drawer.addEventListener("click", (event) => {
    if (event.target === drawer && event.clientX >= drawer.getBoundingClientRect().right) drawer.close();
  });
  drawer.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || event.isComposing) return;
    event.preventDefault();
    drawer.close();
  });
  drawer.addEventListener("close", () => {
    sidebarSlot.append(sidebar);
    menu.setAttribute("aria-expanded", "false");
    if (compact.matches) menu.focus();
  });
}

function updateLayout() {
  if (!compact.matches && drawer.open) drawer.close();
  if (toc) {
    toc.open = !compact.matches;
    toc.dataset.ready = "";
  }
}
compact.addEventListener("change", updateLayout);
updateLayout();

if (toc) {
  const links = [...toc.querySelectorAll("a")];
  const sections = links.map((link) => document.getElementById(decodeURIComponent(link.hash.slice(1))));
  let requested = false;
  let current;

  function updateSection() {
    requested = false;
    let active = 0;
    for (const [index, section] of sections.entries()) {
      if (section.getBoundingClientRect().top > 108) break;
      active = index;
    }
    if (window.scrollY > 0 && Math.ceil(window.scrollY + window.innerHeight) >= document.documentElement.scrollHeight - 2) {
      active = links.length - 1;
    }
    if (links[active] === current) return;
    current?.removeAttribute("aria-current");
    current = links[active];
    current.setAttribute("aria-current", "location");
  }

  function queueUpdate() {
    if (!requested) requestAnimationFrame(updateSection);
    requested = true;
  }
  window.addEventListener("scroll", queueUpdate, { passive: true });
  window.addEventListener("resize", queueUpdate);
  window.addEventListener("hashchange", queueUpdate);
  window.addEventListener("pageshow", queueUpdate);
  document.fonts.ready.then(queueUpdate);
  updateSection();
}

for (const block of root.querySelectorAll(".doc-code")) {
  const code = block.querySelector("code");
  const copy = block.querySelector(".copy-code");
  const notice = block.querySelector('[role="status"]');

  const plain = code.cloneNode(true);
  for (const lineNumber of plain.querySelectorAll(".code-line-number")) lineNumber.remove();
  const source = plain.textContent;
  let timer;

  copy.addEventListener("click", async () => {
    clearTimeout(timer);
    try {
      await navigator.clipboard.writeText(source);
      copy.textContent = notice.textContent = "已複製";
    } catch {
      copy.textContent = notice.textContent = "複製失敗";
      const selection = window.getSelection();
      if (selection) {
        const range = document.createRange();
        range.selectNodeContents(code);
        selection.removeAllRanges();
        selection.addRange(range);
      }
    }
    timer = setTimeout(() => {
      copy.textContent = "複製";
      notice.textContent = "";
    }, 1800);
  });
}

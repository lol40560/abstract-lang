const field = document.getElementById("search");
const results = document.getElementById("hits");
let index;
field.addEventListener("input", async () => {
  const query = field.value.toLocaleLowerCase().trim();
  results.replaceChildren();
  if (!query) return;
  try {
    index ||= fetch(new URL("docs/index.json", import.meta.url)).then(res => res.json());
    const rows = await index;
    if (field.value.toLocaleLowerCase().trim() !== query) return;
    const hits = rows.filter(row => (row.title + " " + row.text + " " + row.body).toLocaleLowerCase().includes(query)).slice(0, 9);
    for (const row of hits) {
      const li = document.createElement("li"), a = document.createElement("a");
      a.href = row.link; a.textContent = row.text; li.append(a); results.append(li);
    }
    if (!hits.length) { const item = document.createElement("li"); item.textContent = "沒有相符章節"; results.append(item); }
  } catch {
    results.textContent = "文件索引無法載入。";
    index = undefined;
  }
});

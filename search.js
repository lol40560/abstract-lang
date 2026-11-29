// src/search.js
var field = document.getElementById("search");
var results = document.getElementById("hits");
var index;
field.addEventListener("input", async () => {
  const query = field.value.toLocaleLowerCase().trim();
  results.replaceChildren();
  if (!query) return;
  try {
    index ||= fetch(new URL("docs/index.json", import.meta.url)).then((res) => res.json());
    const rows = await index;
    if (field.value.toLocaleLowerCase().trim() !== query) return;
    const hits = rows.filter((row) => (row.title + " " + row.text + " " + row.body).toLocaleLowerCase().includes(query)).slice(0, 9);
    for (const row of hits) {
      const li = document.createElement("li"), a = document.createElement("a");
      a.href = row.link;
      a.textContent = row.text;
      li.append(a);
      results.append(li);
    }
    if (!hits.length) {
      const item = document.createElement("li");
      item.textContent = "\u6C92\u6709\u76F8\u7B26\u7AE0\u7BC0";
      results.append(item);
    }
  } catch {
    results.textContent = "\u6587\u4EF6\u7D22\u5F15\u7121\u6CD5\u8F09\u5165\u3002";
    index = void 0;
  }
});

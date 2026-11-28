const fs = require("node:fs");
const path = require("node:path");

module.exports = function dependencyNotices(directory, shipped) {
  const lock = JSON.parse(fs.readFileSync(path.join(directory, "package-lock.json"), "utf8"));
  const items = [];
  for (const [entry, detail] of Object.entries(lock.packages)) {
    if (!entry || !shipped(entry.replace(/^.*node_modules\//, ""))) continue;
    const folder = path.join(directory, entry);
    if (!fs.existsSync(folder)) continue;
    const notices = fs.readdirSync(folder).filter(file => /^(?:LICENSE|COPYING|NOTICE)(?:[-_.]|$)/i.test(file));
    items.push(entry + " " + detail.version + " · " + (detail.license || "參閱下文"));
    for (const file of notices) {
      const location = path.join(folder,file);
      if (fs.statSync(location).isFile()) items.push(fs.readFileSync(location,"utf8"));
    }
  }
  return "隨發行物附帶的第三方授權\n\n" + items.join("\n\n") + "\n";
};

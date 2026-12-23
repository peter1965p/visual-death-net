// Neuer Tab: Suche über die eingestellte Suchmaschine, Kacheln im Browser gespeichert (chrome.storage.local).
const STANDARD = [
  { name: "Plexora", url: "https://app.plexora.eu" },
  { name: "Claude", url: "https://claude.ai" },
  { name: "Päffgen IT", url: "https://www.paeffgen-it.de" },
  { name: "GitHub", url: "https://github.com/peter1965p" },
];
const $ = (s) => document.querySelector(s);

function alsAdresse(text) {
  const t = text.trim();
  if (/^[a-z][a-z0-9+.-]*:\/\//i.test(t)) return t;
  if (/^[^\s]+\.[a-z]{2,}(?::\d+)?(?:[\/?#]\S*)?$/i.test(t)) return "https://" + t;
  if (/^(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?(?:\/\S*)?$/.test(t)) return "http://" + t;
  return null;
}

$("#suche").addEventListener("submit", (e) => {
  e.preventDefault();
  const text = $("#q").value.trim();
  if (!text) return;
  const adresse = alsAdresse(text);
  if (adresse) location.href = adresse;
  else chrome.search.query({ text, disposition: "CURRENT_TAB" });
});

async function laden() {
  const d = await chrome.storage.local.get("kacheln");
  const liste = Array.isArray(d.kacheln) ? d.kacheln : STANDARD.map((k) => ({ ...k }));
  // Die Farbe gehört zur Kachel und nicht zur Position, sonst wandert sie beim Umordnen: 0 blau, 1 orange, 2 grün.
  let neu = false;
  liste.forEach((k, i) => { if (![0, 1, 2].includes(k.farbe)) { k.farbe = i % 3; neu = true; } });
  if (neu) await chrome.storage.local.set({ kacheln: liste });
  return liste;
}

// Kachel von Position von nach Position nach verschieben und speichern.
async function verschieben(von, nach) {
  const liste = await laden();
  if (von === nach || von < 0 || von >= liste.length) return;
  const [k] = liste.splice(von, 1);
  liste.splice(Math.max(0, Math.min(nach, liste.length)), 0, k);
  await chrome.storage.local.set({ kacheln: liste });
  zeigen();
}
let zieht = -1;

async function zeigen() {
  const liste = await laden();
  const box = $("#kacheln");
  box.replaceChildren();
  liste.forEach((k, i) => {
    const a = document.createElement("a");
    a.className = "kachel"; a.href = k.url; a.draggable = true;
    a.addEventListener("dragstart", (e) => {
      zieht = i; a.classList.add("zieht");
      e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", k.name);
    });
    a.addEventListener("dragend", () => { zieht = -1; a.classList.remove("zieht"); box.querySelectorAll(".ziel").forEach((z) => z.classList.remove("ziel")); });
    a.addEventListener("dragover", (e) => { if (zieht < 0) return; e.preventDefault(); e.dataTransfer.dropEffect = "move"; a.classList.add("ziel"); });
    a.addEventListener("dragleave", () => a.classList.remove("ziel"));
    a.addEventListener("drop", (e) => { e.preventDefault(); e.stopPropagation(); const von = zieht; zieht = -1; verschieben(von, i); });
    const p = document.createElement("div"); p.className = "p f" + (k.farbe ?? i % 3); p.textContent = (k.name[0] || "?").toUpperCase();
    const n = document.createElement("div"); n.className = "n"; n.textContent = k.name;
    const x = document.createElement("button"); x.className = "x"; x.type = "button"; x.title = "Entfernen"; x.textContent = "×";
    x.addEventListener("click", async (e) => {
      e.preventDefault(); e.stopPropagation();
      liste.splice(i, 1);
      await chrome.storage.local.set({ kacheln: liste });
      zeigen();
    });
    a.append(p, n, x);
    box.append(a);
  });
}

$("#kacheln").addEventListener("dragover", (e) => { if (zieht >= 0) e.preventDefault(); });
$("#kacheln").addEventListener("drop", async (e) => { e.preventDefault(); const von = zieht; zieht = -1; verschieben(von, Infinity); });

$("#neu").addEventListener("click", () => { $("#form").hidden = false; $("#neu").hidden = true; $("#name").focus(); });
$("#abbruch").addEventListener("click", () => { $("#form").hidden = true; $("#neu").hidden = false; });
$("#form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const adresse = alsAdresse($("#adresse").value);
  if (!adresse) { $("#adresse").setCustomValidity("Das ist keine Adresse."); $("#adresse").reportValidity(); return; }
  $("#adresse").setCustomValidity("");
  const liste = await laden();
  liste.push({ name: $("#name").value.trim(), url: adresse, farbe: liste.length % 3 });
  await chrome.storage.local.set({ kacheln: liste });
  e.target.reset(); $("#form").hidden = true; $("#neu").hidden = false;
  zeigen();
});
zeigen();

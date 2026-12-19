// Neuer Tab: Suche über die eingestellte Suchmaschine, Kacheln im Browser gespeichert (chrome.storage.local).
const STANDARD = [
  { name: "Plexora", url: "https://app.plexora.eu" },
  { name: "Claude", url: "https://claude.ai" },
  { name: "Päffgen IT", url: "https://www.paeffgen-it.de" },
  { name: "GitHub", url: "https://github.com/peter1965p" },
  { name: "Proxmox", url: "https://192.168.178.210:8006" },
  { name: "AdGuard", url: "http://192.168.178.212" },
  { name: "Dashboard", url: "http://192.168.178.213" },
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
  return Array.isArray(d.kacheln) ? d.kacheln : STANDARD;
}

async function zeigen() {
  const liste = await laden();
  const box = $("#kacheln");
  box.replaceChildren();
  liste.forEach((k, i) => {
    const a = document.createElement("a");
    a.className = "kachel"; a.href = k.url;
    const p = document.createElement("div"); p.className = "p"; p.textContent = (k.name[0] || "?").toUpperCase();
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

$("#neu").addEventListener("click", () => { $("#form").hidden = false; $("#neu").hidden = true; $("#name").focus(); });
$("#abbruch").addEventListener("click", () => { $("#form").hidden = true; $("#neu").hidden = false; });
$("#form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const adresse = alsAdresse($("#adresse").value);
  if (!adresse) { $("#adresse").setCustomValidity("Das ist keine Adresse."); $("#adresse").reportValidity(); return; }
  $("#adresse").setCustomValidity("");
  const liste = await laden();
  liste.push({ name: $("#name").value.trim(), url: adresse });
  await chrome.storage.local.set({ kacheln: liste });
  e.target.reset(); $("#form").hidden = true; $("#neu").hidden = false;
  zeigen();
});
zeigen();

// Beim Browserstart wird der erste Neue Tab aufgelöst, bevor diese Erweiterung geladen ist,
// und zeigt dann die Seite des Browsers (Google). Sobald wir laufen, holen wir ihn nach.
const BROWSER_NTP = ["chrome://new-tab-page/", "chrome://newtab/", "https://www.google.com/_/chrome/newtab"];

async function nachholen() {
  for (const t of await chrome.tabs.query({})) {
    const url = t.url || t.pendingUrl || "";
    if (BROWSER_NTP.some((n) => url.startsWith(n))) {
      chrome.tabs.update(t.id, { url: "chrome://newtab/" });  // jetzt sind wir geladen: der Neue Tab zeigt uns, die Adresszeile bleibt leer
    }
  }
}

chrome.runtime.onStartup.addListener(() => {
  nachholen();
  setTimeout(nachholen, 1500);  // der erste Tab kann kurz nach uns erscheinen
});
nachholen();  // läuft auch, wenn der Dienst erst nach dem Start geweckt wird

// Beim Browserstart wird der erste Neue Tab aufgelöst, bevor diese Erweiterung geladen ist,
// und zeigt dann die Seite des Browsers (Google). Sobald wir laufen, holen wir ihn nach.
const BROWSER_NTP = ["chrome://new-tab-page/", "chrome://newtab/", "https://www.google.com/_/chrome/newtab"];

// Kommt der erste Tab beim Kaltstart doch auf unserer Erweiterungsadresse an, zeigt die Adresszeile
// „chrome-extension://…/neu.html“ statt leer zu bleiben. Das wird nur beim Start geradegezogen (nie später,
// sonst würde eine geöffnete Startseite mitten in der Bearbeitung neu geladen).
const EIGENE = chrome.runtime.getURL("neu.html");

async function nachholen(auchEigene = false) {
  for (const t of await chrome.tabs.query({})) {
    const url = t.url || t.pendingUrl || "";
    if (BROWSER_NTP.some((n) => url.startsWith(n)) || (auchEigene && url.startsWith(EIGENE))) {
      chrome.tabs.update(t.id, { url: "chrome://newtab/" });  // jetzt sind wir geladen: der Neue Tab zeigt uns, die Adresszeile bleibt leer
    }
  }
}

chrome.runtime.onStartup.addListener(() => {
  nachholen(true);
  setTimeout(() => nachholen(true), 1500);  // der erste Tab kann kurz nach uns erscheinen
  setTimeout(() => nachholen(true), 5000);  // und bei vollem Profil noch später
});
nachholen();  // läuft auch, wenn der Dienst erst nach dem Start geweckt wird

const KEY = "lexer-studio.sidebar";

/** Runs in the page's head, before anything is drawn, so a closed sidebar never shows open first. The state lives on
 *  <html data-sidebar>, which the `closed` variant in globals.css reads. */
export const RESTORE_SIDEBAR = `try{if(localStorage.getItem("${KEY}")==="closed")document.documentElement.dataset.sidebar="closed"}catch(e){}`;

export function toggleSidebar() {
  const { dataset } = document.documentElement;
  dataset.sidebar = dataset.sidebar === "closed" ? "open" : "closed";
  try {
    localStorage.setItem(KEY, dataset.sidebar);
  } catch {
    // private mode or blocked storage: the choice just isn't remembered
  }
}

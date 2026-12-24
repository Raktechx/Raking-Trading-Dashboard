/* Local-only paper journal. No networking, no HTML injection. */
(function (global) {
  "use strict";
  const KEY = "raking.phase2.journal.v1", MAX_BYTES = 500000, MAX_ROWS = 500;
  const TAGS = Object.freeze(["opening-range","pullback","trend","swing","late-exit","grade-review","stop-review","data-gap","execution-review"]);
  const exact = (obj, keys) => obj && typeof obj === "object" && !Array.isArray(obj) && Object.keys(obj).length === keys.length && keys.every(k => Object.prototype.hasOwnProperty.call(obj,k));
  function validate(value) {
    if (!exact(value,["version","entries"]) || value.version !== 1 || !Array.isArray(value.entries) || value.entries.length > MAX_ROWS) throw new Error("Invalid journal");
    const ids = new Set();
    const entries = value.entries.map(row => {
      if (!exact(row,["id","note","tags"]) || typeof row.id !== "string" || !/^[A-Za-z0-9_.:|+& -]{1,128}$/.test(row.id) || ids.has(row.id) || typeof row.note !== "string" || row.note.length > 2000 || !Array.isArray(row.tags) || row.tags.length > TAGS.length || new Set(row.tags).size !== row.tags.length || row.tags.some(t => !TAGS.includes(t))) throw new Error("Invalid journal entry");
      ids.add(row.id);
      return {id:row.id,note:row.note,tags:[...row.tags]};
    });
    const clean = {version:1,entries};
    if (new TextEncoder().encode(JSON.stringify(clean)).length > MAX_BYTES) throw new Error("Journal too large");
    return clean;
  }
  function importJSON(text) {
    if (typeof text !== "string" || new TextEncoder().encode(text).length > MAX_BYTES) throw new Error("Journal too large");
    return validate(JSON.parse(text));
  }
  function exportJSON(value) { return JSON.stringify(validate(value)); }
  function load(storage = global.localStorage) { const raw = storage.getItem(KEY); return raw === null ? {version:1,entries:[]} : importJSON(raw); }
  function save(value, storage = global.localStorage) { const clean = validate(value); storage.setItem(KEY,exportJSON(clean)); return clean; }
  function renderText(node, text) { node.textContent = String(text); return node; }
  const api = Object.freeze({KEY,TAGS,validate,importJSON,exportJSON,load,save,renderText});
  if (typeof module === "object" && module.exports) module.exports = api;
  else global.RakingPhase2Journal = api;
})(typeof globalThis === "object" ? globalThis : this);

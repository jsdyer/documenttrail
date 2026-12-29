import {
  $,
  el,
  link,
  get,
  select,
  query,
  state,
  fail,
  status,
  stamp,
  fold,
} from "./shared.mjs";
import { compare } from "./model.mjs";
async function start() {
  const s = await get("./data/status.json"),
    docs = s.documents,
    p = query();
  status(s);
  let serial = 0,
    full = false,
    multi = false,
    index = 0;
  function menu(id, a, b, unselected = false) {
    const items = Object.entries(docs)
      .filter(
        ([k, d]) =>
          d.versions.length >= (multi ? 2 : 1) &&
          fold([k, d.name, d.publisher, d.kind].join(" ")).includes(
            fold($("q").value),
          ),
      )
      .map(([k, d]) => [k, d.name + " · " + d.versions.length +
        (d.error ? " · saved copy" : "")]);
    $("matches").textContent = items.length + (items.length === 1 ? " document" : " documents");
    select("doc", items, id);
    if (unselected) $("doc").selectedIndex = -1;
    dates(a, b);
  }
  function dates(a, b) {
    const d = docs[$("doc").value],
      v = d?.versions || [],
      n = v.length;
    $("about").replaceChildren();
    if (d)
      $("about").append(
        link(d.name, d.url),
        " · " +
          d.publisher +
          " · " +
          d.kind +
          " · " +
          (d.error ? "Earlier copy retained. " : "") +
          "Last successful check " +
          stamp(d.checked) +
          (d.verification === "vps_digest" ? " · Independent check matched the entire saved file." : "") +
          (d.retry_note ? " · " + d.retry_note : ""),
      );
    const pairs = v.map((x, i) => [x.date, stamp(x.date) + " · " + (i + 1)]);
    select("a", pairs, a || v[Math.max(0, n - 2)]?.date);
    select("b", pairs, b || v.at(-1)?.date);
    for (const k of ["a", "b", "context"]) $(k).disabled = n < 2;
    $("span").disabled = n < 2;
    draw().catch(fail);
  }
  async function draw(restore = 0) {
    const ticket = ++serial,
      k = $("doc").value,
      d = docs[k];
    index = 0;
    for (const id of ["evidence", "diff", "summary", "basis"])
      $(id).replaceChildren();
    $("pages").hidden=true;$("pages").replaceChildren();
    $("changes").hidden = $("share").hidden = true;
    $("jump").replaceChildren();
    $("name").textContent =
      d?.name || "No matching documents. Try a shorter search.";
    if (!d) {
      if ($("doc").options.length) return;
      state({});
      return;
    }
    const [l, r] = ["a", "b"].map((id) => d.versions[$(id).selectedIndex]);
    state({ doc: k, from: l.date, to: r.date, context: full ? "all" : "" });
    $("basis").textContent = d.path
      ? "Publisher commit dates"
      : "First observed by CoolCode";
    if (d.legacy_path && l.source.endsWith("/" + d.legacy_path) &&
        r.source.endsWith("/" + d.path)) {
      $("basis").textContent += " · ECCC switched from Markdown to HTML. Some differences reflect formatting and links.";
    }
    if (l.date > r.date) {
      $("summary").textContent = "Choose an earlier date on the left.";
      return;
    }
    $("share").hidden = false;
    const pair = l !== r ? [l, r] : [l];
    pair.forEach((v, i) => {
      const box = el("div", null, "panel");
      box.append(
        el(
          "div",
          pair.length === 1 ? "Saved edition" : i ? "Later" : "Earlier",
          "tag",
        ),
        el("h3", stamp(v.date)),
      );
      if (v.modified)
        box.append(el("p", "Page date supplied by publisher · " + v.modified));
      box.append(
        el(
          "p",
          "Observed " +
            stamp(v.observed) +
            " · Confirmed " +
            stamp(v.last_seen),
          "fine",
        ),
        link(
          d.path ? "Original at this commit" : "Current publisher copy",
          v.source,
        ),
        " · ",
        link("Saved text (JSON)", "./data/" + v.file),
      );
      if(v.byte_changes?.length)box.append(el("p",v.byte_changes.length+" changes to source bytes with unchanged extracted wording. Layout or metadata may have changed."));
      if(v.empty_pages?.length)box.append(el("p","No extractable text on PDF pages "+v.empty_pages.join(", ")+". Check the original scan."));
      const h = el("details");
      h.append(
        el("summary", "Check saved text"),
        el("code", "SHA-256 · " + v.text_sha256),
      );
      box.append(h);
      $("evidence").append(box);
    });
    const texts = await Promise.all(pair.map((v) => get("./data/" + v.file)));
    if (ticket !== serial) return;
    if(pair.every(v=>v.page_file)){
      const files=await Promise.all(pair.map(v=>get("./data/"+v.page_file)));
      if(ticket!==serial)return;
      const box=$("pages"),n=Math.max(...files.map(f=>f.pages.length));
      box.hidden=false;
      box.append(el("h3","Inspect PDF pages"));
      const pick=el("select");pick.setAttribute("aria-label","PDF page");
      for(let i=0;i<n;i++)pick.add(new Option("Page "+(i+1)+(files.length===2&&files[0].pages[i]!==files[1].pages[i]?" · changed":""),i));
      const view=el("div",null,"grid");
      function display(){
        const i=+pick.value;
        view.replaceChildren();
        files.forEach((f,j)=>{
          const article=el("article");
          article.append(el("h3",stamp(pair[j].date)),el("p",f.pages[i]===undefined?"Page absent":f.pages[i]||"No extractable text. Check the original.", "passage"),link("Publisher PDF · page "+(i+1),pair[j].source.split("#")[0]+"#page="+(i+1)));
          view.append(article);
        });
      }
      pick.onchange=display;box.append(pick,view);display();
    }
    if (pair.length === 1) {
      $("summary").textContent =
        d.versions.length === 1
          ? "First capture. A comparison will appear when the extracted text changes."
          : "Same edition selected. Choose two dates to compare.";
      $("diff").append(el("article", texts[0].text, "panel passage"));
      return;
    }
    const groups = compare(texts[0].text, texts[1].text),
      changes = groups.filter((g) => !g.same);
    const count = (n, noun) => n + " " + noun + (n === 1 ? "" : "s");
    $("summary").textContent =
      count(changes.length, "changed passage") + " · " +
      count(changes.reduce((n, g) => n + g.before, 0), "line") + " removed · " +
      count(changes.reduce((n, g) => n + g.after, 0), "line") + " added";
    $("changes").hidden = !changes.length;
    if (changes.length) {
      $("jump").add(new Option(changes.length + (changes.length === 1 ? " change" : " changes"), ""));
      $("jump").options[0].disabled = true;
    }
    let n = 0;
    for (const g of groups) {
      if (g.same) {
        if (full) $("diff").append(el("p", g.parts[0][1], "passage"));
        continue;
      }
      const box = el("article", null, "panel");
      box.tabIndex = -1;
      box.append(el("h3", "Change " + ++n));
      $("jump").add(new Option("Change " + n + " of " + changes.length, n));
      for (const [side, op, label] of [
        ["before", "-", "− Earlier"],
        ["after", "+", "＋ Later"],
      ]) {
        if (!g[side]) continue;
        const para = el("div", null, "passage " + side);
        para.append(el("div", label, "tag"));
        for (const [action, value] of g.parts)
          if (action === "=") para.append(value);
          else if (action === op)
            para.append(el(op === "-" ? "del" : "ins", value));
        box.append(para);
      }
      $("diff").append(box);
    }
    if (restore) go(restore);
  }
  function go(i) {
    const passages = $("diff").querySelectorAll("article");
    const passage = passages[i - 1];
    if (!passage) return;
    index = i;
    $("jump").value = String(index);
    for (const item of passages) item.classList.toggle("selected", item === passage);
    passage.focus({ preventScroll: true });
    passage.scrollIntoView({ block: "start" });
  }
  const total = () => $("jump").options.length - 1;
  $("next").onclick = () => go(index === total() ? 1 : index + 1);
  $("previous").onclick = () => go(index <= 1 ? total() : index - 1);
  $("jump").onchange = () => go(Number($("jump").value));
  const warning = $("link-warning");
  $("multi").onclick = () => {
    multi = !multi;
    $("multi").setAttribute("aria-pressed", multi);
    warning.hidden = true;
    menu($("doc").value, $("a").value, $("b").value);
  };
  $("span").onclick = () => {
    warning.hidden = true;
    $("a").selectedIndex = 0;
    $("b").selectedIndex = $("b").options.length - 1;
    draw().catch(fail);
  };
  $("q").oninput = () => { warning.hidden = true; menu($("doc").value); };
  $("doc").onchange = () => { warning.hidden = true; dates(); };
  for (const k of ["a", "b"]) $(k).onchange = () => {
    warning.hidden = true;
    draw().catch(fail);
  };
  function label() {
    $("context").setAttribute("aria-pressed", full);
    $("context").textContent = full
      ? "Hide unchanged text"
      : "Show unchanged text";
  }
  $("context").onclick = () => {
    full = !full;
    label();
    draw(index).catch(fail);
  };
  full = p.get("context") === "all";
  label();
  const requested = p.get("doc") || "licence";
  const available = Object.hasOwn(docs, requested) && docs[requested].versions.length;
  if (!available) {
    // Do not silently substitute a different document for a stale shared URL.
    menu("", null, null, true);
    warning.textContent = "The linked document has no saved edition here. Choose another document.";
    warning.hidden = false;
  } else {
    const datesInLink = [p.get("from"), p.get("to")].filter(Boolean);
    const missing = datesInLink.some(date => !docs[requested].versions.some(v => v.date === date));
    if (missing) {
      warning.textContent = "A linked edition is unavailable. Showing the latest saved selection for this document.";
      warning.hidden = false;
    }
    menu(requested, missing ? null : p.get("from"), missing ? null : p.get("to"));
  }
}
start().catch(fail);

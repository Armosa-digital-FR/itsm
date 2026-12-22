// Petits comportements transverses (sans dépendance) : copie dans le presse-papiers.
document.addEventListener("click", function (event) {
  var button = event.target.closest("[data-copy]");
  if (!button) return;
  var value = button.getAttribute("data-copy");
  navigator.clipboard.writeText(value).then(function () {
    var label = button.textContent;
    button.textContent = "Copié";
    setTimeout(function () { button.textContent = label; }, 1500);
  });
});

// Sélecteur de personne (directory/partials/person_picker.html) : choix puis carte.
function pickerParts(target) {
  var root = document.querySelector('[data-picker="' + target + '"]');
  if (!root) return null;
  return {
    root: root,
    input: root.querySelector('input[type="hidden"]'),
    card: root.querySelector(".picker-selected"),
    search: root.querySelector(".picker-search"),
    query: root.querySelector('input[type="search"]'),
    results: document.getElementById(target + "-results"),
  };
}

document.addEventListener("click", function (event) {
  var pick = event.target.closest("[data-pick-person]");
  if (pick) {
    var parts = pickerParts(pick.getAttribute("data-target") || "requester");
    if (!parts) return;
    parts.input.value = pick.getAttribute("data-pick-person");
    parts.input.dispatchEvent(new Event("change", { bubbles: true }));
    ["name", "email", "entite", "site"].forEach(function (slot) {
      var el = parts.card.querySelector('[data-slot="' + slot + '"]');
      if (el) el.textContent = pick.getAttribute("data-" + slot) || "";
    });
    parts.card.hidden = false;
    parts.search.hidden = true;
    parts.results.innerHTML = "";
    parts.query.value = "";
    return;
  }
  var reset = event.target.closest("[data-picker-reset]");
  if (reset) {
    var p = pickerParts(reset.getAttribute("data-picker-reset"));
    if (!p) return;
    p.input.value = "";
    p.input.dispatchEvent(new Event("change", { bubbles: true }));
    p.card.hidden = true;
    p.search.hidden = false;
    p.query.focus();
  }
});

// Compteurs de la fiche ticket (HH:MM:SS, secondes ouvrées) : le serveur donne la valeur au
// chargement ; elle avance jusqu'à la fin de la plage ouvrée en cours (data-tick-until).
function tickCounters() {
  var now = Date.now();
  document.querySelectorAll("[data-counter]").forEach(function (el) {
    if (!el.hasAttribute("data-tick-until")) return;
    if (!el._loadedAt) el._loadedAt = now;
    var until = Date.parse(el.getAttribute("data-tick-until"));
    var s = Number(el.getAttribute("data-counter")) + Math.floor((Math.min(now, until) - el._loadedAt) / 1000);
    var pad = function (n) { return String(n).padStart(2, "0"); };
    el.textContent = pad(Math.floor(s / 3600)) + ":" + pad(Math.floor(s / 60) % 60) + ":" + pad(s % 60);
  });
}
setInterval(tickCounters, 1000);
document.addEventListener("DOMContentLoaded", tickCounters);
document.addEventListener("htmx:afterSwap", tickCounters);

// Éditeur enrichi (core/partials/rich_editor.html) : images collées, glissées ou insérées.
// Les images sont intégrées en data: et converties en pièces jointes par le serveur.
var RICH_TYPES = ["image/png", "image/jpeg", "image/gif", "image/webp"];
var RICH_MAX_BYTES = 10 * 1024 * 1024;
var RICH_BLOCKS = /^(P|DIV|LI|TR|H[1-6]|BLOCKQUOTE|PRE|UL|OL|TABLE|SECTION|ARTICLE|HEADER|FOOTER|DL|DT|DD|FIGURE|FIGCAPTION|ADDRESS|HR)$/;
var RICH_SKIP = /^(SCRIPT|STYLE|HEAD|TITLE|META|LINK|TEMPLATE|NOSCRIPT|OBJECT|IFRAME|SVG)$/;

// Contenu collé (HTML) → suite de textes et d'images, sans mise en forme : les paragraphes et
// retours à la ligne sont conservés, le reste du HTML est ignoré.
function richTokens(html) {
  var doc = new DOMParser().parseFromString(html, "text/html");
  var tokens = [];
  function push(text) {
    if (typeof tokens[tokens.length - 1] === "string") tokens[tokens.length - 1] += text;
    else tokens.push(text);
  }
  function walk(node) {
    if (node.nodeType === 3) { push(node.data.replace(/[\s\u00a0]+/g, " ")); return; }
    if (node.nodeType !== 1 || RICH_SKIP.test(node.tagName)) return;
    var tag = node.tagName;
    if (tag === "BR") { push("\n"); return; }
    if (tag === "IMG") { tokens.push({ src: node.getAttribute("src") || "", alt: node.getAttribute("alt") || "" }); return; }
    if (tag === "TD" || tag === "TH") push(" ");
    var block = RICH_BLOCKS.test(tag);
    if (block) push("\n");
    Array.prototype.forEach.call(node.childNodes, walk);
    if (block) push("\n");
  }
  walk(doc.body);
  tokens = tokens.map(function (token) {
    return typeof token !== "string" ? token
      : token.replace(/ *\n */g, "\n").replace(/ {2,}/g, " ").replace(/\n{3,}/g, "\n\n");
  });
  if (typeof tokens[0] === "string") tokens[0] = tokens[0].replace(/^\s+/, "");
  var last = tokens.length - 1;
  if (typeof tokens[last] === "string") tokens[last] = tokens[last].replace(/\s+$/, "");
  return tokens.filter(function (token) { return token !== ""; });
}

// Texte collé → nœuds texte séparés par de vrais <br> : un « \n » littéral serait ignoré à
// l'affichage de la note enregistrée et dans l'e-mail envoyé au demandeur.
function richTextFragment(text) {
  var fragment = document.createDocumentFragment();
  String(text).replace(/\r\n?/g, "\n").split("\n").forEach(function (line, index) {
    if (index) fragment.appendChild(document.createElement("br"));
    if (line) fragment.appendChild(document.createTextNode(line));
  });
  return fragment;
}

function richReadFile(file) {
  return new Promise(function (resolve) {
    if (RICH_TYPES.indexOf(file.type) === -1 || file.size > RICH_MAX_BYTES) { resolve(null); return; }
    var reader = new FileReader();
    reader.onload = function () { resolve(reader.result); };
    reader.onerror = function () { resolve(null); };
    reader.readAsDataURL(file);
  });
}

function richDataUrl(src) {
  var data = /^data:(image\/[a-z0-9.+-]+);base64,/i.exec(src || "");
  return data && RICH_TYPES.indexOf(data[1].toLowerCase()) !== -1 && src.length * 0.75 <= RICH_MAX_BYTES;
}
function richCsrf() {
  try { return JSON.parse(document.body.getAttribute("hx-headers") || "{}")["X-CSRFToken"] || ""; }
  catch (e) { return ""; }
}

// Image d'un contenu collé en data: ; dans l'ordre : data: reprise telle quelle, image de
// l'ITSM lue par le navigateur, image d'un autre site téléchargée par le serveur (le navigateur
// n'a pas le droit de la lire, ex. Atera), sinon image fournie à part par le presse-papiers.
function richImageData(src, spareFiles, remoteUrl) {
  if (/^data:/i.test(src)) return Promise.resolve(richDataUrl(src) ? src : null);
  function spare() { return spareFiles.length ? richReadFile(spareFiles.shift()) : Promise.resolve(null); }
  var url;
  try { url = new URL(src, window.location.href); } catch (e) { return spare(); }
  if (!/^https?:$/.test(url.protocol)) return spare();  // fichier local, cid: d'Outlook…
  var attempt;
  if (url.origin === window.location.origin) {
    attempt = fetch(url.href, { credentials: "same-origin" })
      .then(function (response) { if (!response.ok) throw new Error(); return response.blob(); })
      .then(richReadFile);
  } else if (remoteUrl) {
    var body = new FormData();
    body.append("url", url.href);
    attempt = fetch(remoteUrl, { method: "POST", body: body, credentials: "same-origin",
                                 headers: { "X-CSRFToken": richCsrf() } })
      .then(function (response) { return response.ok ? response.json() : null; })
      .then(function (json) { return json && richDataUrl(json.data_url) ? json.data_url : null; });
  } else {
    attempt = Promise.resolve(null);
  }
  return attempt.catch(function () { return null; })
    .then(function (result) { return result || spare(); });
}

function richInit(root) {
  (root || document).querySelectorAll("[data-rich-editor]:not([data-ready])").forEach(function (box) {
    box.setAttribute("data-ready", "");
    var source = box.querySelector("textarea");
    var hidden = box.querySelector('input[type="hidden"]');
    var area = box.querySelector(".rich-area");
    var toolbar = box.querySelector(".rich-toolbar");
    var picker = box.querySelector("[data-rich-file]");
    var error = box.querySelector(".rich-error");
    if (!source || !hidden || !area) return;

    var initial = box.querySelector("template[data-rich-initial]");
    if (initial) area.innerHTML = initial.innerHTML;  // contenu enregistré, assaini par le serveur
    else area.textContent = source.value;  // texte déjà saisi (réaffichage après erreur)
    var label = box.querySelector('label[for="' + source.id + '"]');
    if (label) label.removeAttribute("for");  // le libellé désigne désormais la zone éditable
    source.hidden = true;
    source.removeAttribute("required");
    area.hidden = false;
    toolbar.hidden = false;

    function sync() {
      hidden.value = area.querySelector("img") || area.textContent.trim() ? area.innerHTML : "";
      source.value = area.innerText;
    }
    function fail(message) {
      error.textContent = message;
      error.hidden = false;
      setTimeout(function () { error.hidden = true; }, 6000);
    }
    function insertNode(node) {
      var last = node.nodeType === 11 ? node.lastChild : node;  // fragment : curseur après son contenu
      if (!last) return;
      var selection = window.getSelection();
      if (selection.rangeCount && area.contains(selection.getRangeAt(0).commonAncestorContainer)) {
        var range = selection.getRangeAt(0);
        range.deleteContents();
        range.insertNode(node);
        range.setStartAfter(last);
        range.collapse(true);
        selection.removeAllRanges();
        selection.addRange(range);
      } else {
        area.appendChild(node);
      }
      sync();
    }
    function insertImages(files) {
      Array.prototype.forEach.call(files, function (file) {
        if (RICH_TYPES.indexOf(file.type) === -1) { fail(file.name + " : seules les images PNG, JPEG, GIF et WebP sont acceptées."); return; }
        if (file.size > RICH_MAX_BYTES) { fail(file.name + " : image trop lourde (10 Mo maximum)."); return; }
        var reader = new FileReader();
        reader.onload = function () {
          var img = document.createElement("img");
          img.src = reader.result;
          img.alt = file.name || "Image collée";
          insertNode(img);
        };
        reader.readAsDataURL(file);
      });
    }

    // Texte et images collés ensemble (page web, e-mail, autre ticket…) : le texte est repris
    // sans mise en forme et chaque image est intégrée à sa place.
    function insertMixed(tokens, spareFiles) {
      var fragment = document.createDocumentFragment();
      var pending = [];
      tokens.forEach(function (token) {
        if (typeof token === "string") { fragment.appendChild(richTextFragment(token)); return; }
        var slot = document.createElement("span");
        slot.className = "rich-pending";
        slot.textContent = "[image en cours de copie…]";
        fragment.appendChild(slot);
        pending.push({ slot: slot, token: token });
      });
      insertNode(fragment);
      var missing = 0;
      var chain = Promise.resolve();
      pending.forEach(function (item) {  // une à une : l'ordre des images de secours est garanti
        chain = chain.then(function () {
          return richImageData(item.token.src, spareFiles, box.getAttribute("data-remote-image"));
        }).then(function (src) {
          if (src) {
            var img = document.createElement("img");
            img.src = src;
            img.alt = item.token.alt || "Image collée";
            item.slot.replaceWith(img);
          } else {
            missing += 1;
            item.slot.remove();
          }
        });
      });
      chain.then(function () {
        sync();
        if (missing) {
          fail(missing > 1
            ? missing + " images n'ont pas pu être copiées (image protégée ou fichier local) : copiez-les puis collez-les une par une, ou utilisez « Insérer une image »."
            : "1 image n'a pas pu être copiée (image protégée ou fichier local) : copiez-la puis collez-la seule, ou utilisez « Insérer une image ».");
        }
      });
    }

    area.addEventListener("input", sync);
    area.addEventListener("paste", function (event) {
      var data = event.clipboardData;
      if (!data) return;
      var images = Array.prototype.filter.call(data.files || [], function (f) { return f.type.indexOf("image/") === 0; });
      var html = data.getData("text/html");
      event.preventDefault();
      var tokens = html && /<img[\s>]/i.test(html) ? richTokens(html) : [];
      if (tokens.some(function (t) { return typeof t !== "string"; })) { insertMixed(tokens, images); return; }
      if (images.length) { insertImages(images); return; }
      // Texte collé sans mise en forme (évite le HTML parasite des traitements de texte).
      insertNode(richTextFragment(data.getData("text/plain")));
    });
    area.addEventListener("dragover", function (event) { event.preventDefault(); });
    area.addEventListener("drop", function (event) {
      if (!event.dataTransfer || !event.dataTransfer.files.length) return;
      event.preventDefault();
      insertImages(event.dataTransfer.files);
    });
    box.querySelector("[data-rich-insert]").addEventListener("click", function () { picker.click(); });
    picker.addEventListener("change", function () { insertImages(picker.files); picker.value = ""; area.focus(); });
    var form = box.closest("form");
    if (form) form.addEventListener("submit", sync);
    sync();
  });
}
document.addEventListener("DOMContentLoaded", function () { richInit(document); });
document.addEventListener("htmx:load", function (event) { richInit(event.target); });

// Panneau dépliable (ex. formulaire de résolution de la fiche ticket).
document.addEventListener("click", function (event) {
  var toggle = event.target.closest("[data-toggle-panel]");
  if (!toggle) return;
  var panel = document.getElementById(toggle.getAttribute("data-toggle-panel"));
  if (!panel) return;
  panel.hidden = !panel.hidden;
  document.querySelectorAll('[aria-controls="' + panel.id + '"]').forEach(function (b) {
    b.setAttribute("aria-expanded", String(!panel.hidden));
  });
  if (!panel.hidden) {
    var first = panel.querySelector(".rich-area:not([hidden]), textarea:not([hidden]), input:not([type=hidden]):not([hidden]), select");
    if (first) first.focus();
  }
});

// Zone de réponse : l'aide et le libellé du bouton suivent le choix réponse / note interne.
document.addEventListener("change", function (event) {
  var radio = event.target.closest("[data-composer] input[type=radio]");
  if (!radio) return;
  var form = radio.closest("[data-composer]");
  var choice = radio.parentElement.querySelector("[data-hint]");
  if (!choice) return;
  form.querySelector("[data-composer-hint]").textContent = choice.getAttribute("data-hint");
  form.querySelector("[data-composer-submit]").textContent = choice.getAttribute("data-submit");
  var cc = form.querySelector("[data-cc]");
  if (cc) cc.hidden = radio.value !== "externe";
});

// Copie d'une réponse au demandeur (FR-014h) : une puce par adresse, chacune avec son champ
// caché « cc ». Suggestions de l'annuaire (HTMX) ou adresse tapée telle quelle.
var CC_EMAIL = /^[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+$/;
function ccAdd(field, email) {
  email = (email || "").trim().toLowerCase();
  if (!CC_EMAIL.test(email)) return false;
  var chips = field.querySelector("[data-cc-chips]");
  var exists = Array.prototype.some.call(chips.querySelectorAll('input[name="cc"]'), function (i) { return i.value === email; });
  if (!exists) {
    var li = document.createElement("li");
    li.className = "cc-chip";
    var input = document.createElement("input");
    input.type = "hidden"; input.name = "cc"; input.value = email;
    var label = document.createElement("span");
    label.textContent = email;
    var remove = document.createElement("button");
    remove.type = "button"; remove.setAttribute("data-cc-remove", "");
    remove.setAttribute("aria-label", "Retirer " + email + " de la copie");
    remove.textContent = "×";
    li.append(input, label, remove);
    chips.appendChild(li);
  }
  var search = field.querySelector("#cc-search");
  search.value = "";
  field.querySelector("#cc-results").innerHTML = "";
  return true;
}
document.addEventListener("click", function (event) {
  var add = event.target.closest("[data-cc-add]");
  if (add) {
    var field = add.closest("[data-cc]");
    ccAdd(field, add.getAttribute("data-cc-add"));
    field.querySelector("#cc-search").focus();
    return;
  }
  var remove = event.target.closest("[data-cc-remove]");
  if (remove) {
    var box = remove.closest("[data-cc]");
    remove.closest(".cc-chip").remove();
    box.querySelector("#cc-search").focus();
  }
});
document.addEventListener("keydown", function (event) {
  var search = event.target.closest && event.target.closest("#cc-search");
  if (!search) return;
  var field = search.closest("[data-cc]");
  var results = field.querySelectorAll("[data-cc-add]");
  if (event.key === "Enter" || event.key === "," || event.key === ";") {
    event.preventDefault(); // jamais d'envoi de la réponse depuis ce champ
    if (!ccAdd(field, search.value) && event.key === "Enter" && results.length) results[0].click();
  } else if (event.key === "Backspace" && !search.value) {
    var chips = field.querySelectorAll(".cc-chip");
    if (chips.length) chips[chips.length - 1].remove();
  } else if (event.key === "Escape") {
    field.querySelector("#cc-results").innerHTML = "";
  } else if (event.key === "ArrowDown" && results.length) {
    event.preventDefault();
    results[0].focus();
  }
});
document.addEventListener("keydown", function (event) {
  var item = event.target.closest && event.target.closest("[data-cc-add]");
  if (!item || (event.key !== "ArrowDown" && event.key !== "ArrowUp" && event.key !== "Escape")) return;
  event.preventDefault();
  var field = item.closest("[data-cc]");
  var items = Array.prototype.slice.call(field.querySelectorAll("[data-cc-add]"));
  var index = items.indexOf(item) + (event.key === "ArrowDown" ? 1 : -1);
  if (event.key === "Escape" || index < 0) field.querySelector("#cc-search").focus();
  else if (items[index]) items[index].focus();
});
// Une adresse tapée sans Entrée n'est pas perdue à l'envoi.
document.addEventListener("submit", function (event) {
  var field = event.target.querySelector && event.target.querySelector("[data-cc]");
  if (field && !field.hidden) ccAdd(field, field.querySelector("#cc-search").value);
}, true);

// Catégorie et outil liés (FR-017a) : la liste des outils se réduit à la branche de la
// catégorie choisie (ses parentes et ses sous-catégories ; outils sans catégorie toujours
// proposés). Choisir un outil complète la catégorie, ou la précise si elle est plus large.
function catalogLineage(categorySelect, id) {
  var ids = [];
  while (id && ids.indexOf(id) === -1) {
    ids.push(id);
    var option = categorySelect.querySelector('option[value="' + id + '"]');
    id = option ? option.getAttribute("data-parent") : null;
  }
  return ids;
}
function catalogFits(categorySelect, categoryId, toolOption) {
  var domain = toolOption.getAttribute("data-category");
  if (!categoryId || !domain) return true;
  return catalogLineage(categorySelect, categoryId).indexOf(domain) !== -1 ||
    catalogLineage(categorySelect, domain).indexOf(categoryId) !== -1;
}
function catalogPair(element) {
  var form = element.closest("form");
  var category = form && form.querySelector('select[data-catalog="category"]');
  var tool = form && form.querySelector('select[data-catalog="tool"]');
  return category && tool ? { category: category, tool: tool } : null;
}
// keepSelected : au chargement, un ticket déjà incohérent garde son outil (pas d'effacement
// silencieux à l'enregistrement d'un autre champ).
function catalogFilter(pair, keepSelected) {
  var categoryId = pair.category.value;
  Array.prototype.forEach.call(pair.tool.options, function (option) {
    var hide = !catalogFits(pair.category, categoryId, option) && !(keepSelected && option.selected);
    option.hidden = hide;
    option.disabled = hide;
  });
  var selected = pair.tool.options[pair.tool.selectedIndex];
  if (selected && selected.disabled) pair.tool.value = "";
}
function catalogFill(pair) {
  var option = pair.tool.options[pair.tool.selectedIndex];
  var domain = option && option.getAttribute("data-category");
  if (domain && pair.tool.hasAttribute("data-catalog-fill") &&
      catalogLineage(pair.category, pair.category.value).indexOf(domain) === -1) {
    pair.category.value = domain;
  }
  catalogFilter(pair, false);
}
function catalogInit(root) {
  // Liste réaffichée après une création rapide : le nouvel élément sélectionné compte
  // comme un choix de l'utilisateur.
  var created = root.matches && root.matches(".quick-select") && root.querySelector(".quick-done");
  var select = created && root.querySelector("select[data-catalog]");
  var pair = select && catalogPair(select);
  if (pair) {
    if (select === pair.tool) catalogFill(pair); else catalogFilter(pair, false);
    return;
  }
  root.querySelectorAll('select[data-catalog="category"]').forEach(function (category) {
    var found = catalogPair(category);
    if (found) catalogFilter(found, true);
  });
}
document.addEventListener("DOMContentLoaded", function () { catalogInit(document); });
document.addEventListener("htmx:load", function (event) { catalogInit(event.target); });
document.addEventListener("change", function (event) {
  var select = event.target.closest && event.target.closest("select[data-catalog]");
  var pair = select && catalogPair(select);
  if (!pair) return;
  if (select === pair.tool) catalogFill(pair); else catalogFilter(pair, false);
});
// « Nouvel outil » : la catégorie de l'outil reprend celle choisie sur le ticket.
document.addEventListener("toggle", function (event) {
  var details = event.target;
  if (!details.open || !details.querySelector) return;
  var target = details.querySelector("select[data-tool-category]");
  var pair = target && !target.value && catalogPair(details);
  if (pair) target.value = pair.category.value;
}, true);

// Création rapide (catégorie, outil) : Entrée dans le panneau crée l'élément au lieu
// d'envoyer le formulaire de qualification qui l'englobe.
document.addEventListener("keydown", function (event) {
  if (event.key !== "Enter") return;
  var panel = event.target.closest("[data-quick-add]");
  if (!panel || event.target.tagName === "TEXTAREA") return;
  event.preventDefault();
  panel.querySelector("[data-quick-submit]").click();
});

// Mentions « @technicien » dans une note interne (FR-014d) : suggestions au fil de la frappe.
// Le choix insère « @Prénom Nom » en texte ; le serveur reconnaît la mention à l'enregistrement.
var mention = { menu: null, area: null, items: [], index: 0, ctx: null };

function mentionFold(text) {
  return text.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
}
function mentionPeople(area) {
  var form = area.closest("[data-composer]");
  var data = form && form.querySelector("#mentionable");
  try { return data ? JSON.parse(data.textContent) : []; } catch (e) { return []; }
}
function mentionAllowed(area) {
  var checked = area.closest("[data-composer]").querySelector('input[name="visibility"]:checked');
  return !checked || checked.value === "interne";
}
function mentionContext(area) {
  var selection = window.getSelection();
  if (!selection.rangeCount || !selection.isCollapsed) return null;
  var node = selection.anchorNode;
  if (!node || node.nodeType !== 3 || !area.contains(node)) return null;
  var before = node.textContent.slice(0, selection.anchorOffset);
  var match = before.match(/(?:^|[\s (])@([^\s @]{0,40})$/);
  if (!match) return null;
  return { node: node, start: selection.anchorOffset - match[1].length - 1, end: selection.anchorOffset, query: match[1] };
}
function mentionClose() {
  if (mention.menu) mention.menu.remove();
  if (mention.area) {
    mention.area.removeAttribute("aria-activedescendant");
    mention.area.setAttribute("aria-expanded", "false");
  }
  mention.menu = null; mention.items = []; mention.ctx = null;
}
function mentionRender() {
  mention.menu.querySelectorAll("[role=option]").forEach(function (li, i) {
    li.setAttribute("aria-selected", String(i === mention.index));
    if (i === mention.index) {
      mention.area.setAttribute("aria-activedescendant", li.id);
      li.scrollIntoView({ block: "nearest" });
    }
  });
}
function mentionOpen(area, ctx) {
  var query = mentionFold(ctx.query);
  var items = mentionPeople(area).filter(function (p) {
    var haystack = [p.name].concat(p.name.split(/[\s-]+/), [p.email.split("@")[0]]);
    return haystack.some(function (h) { return mentionFold(h).indexOf(query) === 0; });
  }).slice(0, 8);
  if (!items.length) { mentionClose(); return; }
  if (!mention.menu) {
    mention.menu = document.createElement("ul");
    mention.menu.className = "mention-menu";
    mention.menu.id = "mention-menu";
    mention.menu.setAttribute("role", "listbox");
    mention.menu.setAttribute("aria-label", "Techniciens à mentionner");
    area.parentElement.appendChild(mention.menu);
    area.setAttribute("aria-controls", "mention-menu");
    area.setAttribute("aria-expanded", "true");
  }
  mention.area = area; mention.items = items; mention.ctx = ctx; mention.index = 0;
  mention.menu.innerHTML = "";
  items.forEach(function (p, i) {
    var li = document.createElement("li");
    li.id = "mention-option-" + i;
    li.setAttribute("role", "option");
    li.textContent = p.name;
    if (p.email) {
      var email = document.createElement("span");
      email.className = "muted";
      email.textContent = p.email;
      li.appendChild(email);
    }
    li.addEventListener("mousedown", function (event) { event.preventDefault(); mentionChoose(i); });
    mention.menu.appendChild(li);
  });
  var caret = window.getSelection().getRangeAt(0).getBoundingClientRect();
  var box = area.parentElement.getBoundingClientRect();
  mention.menu.style.top = (caret.bottom ? caret.bottom - box.top + 4 : area.offsetTop + area.offsetHeight) + "px";
  mention.menu.style.left = Math.max(0, Math.min((caret.left || box.left) - box.left, box.width - 280)) + "px";
  mentionRender();
}
function mentionChoose(i) {
  var person = mention.items[i], ctx = mention.ctx, area = mention.area;
  if (!person || !ctx) return;
  var text = ctx.node.textContent;
  ctx.node.textContent = text.slice(0, ctx.start) + "@" + person.name + " " + text.slice(ctx.end);
  var range = document.createRange();
  range.setStart(ctx.node, ctx.start + person.name.length + 2);
  range.collapse(true);
  var selection = window.getSelection();
  selection.removeAllRanges();
  selection.addRange(range);
  mentionClose();
  area.dispatchEvent(new Event("input", { bubbles: true }));  // synchronise l'éditeur
}
document.addEventListener("input", function (event) {
  var area = event.target.closest && event.target.closest("[data-composer] .rich-area");
  if (!area) return;
  var ctx = mentionAllowed(area) && mentionContext(area);
  if (ctx) mentionOpen(area, ctx); else mentionClose();
});
document.addEventListener("keydown", function (event) {
  if (!mention.menu || event.target !== mention.area) return;
  if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    event.preventDefault();
    var n = mention.items.length;
    mention.index = (mention.index + (event.key === "ArrowDown" ? 1 : n - 1)) % n;
    mentionRender();
  } else if (event.key === "Enter" || event.key === "Tab") {
    event.preventDefault();
    mentionChoose(mention.index);
  } else if (event.key === "Escape") {
    event.preventDefault();
    mentionClose();
  }
});
document.addEventListener("focusout", function (event) {
  if (mention.menu && event.target === mention.area) mentionClose();
});
document.addEventListener("htmx:beforeSwap", mentionClose);

// Choix multiple avec recherche (FR-064c), ex. personnes d'une licence : la liste d'origine
// reste dans la page, masquée, et c'est elle qui est envoyée ; on affiche les éléments choisis
// en étiquettes et on trouve les autres en tapant leur nom ou leur texte secondaire (e-mail…).
var MULTI_PICK_LIMIT = 30;

function multiPickInit(root) {
  root.querySelectorAll("select[multiple][data-multi-pick]").forEach(function (select) {
    if (select.dataset.multiPickReady) return;
    select.dataset.multiPickReady = "1";
    var options = Array.prototype.slice.call(select.options);
    var text = function (o) { return mentionFold(o.text + " " + (o.dataset.detail || "")); };
    var box = document.createElement("div");
    box.className = "multi-pick";
    var chips = document.createElement("ul");
    chips.className = "multi-pick-chips";
    box.appendChild(chips);
    select.hidden = true;
    select.after(box);
    var input = null, menu = null, matches = [], active = 0;

    function renderChips() {
      chips.replaceChildren();
      var chosen = options.filter(function (o) { return o.selected; });
      chosen.forEach(function (o) {
        var chip = document.createElement("li");
        chip.className = "multi-pick-chip";
        chip.title = o.dataset.detail || "";
        chip.textContent = o.text;
        if (!select.disabled) {
          var remove = document.createElement("button");
          remove.type = "button";
          remove.textContent = "×";
          remove.setAttribute("aria-label", "Retirer " + o.text);
          remove.addEventListener("click", function () {
            o.selected = false;
            select.dispatchEvent(new Event("change", { bubbles: true }));
            renderChips();
            if (input) input.focus();
          });
          chip.appendChild(remove);
        }
        chips.appendChild(chip);
      });
      if (!chosen.length) {
        var empty = document.createElement("li");
        empty.className = "muted";
        empty.textContent = "Aucun élément choisi.";
        chips.appendChild(empty);
      }
    }
    renderChips();
    if (select.disabled) return;

    input = document.createElement("input");
    input.type = "search";
    input.className = "multi-pick-search";
    input.id = select.id + "_search";
    input.placeholder = select.dataset.placeholder || "Rechercher…";
    input.autocomplete = "off";
    input.setAttribute("role", "combobox");
    input.setAttribute("aria-autocomplete", "list");
    input.setAttribute("aria-expanded", "false");
    menu = document.createElement("ul");
    menu.className = "multi-pick-menu";
    menu.id = select.id + "_menu";
    menu.setAttribute("role", "listbox");
    menu.hidden = true;
    input.setAttribute("aria-controls", menu.id);
    box.prepend(input);
    box.insertBefore(menu, chips);
    var label = document.querySelector('label[for="' + select.id + '"]');
    if (label) label.htmlFor = input.id;

    function close() {
      menu.hidden = true;
      input.setAttribute("aria-expanded", "false");
      input.removeAttribute("aria-activedescendant");
    }
    function render() {
      menu.replaceChildren();
      if (!matches.length) {
        var none = document.createElement("li");
        none.className = "muted";
        none.textContent = "Aucun résultat.";
        menu.appendChild(none);
      }
      matches.forEach(function (o, i) {
        var item = document.createElement("li");
        item.id = menu.id + "_" + i;
        item.setAttribute("role", "option");
        item.setAttribute("aria-selected", i === active ? "true" : "false");
        var name = document.createElement("span");
        name.textContent = o.text;
        item.appendChild(name);
        if (o.dataset.detail) {
          var detail = document.createElement("span");
          detail.className = "muted";
          detail.textContent = o.dataset.detail;
          item.appendChild(detail);
        }
        item.addEventListener("mousedown", function (event) { event.preventDefault(); choose(i); });
        menu.appendChild(item);
      });
      if (matches[active]) input.setAttribute("aria-activedescendant", menu.id + "_" + active);
      menu.hidden = false;
      input.setAttribute("aria-expanded", "true");
      var current = menu.querySelector('[aria-selected="true"]');
      if (current) current.scrollIntoView({ block: "nearest" });
    }
    function search(showAll) {
      var words = mentionFold(input.value).split(/\s+/).filter(Boolean);
      if (!words.length && !showAll) { close(); return; }
      matches = options.filter(function (o) {
        if (o.selected) return false;
        var haystack = text(o);
        return words.every(function (w) { return haystack.indexOf(w) !== -1; });
      }).slice(0, MULTI_PICK_LIMIT);
      active = 0;
      render();
    }
    function choose(i) {
      var o = matches[i];
      if (!o) return;
      o.selected = true;
      select.dispatchEvent(new Event("change", { bubbles: true }));
      input.value = "";
      close();
      renderChips();
      input.focus();
    }
    input.addEventListener("input", function () { search(false); });
    input.addEventListener("keydown", function (event) {
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        if (menu.hidden) { search(true); return; }
        var n = matches.length;
        if (!n) return;
        active = (active + (event.key === "ArrowDown" ? 1 : n - 1)) % n;
        render();
      } else if (event.key === "Enter") {
        if (menu.hidden) return;
        event.preventDefault();  // choisir, pas envoyer le formulaire
        choose(active);
      } else if (event.key === "Escape" && !menu.hidden) {
        event.preventDefault();
        close();
      }
    });
    input.addEventListener("blur", close);
  });
}
document.addEventListener("DOMContentLoaded", function () { multiPickInit(document); });
document.addEventListener("htmx:load", function (event) { multiPickInit(event.target); });

// « Ajouter une personne » d'une licence (FR-064c) : Entrée prend la première suggestion,
// les flèches parcourent la liste, Échap ou un clic ailleurs la referme.
function peopleAddParts(target) {
  var box = target.closest && target.closest(".people-add");
  if (!box) return null;
  return {
    box: box,
    input: box.querySelector('input[type="search"]'),
    results: box.querySelector("#people-add-results"),
    items: Array.prototype.slice.call(box.querySelectorAll(".people-add-result")),
  };
}
document.addEventListener("keydown", function (event) {
  var parts = peopleAddParts(event.target);
  if (!parts) return;
  var i = parts.items.indexOf(event.target);
  if (event.key === "Enter" && event.target === parts.input) {
    if (parts.items.length) { event.preventDefault(); parts.items[0].click(); }
  } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    if (!parts.items.length) return;
    event.preventDefault();
    var next = event.key === "ArrowDown" ? i + 1 : i - 1;
    if (next < 0) parts.input.focus();
    else parts.items[Math.min(next, parts.items.length - 1)].focus();
  } else if (event.key === "Escape") {
    parts.results.replaceChildren();
    parts.input.focus();
  }
});
document.addEventListener("mousedown", function (event) {
  if (event.target.closest(".people-add-result")) event.preventDefault();  // garde le focus
});
document.addEventListener("focusout", function (event) {
  var parts = peopleAddParts(event.target);
  if (parts && !parts.box.contains(event.relatedTarget)) parts.results.replaceChildren();
});

// Alertes de nouveaux tickets (FR-084) : son + notification système pour chaque ticket reçu par
// e-mail ou par l'agent. Un seul onglet interroge le serveur à la fois (verrou en localStorage).
// Centre de notifications (FR-084a) : le bouton « Notifications » de l'en-tête ouvre la liste des
// derniers tickets reçus (non lus en tête, pastille partagée entre onglets) et porte
// l'interrupteur qui coupe ou rétablit les alertes et autorise les notifications Windows.
(function () {
  var root = document.querySelector("[data-notifs]");
  if (!root) return;
  var button = root.querySelector("[data-notifs-toggle]");
  var panel = root.querySelector(".notif-panel");
  var list = root.querySelector("[data-notifs-list]");
  var toggle = root.querySelector("[data-alerts-switch]");
  var permission = root.querySelector("[data-alerts-permission]");
  var badge = root.querySelector("[data-notifs-count]");
  var badgeLabel = root.querySelector("[data-notifs-count-label]");
  var URL_ALERTS = root.getAttribute("data-alerts-url");
  var URL_PANEL = root.getAttribute("data-panel-url");
  var URL_SEEN = root.getAttribute("data-seen-url");
  var EVERY = 30000;
  var STALE = 5 * 60000; // au-delà, on repart du dernier ticket sans rejouer l'arriéré
  var KEY = { on: "itsm.alertes", last: "itsm.alertes.dernier", poll: "itsm.alertes.releve",
              unread: "itsm.alertes.nonlus", movements: "itsm.alertes.dossiers" };
  var store = {
    get: function (k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set: function (k, v) { try { localStorage.setItem(k, v); } catch (e) { /* stockage indisponible */ } },
  };
  var canNotify = "Notification" in window && window.isSecureContext;
  var audio = null;

  function enabled() { return store.get(KEY.on) !== "off"; }
  function pending() { return enabled() && canNotify && Notification.permission === "default"; }

  function render() {
    var on = enabled();
    button.setAttribute("data-sound", !on ? "off" : pending() ? "pending" : "on");
    button.title = !on ? "Alertes coupées. Cliquez pour voir les derniers tickets reçus."
      : pending() ? "Notifications Windows à autoriser. Cliquez pour voir les derniers tickets reçus."
      : "Derniers tickets reçus par e-mail ou par l'agent.";
    toggle.checked = on;
    permission.hidden = !pending();
  }

  function showUnread(count) {
    count = Math.max(0, Number(count) || 0);
    badge.hidden = count === 0;
    badge.textContent = count > 99 ? "99+" : String(count);
    badgeLabel.textContent = count ? ", " + count + " non lue" + (count > 1 ? "s" : "") : "";
  }
  function setUnread(count) {
    showUnread(count);
    store.set(KEY.unread, String(count)); // les autres onglets suivent (événement storage)
  }
  window.addEventListener("storage", function (event) {
    if (event.key === KEY.unread) showUnread(event.newValue);
    if (event.key === KEY.on) render();
  });

  // Les navigateurs n'autorisent le son qu'après une interaction avec la page.
  function unlock() {
    var Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return Promise.resolve();
    if (!audio) audio = new Ctx();
    return audio.state === "suspended" ? audio.resume() : Promise.resolve();
  }
  ["pointerdown", "keydown"].forEach(function (type) {
    document.addEventListener(type, unlock, { once: true, capture: true });
  });

  function chime() {
    if (!audio || audio.state !== "running") return false;
    var t = audio.currentTime;
    [[784, 0], [1175, 0.16]].forEach(function (note) {
      var osc = audio.createOscillator(), gain = audio.createGain(), start = t + note[1];
      osc.type = "sine";
      osc.frequency.value = note[0];
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.exponentialRampToValueAtTime(0.3, start + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.7);
      osc.connect(gain).connect(audio.destination);
      osc.start(start);
      osc.stop(start + 0.75);
    });
    return true;
  }

  function notify(title, body, url, tag, silent) {
    if (!canNotify || Notification.permission !== "granted") return;
    var n = new Notification(title, { body: body, tag: tag, silent: silent, icon: document.querySelector('link[rel="icon"]').href });
    n.onclick = function () { window.focus(); window.location.href = url; n.close(); };
  }

  function announce(data) {
    var played = chime();
    if (data.count > data.tickets.length) {
      notify(data.count + " nouveaux tickets", data.tickets.map(function (t) { return t.reference + " · " + t.title; }).join("\n"),
        data.list_url, "itsm-nouveaux", played);
      return played;
    }
    data.tickets.forEach(function (t) {
      notify(t.reference + " · " + t.title, t.requester ? "De " + t.requester : "Nouveau ticket", t.url, "itsm-" + t.reference, played);
    });
    return played;
  }

  function announceMovements(items, alreadyRang) {
    var played = alreadyRang || chime();
    items.forEach(function (d) { notify(d.title, d.body, d.url, d.tag, played); });
  }

  function poll() {
    var now = Date.now();
    var lastPoll = Number(store.get(KEY.poll)) || 0;
    if (now - lastPoll < EVERY - 2000) return; // un autre onglet vient de relever
    store.set(KEY.poll, String(now));
    var last = store.get(KEY.last), lastMovement = store.get(KEY.movements);
    var recent = now - lastPoll < STALE;
    var fresh = last !== null && recent, freshMovements = lastMovement !== null && recent;
    var query = [];
    if (fresh) query.push("apres=" + encodeURIComponent(last));
    if (freshMovements) query.push("dossiers_apres=" + encodeURIComponent(lastMovement));
    fetch(URL_ALERTS + (query.length ? "?" + query.join("&") : ""), {
      headers: { Accept: "application/json" }, credentials: "same-origin",
    }).then(function (response) {
      if (response.redirected || response.status === 403) throw new Error("session"); // déconnecté
      if (!response.ok) throw new Error("serveur");
      return response.json();
    }).then(function (data) {
      store.set(KEY.last, String(data.last));
      store.set(KEY.movements, String(data.dossiers_last));
      if (typeof data.unread === "number") setUnread(data.unread);
      var newTickets = fresh && data.tickets.length > 0;
      var newMovements = freshMovements && data.dossiers.length > 0;
      if (enabled()) {
        var rang = newTickets ? announce(data) : false;
        // Arrivées et départs à gérer (FR-098) : un seul son si des tickets viennent d'en jouer un.
        if (newMovements) announceMovements(data.dossiers, rang);
      }
      if ((newTickets || newMovements) && !panel.hidden) load(); // le panneau ouvert se met à jour
    }).catch(function (error) {
      if (error.message === "session") clearInterval(timer); // le réseau, lui, peut revenir
    });
  }

  // Panneau : chargé à chaque ouverture ; les tickets affichés sont alors marqués comme lus
  // (ils restent signalés « nouveau » tant que le panneau est ouvert).
  function load() {
    return fetch(URL_PANEL, { credentials: "same-origin" }).then(function (response) {
      if (!response.ok) throw new Error();
      return response.text();
    }).then(function (html) {
      list.innerHTML = html;
      var shown = list.querySelector("[data-notif-last]");
      if (!shown || !list.querySelector(".is-unread")) return;
      var body = new FormData();
      body.append("jusqu_a", shown.getAttribute("data-notif-last"));
      body.append("dossiers_jusqu_a", shown.getAttribute("data-notif-last-movement") || "0");
      return fetch(URL_SEEN, { method: "POST", body: body, credentials: "same-origin",
                               headers: { "X-CSRFToken": richCsrf() } })
        .then(function (response) { return response.ok ? response.json() : null; })
        .then(function (data) { if (data) setUnread(data.unread); });
    }).catch(function () {
      list.innerHTML = '<p class="notif-empty">Impossible de charger les notifications. Réessayez dans un instant.</p>';
    });
  }

  function open() {
    panel.hidden = false;
    button.setAttribute("aria-expanded", "true");
    render();
    load();
  }
  function close(refocus) {
    if (panel.hidden) return;
    panel.hidden = true;
    button.setAttribute("aria-expanded", "false");
    if (refocus) button.focus();
  }

  button.addEventListener("click", function () {
    if (panel.hidden) open(); else close(false);
  });
  document.addEventListener("click", function (event) {
    if (!root.contains(event.target)) close(false);
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && !panel.hidden) close(true);
  });

  toggle.addEventListener("change", function () {
    store.set(KEY.on, toggle.checked ? "on" : "off");
    if (toggle.checked) {
      unlock().then(chime); // son de test
      if (pending()) Notification.requestPermission().then(render);
    }
    render();
  });
  root.querySelector("[data-alerts-allow]").addEventListener("click", function () {
    unlock().then(chime);
    Notification.requestPermission().then(render);
  });

  render();
  var timer = setInterval(poll, EVERY + Math.floor(Math.random() * 3000));
  poll();
})();

// Bouton « Haut de page » : visible après un défilement d'un écran environ.
(function () {
  function backToTop() { return document.querySelector("[data-back-to-top]"); }
  function toggle() {
    var button = backToTop();
    if (button) button.hidden = window.scrollY < Math.max(400, window.innerHeight * 0.8);
  }
  window.addEventListener("scroll", toggle, { passive: true });
  document.addEventListener("DOMContentLoaded", toggle);
  document.addEventListener("click", function (event) {
    if (!event.target.closest("[data-back-to-top]")) return;
    var still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollTo({ top: 0, behavior: still ? "auto" : "smooth" });
    var main = document.getElementById("contenu");
    if (main) { main.setAttribute("tabindex", "-1"); main.focus({ preventScroll: true }); }
  });
})();

// Retour arrière : une page restaurée depuis la mémoire du navigateur est rechargée, pour
// afficher l'état à jour (affectation, statut…) et non la copie d'avant la navigation.
window.addEventListener("pageshow", function (event) {
  if (event.persisted) window.location.reload();
});

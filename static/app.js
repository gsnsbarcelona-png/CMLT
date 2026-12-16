const TWEET_CHAR_LIMIT = 280;
const URL_PLACEHOLDER_LEN = 23;
const URL_PATTERN = /https?:\/\/\S+/g;

// Mismo conteo que app/services/char_count.py (reglas de X, twitter-text v3):
// emojis y secuencias de emoji cuentan 2; latin/puntuacion habitual 1; el
// resto (CJK, simbolos, "…") 2; cada URL 23.
const WEIGHT_ONE_RANGES = [[0x0000, 0x10ff], [0x2000, 0x200d], [0x2010, 0x201f], [0x2032, 0x2037]];

function isEmojiStart(cp) {
  return (
    (cp >= 0x1f000 && cp <= 0x1faff) ||
    (cp >= 0x2600 && cp <= 0x27bf) ||
    (cp >= 0x2b00 && cp <= 0x2bff) ||
    (cp >= 0x2300 && cp <= 0x23ff) ||
    cp === 0x3030 || cp === 0x303d || cp === 0x3297 || cp === 0x3299
  );
}

function isEmojiModifier(cp) {
  return cp === 0xfe0f || (cp >= 0x1f3fb && cp <= 0x1f3ff) || (cp >= 0xe0020 && cp <= 0xe007f) || cp === 0x20e3;
}

function weightedLength(text) {
  const cps = Array.from(text.normalize("NFC"), (c) => c.codePointAt(0));
  let total = 0;
  let i = 0;
  while (i < cps.length) {
    const cp = cps[i];
    if ("0123456789#*".includes(String.fromCodePoint(cp))) {
      let j = i + 1;
      if (cps[j] === 0xfe0f) j += 1;
      if (cps[j] === 0x20e3) {
        total += 2;
        i = j + 1;
        continue;
      }
    }
    if (isEmojiStart(cp)) {
      i += 1;
      if (cp >= 0x1f1e6 && cp <= 0x1f1ff && cps[i] >= 0x1f1e6 && cps[i] <= 0x1f1ff) i += 1;
      while (i < cps.length) {
        if (isEmojiModifier(cps[i])) i += 1;
        else if (cps[i] === 0x200d && i + 1 < cps.length) i += 2;
        else break;
      }
      total += 2;
      continue;
    }
    total += WEIGHT_ONE_RANGES.some(([a, b]) => cp >= a && cp <= b) ? 1 : 2;
    i += 1;
  }
  return total;
}

function countChars(text) {
  const urls = text.match(URL_PATTERN) || [];
  const withoutUrls = text.replace(URL_PATTERN, "");
  return weightedLength(withoutUrls) + urls.length * URL_PLACEHOLDER_LEN;
}

// Aviso de "servidor despertando": en el plan gratuito de Render el servicio
// se duerme y la primera peticion puede tardar hasta un minuto. Si algo lleva
// mas de 4 s se muestra un aviso (en vez de parecer que la app esta colgada).
let pendingRequests = 0;
let slowNoticeTimer = null;

function noteRequestStart() {
  pendingRequests += 1;
  if (!slowNoticeTimer) {
    slowNoticeTimer = setTimeout(() => {
      const el = document.getElementById("slow-notice");
      if (el && pendingRequests > 0) el.hidden = false;
    }, 4000);
  }
}

function noteRequestEnd() {
  pendingRequests = Math.max(0, pendingRequests - 1);
  if (pendingRequests === 0) {
    clearTimeout(slowNoticeTimer);
    slowNoticeTimer = null;
    const el = document.getElementById("slow-notice");
    if (el) el.hidden = true;
  }
}

async function api(path, options = {}) {
  noteRequestStart();
  try {
    return await apiRequest(path, options);
  } finally {
    noteRequestEnd();
  }
}

const COMPOSE_DRAFT_KEY = "compose-draft-before-login";

async function apiRequest(path, options) {
  // Con FormData (subida de imagen) el navegador pone el Content-Type con su
  // boundary; forzar JSON rompe la subida.
  const headers = options.body instanceof FormData ? {} : { "Content-Type": "application/json" };
  const res = await fetch(path, { headers, ...options });
  const isJson = res.status !== 204 && res.headers.get("content-type")?.includes("application/json");
  const body = isJson ? await res.json().catch(() => null) : null;
  if (res.status === 401) {
    // Sesion expirada (solo pasa con APP_PASSWORD configurada). Lo que se
    // estaba escribiendo se guarda para recuperarlo al volver a entrar.
    try {
      const text = document.getElementById("compose-content")?.value;
      if (text && text.trim()) sessionStorage.setItem(COMPOSE_DRAFT_KEY, text);
    } catch (e) {
      // sin sessionStorage (modo privado): se pierde, como antes
    }
    window.location.replace("/login");
    throw new Error("Sesión expirada.");
  }
  if (!res.ok) {
    const message = body?.detail || `Error ${res.status}`;
    throw new Error(message);
  }
  return body;
}

// Avisos no bloqueantes (sustituyen a alert). Region aria-live, se cierran solos.
// La region aria-live se crea al cargar (no con el primer aviso): si nace
// junto con el mensaje, los lectores de pantalla suelen perder ese primero.
function ensureToastHost() {
  let host = document.getElementById("toast-container");
  if (!host) {
    host = document.createElement("div");
    host.id = "toast-container";
    host.className = "toast-container";
    host.setAttribute("role", "status");
    host.setAttribute("aria-live", "polite");
    document.body.appendChild(host);
  }
  return host;
}

function toast(message, variant = "info") {
  const host = ensureToastHost();
  const el = document.createElement("div");
  el.className = `toast toast-${["error", "success"].includes(variant) ? variant : "info"}`;
  el.textContent = message;
  host.appendChild(el);
  const remove = () => el.remove();
  setTimeout(remove, 4000);
  el.addEventListener("click", remove);
}

// Dialogo de confirmacion (sustituye a confirm). Devuelve Promise<boolean>.
function confirmDialog(message) {
  return new Promise((resolve) => {
    const previous = document.activeElement;
    const dialog = document.createElement("dialog");
    dialog.className = "confirm-dialog";
    dialog.setAttribute("aria-labelledby", "confirm-dialog-msg");
    const p = document.createElement("p");
    p.id = "confirm-dialog-msg";
    p.textContent = message;
    const actions = document.createElement("div");
    actions.className = "confirm-actions";
    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "secondary";
    cancelBtn.textContent = "Cancelar";
    const okBtn = document.createElement("button");
    okBtn.type = "button";
    okBtn.className = "confirm-ok";
    okBtn.textContent = "Aceptar";
    actions.append(cancelBtn, okBtn);
    dialog.append(p, actions);
    document.body.appendChild(dialog);

    let done = false;
    const finish = (value) => {
      if (done) return;
      done = true;
      if (dialog.open && typeof dialog.close === "function") dialog.close();
      dialog.remove();
      if (previous && typeof previous.focus === "function") previous.focus();
      resolve(value);
    };
    okBtn.addEventListener("click", () => finish(true));
    cancelBtn.addEventListener("click", () => finish(false));
    // Escape lanza "cancel" en <dialog> nativo; keydown cubre el resto de casos.
    dialog.addEventListener("cancel", (ev) => { ev.preventDefault(); finish(false); });
    dialog.addEventListener("keydown", (ev) => { if (ev.key === "Escape") finish(false); });
    dialog.addEventListener("click", (ev) => { if (ev.target === dialog) finish(false); });

    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
    cancelBtn.focus();
  });
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatDate(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleString("es-ES", { dateStyle: "short", timeStyle: "short" });
}

async function copyToClipboard(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch (e) {
    // Fallback para navegadores/contextos sin permiso de Clipboard API
    const textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.style.position = "fixed";
    textarea.style.opacity = "0";
    document.body.appendChild(textarea);
    textarea.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch (e2) {
      ok = false;
    }
    document.body.removeChild(textarea);
    return ok;
  }
}

function flashButtonLabel(button, tempLabel) {
  const original = button.textContent;
  button.textContent = tempLabel;
  button.disabled = true;
  setTimeout(() => {
    button.textContent = original;
    button.disabled = false;
  }, 1200);
}

function bindCopyButton(button, getText) {
  button.addEventListener("click", async () => {
    const ok = await copyToClipboard(getText());
    flashButtonLabel(button, ok ? "Copiado!" : "No se pudo copiar");
  });
}

// Boton "Abrir en X": abre el compositor de X (web intent) con el texto ya
// escrito, en la cuenta que este activa en ese navegador/app -- no usa la API
// ni las credenciales del servidor. Limitacion: el intent no admite imagenes.
// id de X a partir del enlace de un tweet ("https://x.com/u/status/123?s=46")
// o del id tal cual. "" si no se reconoce.
function tweetIdFromLink(value) {
  const text = (value || "").trim();
  const match = text.match(/\/status(?:es)?\/(\d{1,25})/) || text.match(/^(\d{1,25})$/);
  return match ? match[1] : "";
}

// getReplyTo (opcional): devuelve el id de X al que responder (hilos abiertos
// parte por parte), o null si falta y ya se ha avisado al usuario.
function bindOpenXButton(button, getText, getImageUrl, getReplyTo) {
  button.addEventListener("click", async () => {
    const text = getText();
    if (!text || !text.trim()) return;
    let intent = `https://x.com/intent/post?text=${encodeURIComponent(text)}`;
    if (getReplyTo) {
      const replyTo = getReplyTo();
      if (!replyTo) return;
      intent += `&in_reply_to=${encodeURIComponent(replyTo)}`;
    }
    const imageUrl = getImageUrl ? getImageUrl() : "";
    if (!imageUrl) {
      window.open(intent, "_blank", "noopener");
      return;
    }
    // Con imagen: la ventana se abre YA (sincrona, dentro del gesto del
    // usuario, para que el bloqueador de popups no la frene tras el await) y
    // se le asigna la URL cuando termina la copia.
    const win = window.open("about:blank", "_blank");
    try {
      if (win) win.opener = null;
    } catch (e) {
      // sin importancia
    }
    let message = "";
    let variant = "info";
    try {
      if (!navigator.clipboard || !navigator.clipboard.write || typeof ClipboardItem === "undefined") {
        throw new Error("sin portapapeles de imagenes");
      }
      const pngPromise = fetchImageBlob(imageUrl).then(blobToPng);
      await navigator.clipboard.write([new ClipboardItem({ "image/png": pngPromise })]);
      message = "Imagen copiada: pégala en X con Ctrl+V";
    } catch (e) {
      try {
        triggerDownload(imageUrl);
        message = "No se pudo copiar la imagen: se ha descargado, adjúntala en X a mano.";
      } catch (e2) {
        message = "No se pudo copiar ni descargar la imagen: usa «Descargar imagen».";
      }
      variant = "error";
    }
    if (win && !win.closed) win.location.href = intent;
    else window.open(intent, "_blank", "noopener");
    toast(message, variant);
  });
}

// ---------- Imagen -> X ----------
// La web intent de X NO admite imagenes. Movil: Web Share API con el archivo.
// Escritorio: copiar la imagen al portapapeles y pegarla con Ctrl+V.
function refreshDownloadLink(root) {
  const link = root.querySelector(".download-image-btn");
  if (!link) return;
  const url = root.dataset.imageUrl || "";
  link.hidden = !url;
  if (url) {
    link.href = url;
    link.setAttribute("download", url.split("/").pop().split("?")[0] || "imagen.png");
  } else {
    link.removeAttribute("href");
  }
}

async function fetchImageBlob(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error("No se pudo descargar la imagen.");
  return res.blob();
}

// jpeg/webp/gif -> PNG con canvas: el portapapeles asincrono solo admite PNG de forma fiable.
async function blobToPng(blob) {
  if (blob.type === "image/png") return blob;
  const bitmap = await createImageBitmap(blob);
  const canvas = document.createElement("canvas");
  canvas.width = bitmap.width;
  canvas.height = bitmap.height;
  canvas.getContext("2d").drawImage(bitmap, 0, 0);
  return new Promise((resolve, reject) =>
    canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("No se pudo convertir la imagen."))), "image/png")
  );
}

function imageFileFromBlob(blob, url) {
  const type = blob.type || "image/png";
  let name = (url.split("/").pop() || "imagen").split("?")[0];
  if (!/\.(png|jpe?g|gif|webp)$/i.test(name)) name += type === "image/jpeg" ? ".jpg" : ".png";
  return new File([blob], name, { type });
}

function triggerDownload(url) {
  const a = document.createElement("a");
  a.href = url;
  a.download = url.split("/").pop().split("?")[0] || "imagen.png";
  document.body.appendChild(a);
  a.click();
  a.remove();
}

// Boton "Compartir": hoja nativa del movil (X, WhatsApp, etc.) via Web Share
// API. Solo aparece si el navegador la soporta. Si hay una imagen propia
// (/data/images/...) la adjunta como archivo, cosa que el enlace de "Abrir en
// X" no puede; las imagenes externas (escudos) no se adjuntan.
function bindShareButton(button, getText, getImageUrl) {
  if (!button || !navigator.share) return;
  button.hidden = false;
  button.addEventListener("click", async () => {
    const text = getText();
    if (!text || !text.trim()) return;
    const data = { text };
    try {
      const imageUrl = getImageUrl ? getImageUrl() : "";
      if (imageUrl) {
        try {
          const file = imageFileFromBlob(await fetchImageBlob(imageUrl), imageUrl);
          if (navigator.canShare && navigator.canShare({ files: [file] })) data.files = [file];
          else toast("Tu dispositivo no puede compartir la imagen: se comparte solo el texto.", "error");
        } catch (e) {
          toast("No se pudo cargar la imagen: se comparte solo el texto.", "error");
        }
      }
      await navigator.share(data);
    } catch (e) {
      if (e.name !== "AbortError") flashButtonLabel(button, "No se pudo compartir");
    }
  });
}

// Boton "Guardar" de las tarjetas de resultado (H2H, Efemeride, Cruce LEC,
// Lote): ninguno de esos modos auto-guarda -- el usuario elige que
// variante(s) quedan como borrador, con el mismo endpoint que usa el
// "Guardar borrador" del compose compartido.
// Deshabilita los botones mientras corre `fn`: un doble clic (o un toque
// repetido en el movil con la red lenta) no debe guardar ni publicar dos veces.
async function withBusy(buttons, fn) {
  const list = buttons.filter(Boolean);
  if (list.some((b) => b.disabled)) return;
  list.forEach((b) => (b.disabled = true));
  try {
    return await fn();
  } finally {
    list.forEach((b) => (b.disabled = false));
  }
}

function bindSaveButton(button, getText, source, getImageUrl) {
  button.addEventListener("click", () =>
    withBusy([button], async () => {
      try {
        const payload = { content: getText(), source, image_url: getImageUrl ? getImageUrl() || null : null };
        await api("/api/tweets", { method: "POST", body: JSON.stringify(payload) });
        flashButtonLabel(button, "Guardado!");
      } catch (e) {
        toast(e.message, "error");
      }
    })
  );
}

// Imagen opcional adjunta a un tweet: mismo bloque HTML e igual logica de
// binding en el editor compartido de Compose, en cada tarjeta de resultado
// (H2H, Duelo, Top/Ranking, Efemeride, Cruce LEC, Lote) y en cada borrador de
// la pestana Borradores. El estado (image_url actual, o "" si no hay) vive en
// `root.dataset.imageUrl` -- quien maneje Guardar/Publicar para ese `root` lo
// lee de ahi en el momento de guardar, no hace falta pasarlo por argumentos.
function imagePickerHtml() {
  return `
    <div class="image-picker">
      <div class="image-suggestions"></div>
      <div class="image-branding"><button type="button" class="use-branded-bg-btn">🎨 Fondo del programa</button></div>
      <label class="image-upload-label">🖼️ Imagen<input type="file" accept="image/*" class="image-upload-input" /></label>
      <img class="image-preview" alt="Imagen adjunta al tweet" hidden />
      <button type="button" class="remove-image-btn" hidden>Quitar imagen</button>
      <a class="download-image-btn" hidden download>Descargar imagen</a>
    </div>
  `;
}

function bindImagePicker(root, { suggestedTeams = [], initialUrl = null } = {}) {
  const suggestionsEl = root.querySelector(".image-suggestions");
  const fileInput = root.querySelector(".image-upload-input");
  const preview = root.querySelector(".image-preview");
  const removeBtn = root.querySelector(".remove-image-btn");
  if (!fileInput) return; // este root no tiene selector de imagen (ej. tarjeta de error)

  function setImage(url) {
    root.dataset.imageUrl = url || "";
    preview.src = url || "";
    preview.hidden = !url;
    removeBtn.hidden = !url;
    refreshDownloadLink(root);
  }
  root._setImage = setImage;
  // Cualquier accion manual sobre la imagen cancela la auto-adjuncion pendiente.
  root.addEventListener("click", (ev) => {
    if (ev.target.closest(".image-suggestions, .use-branded-bg-btn, .remove-image-btn, .create-card-btn")) {
      root.dataset.imageTouched = "1";
    }
  });
  fileInput.addEventListener("change", () => {
    root.dataset.imageTouched = "1";
  });

  if (suggestedTeams.length) {
    const vsButton =
      suggestedTeams.length === 2 ? `<button type="button" class="use-vs-logo-btn">⚔️ Fusionar escudos</button>` : "";
    suggestionsEl.innerHTML =
      suggestedTeams.map((t) => `<button type="button" class="use-logo-btn">🛡️ ${escapeHtml(t)}</button>`).join("") +
      vsButton;
    suggestionsEl.querySelectorAll(".use-logo-btn").forEach((btn, idx) => {
      const team = suggestedTeams[idx];
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        try {
          const res = await api(`/api/generate/team-logo?team=${encodeURIComponent(team)}`);
          if (res.image_url) {
            setImage(res.image_url);
          } else {
            toast(`No encontramos el escudo de ${team}.`, "error");
          }
        } catch (e) {
          toast(e.message, "error");
        } finally {
          btn.disabled = false;
        }
      });
    });
    const vsBtn = suggestionsEl.querySelector(".use-vs-logo-btn");
    if (vsBtn) {
      vsBtn.addEventListener("click", async () => {
        vsBtn.disabled = true;
        try {
          const params = new URLSearchParams({ team_a: suggestedTeams[0], team_b: suggestedTeams[1] });
          const res = await api(`/api/generate/team-vs-logo?${params}`);
          setImage(res.image_url);
        } catch (e) {
          toast(e.message, "error");
        } finally {
          vsBtn.disabled = false;
        }
      });
    }
  }

  const brandedBtn = root.querySelector(".use-branded-bg-btn");
  brandedBtn.addEventListener("click", async () => {
    brandedBtn.disabled = true;
    try {
      const params = new URLSearchParams();
      if (suggestedTeams[0]) params.set("team_a", suggestedTeams[0]);
      if (suggestedTeams[1]) params.set("team_b", suggestedTeams[1]);
      const query = params.toString();
      const res = await api(`/api/generate/branded-image${query ? `?${query}` : ""}`);
      setImage(res.image_url);
    } catch (e) {
      toast(e.message, "error");
    } finally {
      brandedBtn.disabled = false;
    }
  });

  fileInput.addEventListener("change", async () => {
    const file = fileInput.files[0];
    if (!file) return;
    const formData = new FormData();
    formData.append("file", file);
    try {
      // Por api(): sesion caducada -> /login, aviso de servidor lento y
      // errores no JSON (ej. un 413 del proxy) con mensaje legible.
      const body = await api("/api/images", { method: "POST", body: formData });
      setImage(body.image_url);
    } catch (e) {
      toast(e.message, "error");
    } finally {
      fileInput.value = "";
    }
  });

  removeBtn.addEventListener("click", () => setImage(null));

  setImage(initialUrl);
}

// Boton "Crear imagen" (tarjeta PNG de Resultados / Top 3): se crea
// dinamicamente dentro de un `.image-picker` ya enlazado con bindImagePicker.
// `card` es el objeto `card` que devuelve el endpoint de generacion (con
// `kind` "results" o "top"); sin card quita el boton. Deja la imagen en el
// mismo estado que usa el image-picker (root.dataset.imageUrl + vista previa).
function applyCardImage(root, picker, url) {
  if (root._setImage) {
    root._setImage(url);
    return;
  }
  root.dataset.imageUrl = url;
  const preview = picker.querySelector(".image-preview");
  preview.src = url;
  preview.hidden = false;
  picker.querySelector(".remove-image-btn").hidden = false;
  refreshDownloadLink(root);
}

// ---------- Adjuntar imagen automaticamente ----------
// Ajuste "Adjuntar imagen automaticamente" (checkbox #auto-image, guardado en
// ta-prefs por el mecanismo generico de prefs). Sin el elemento o sin
// localStorage, se considera activado.
function autoImageEnabled() {
  const el = document.getElementById("auto-image");
  return el ? el.checked : true;
}

// Peticiones en vuelo/resueltas por clave: evita lanzar dos veces la misma imagen.
const autoImageRequests = new Map();
function autoImageFetch(key, fn) {
  if (!autoImageRequests.has(key)) {
    const p = fn();
    autoImageRequests.set(key, p);
    p.catch(() => autoImageRequests.delete(key));
  }
  return autoImageRequests.get(key);
}

// Se dispara DESPUES de pintar el texto, sin bloquear. Si el usuario quita,
// sube o elige otra imagen mientras llega, no se sobrescribe.
// teams: equipos sugeridos (VS -> fondo de marca); card: tarjeta de Resultados/Top.
async function autoAttachImage(root, { teams = [], card = null } = {}) {
  if (!autoImageEnabled()) return;
  const picker = root.querySelector(".image-picker") || root;
  const isCard = card && (card.kind === "results" || card.kind === "top");
  if (!isCard && teams.length !== 2) return;
  const placeholder = document.createElement("div");
  placeholder.className = "image-loading";
  placeholder.setAttribute("aria-label", "Cargando imagen");
  picker.appendChild(placeholder);
  root.dataset.imageTouched = "";
  let url = null;
  try {
    if (isCard) {
      const { kind, ...body } = card;
      const res = await autoImageFetch(`card:${JSON.stringify(card)}`, () =>
        api(`/api/images/card/${kind}`, { method: "POST", body: JSON.stringify(body) })
      );
      url = res.image_url;
    } else {
      const params = new URLSearchParams({ team_a: teams[0], team_b: teams[1] });
      try {
        const res = await autoImageFetch(`vs:${params}`, () => api(`/api/generate/team-vs-logo?${params}`));
        url = res.image_url;
      } catch (e) {
        const res = await autoImageFetch(`bg:${params}`, () => api(`/api/generate/branded-image?${params}`));
        url = res.image_url;
      }
    }
  } catch (e) {
    toast("No se pudo adjuntar la imagen automática.", "info");
  } finally {
    placeholder.remove();
  }
  if (url && root.isConnected && !root.dataset.imageUrl && !root.dataset.imageTouched) {
    applyCardImage(root, picker, url);
  }
}

function attachCardButton(root, card) {
  const picker = root.querySelector(".image-picker") || root;
  picker.querySelectorAll(".create-card-btn").forEach((b) => b.remove());
  if (!card || (card.kind !== "results" && card.kind !== "top")) return;
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "create-card-btn";
  btn.textContent = "Crear imagen";
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    try {
      const { kind, ...body } = card;
      const res = await api(`/api/images/card/${kind}`, { method: "POST", body: JSON.stringify(body) });
      applyCardImage(root, picker, res.image_url);
    } catch (e) {
      toast(e.message, "error");
    } finally {
      btn.disabled = false;
    }
  });
  picker.appendChild(btn);
}

// Patron compartido por los modos de Compose que generan varias tarjetas de
// resultado a partir de UN pedido (H2H, Duelo 1v1, Top/Ranking, Efemeride,
// Cruce LEC, Lote): mismo esqueleto de tarjeta (meta + contenido + Guardar/
// Copiar), mismo manejo de boton/carga/error -- solo cambian el endpoint, el
// payload, el texto de "meta" de cada tarjeta (distinto dato por modo: angulo,
// rol, variante, tono, tema...) y el `source` usado para Guardar (que tambien
// nombra las clases CSS `save-${source}-btn`/`copy-${source}-btn` de cada
// modo, ya consistentes en el HTML). metaFn(result) da ese texto de meta.
function variantResultCardHtml(result, source, metaFn) {
  const meta = metaFn(result);
  if (result.error) {
    return `
      <div class="card">
        <div class="card-meta">${escapeHtml(meta)}</div>
        <div class="card-error">${escapeHtml(result.error)}</div>
      </div>
    `;
  }
  return `
    <div class="card">
      <div class="card-meta">${escapeHtml(meta)}</div>
      <textarea class="card-edit card-edit-result" rows="5" aria-label="Texto del tweet (editable)">${escapeHtml(result.content)}</textarea>
      <div class="char-counter result-char-counter">${result.char_count} / ${TWEET_CHAR_LIMIT}</div>
      ${imagePickerHtml()}
      <div class="card-actions">
        <button class="save-${source}-btn">Guardar</button>
        <button class="copy-${source}-btn">Copiar</button>
        <button class="open-x-${source}-btn" title="Abre X con el texto listo (con imagen: se copia, pégala con Ctrl+V)">Abrir en X</button>
        <button class="share-${source}-btn" hidden>Compartir</button>
      </div>
    </div>
  `;
}

async function generateResultCards({
  endpoint,
  payload,
  fetchResults,
  resultsElId,
  btnId,
  source,
  metaFn,
  loadingText,
  emptyMessage,
  saveSourceFn,
}) {
  const resultsEl = document.getElementById(resultsElId);
  const btn = document.getElementById(btnId);
  btn.disabled = true;
  resultsEl.innerHTML = skeletonHtml(loadingText);
  try {
    const results = fetchResults
      ? await fetchResults()
      : await api(endpoint, { method: "POST", body: JSON.stringify(payload) });
    if (!results.length && emptyMessage) {
      resultsEl.innerHTML = `<div class="empty-state">${emptyMessage}</div>`;
      return;
    }
    resultsEl.innerHTML = results.map((r) => variantResultCardHtml(r, source, metaFn)).join("");
    results.forEach((r, idx) => {
      if (r.content) {
        const card = resultsEl.children[idx];
        bindImagePicker(card, { suggestedTeams: r.suggested_teams || [] });
        attachCardButton(card, r.card);
        autoAttachImage(card, { teams: r.suggested_teams || [], card: r.card });
        // El texto es editable: todos los botones leen lo que haya en el textarea.
        const textarea = card.querySelector(".card-edit-result");
        const counter = card.querySelector(".result-char-counter");
        const getText = () => textarea.value;
        textarea.addEventListener("input", () => updateCounterEl(counter, getText()));
        bindCopyButton(card.querySelector(`.copy-${source}-btn`), getText);
        bindOpenXButton(card.querySelector(`.open-x-${source}-btn`), getText, () => card.dataset.imageUrl);
        bindShareButton(card.querySelector(`.share-${source}-btn`), getText, () => card.dataset.imageUrl);
        const saveSource = saveSourceFn ? saveSourceFn(r) : source;
        card.dataset.saveSource = saveSource;
        bindSaveButton(card.querySelector(`.save-${source}-btn`), getText, saveSource, () => card.dataset.imageUrl);
      }
    });
  } catch (e) {
    resultsEl.innerHTML = `<div class="empty-state">Error: ${escapeHtml(e.message)}</div>`;
  } finally {
    btn.disabled = false;
  }
}

// ---------- Tabs ----------
function updateCounterEl(counterEl, text) {
  const count = countChars(text);
  counterEl.textContent = `${count} / ${TWEET_CHAR_LIMIT}`;
  counterEl.classList.remove("warn", "over");
  if (count > TWEET_CHAR_LIMIT) counterEl.classList.add("over");
  else if (count > 260) counterEl.classList.add("warn");
}

function initTabs() {
  const buttons = Array.from(document.querySelectorAll(".tab-btn"));
  buttons.forEach((btn, i) => {
    // ARIA completo de pestanas: cada boton apunta a su panel y viceversa.
    const panel = document.getElementById(`tab-${btn.dataset.tab}`);
    btn.id = btn.id || `tab-btn-${btn.dataset.tab}`;
    if (panel) {
      btn.setAttribute("aria-controls", panel.id);
      panel.setAttribute("role", "tabpanel");
      panel.setAttribute("aria-labelledby", btn.id);
    }
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    // Flechas izquierda/derecha para moverse entre pestanas con el teclado.
    btn.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      const next = buttons[(i + (e.key === "ArrowRight" ? 1 : buttons.length - 1)) % buttons.length];
      next.focus();
      switchTab(next.dataset.tab);
    });
  });
}

function switchTab(name) {
  document.querySelectorAll(".tab-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === name);
    b.setAttribute("aria-selected", b.dataset.tab === name ? "true" : "false");
  });
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${name}`));
  if (name === "drafts") loadDrafts();
  if (name === "history") loadHistory();
  if (name === "stats") loadStats();
  if (name === "compose") refreshSuggestions();
}

// ---------- Sugerencia del día ----------
// Banner sobre el selector de modos con lo que toca hoy (GET
// /api/suggestions/today). Carga al abrir y al volver a Compose tras >5 min.
const SUGGESTIONS_TTL_MS = 5 * 60 * 1000;
let suggestionsLoadedAt = 0;
let suggestionsLoading = false;
const SUGGESTION_ICONS = { h2h: "🆚", "match-day": "⚔️", results: "🏁", calendar: "📅", anniversary: "🎂", empty: "😴" };
const SUGGESTION_GENERATE_BTN = {
  h2h: "h2h-generate-btn",
  "match-day": "match-day-generate-btn",
  results: "results-generate-btn",
  calendar: "calendar-generate-btn",
  anniversary: "anniversary-generate-btn",
};

async function refreshSuggestions(force = false) {
  const box = document.getElementById("suggestions");
  if (!box || suggestionsLoading) return;
  if (!force && suggestionsLoadedAt && Date.now() - suggestionsLoadedAt < SUGGESTIONS_TTL_MS) return;
  suggestionsLoading = true;
  // Skeleton solo la primera vez; en recargas se mantiene lo anterior.
  if (!suggestionsLoadedAt) {
    box.hidden = false;
    box.innerHTML =
      '<div class="suggestions-title">Sugerencia del día</div><div class="suggestions-list">' +
      '<div class="skeleton-line suggestion-skeleton"></div><div class="skeleton-line suggestion-skeleton"></div></div>';
  }
  try {
    const data = await api("/api/suggestions/today");
    suggestionsLoadedAt = Date.now();
    renderSuggestions(box, data.suggestions || []);
  } catch (e) {
    box.hidden = true;
    box.innerHTML = "";
  } finally {
    suggestionsLoading = false;
  }
}

function renderSuggestions(box, items) {
  if (!items.length) {
    box.hidden = true;
    box.innerHTML = "";
    return;
  }
  box.hidden = false;
  box.innerHTML =
    '<div class="suggestions-title">Sugerencia del día</div><div class="suggestions-list">' +
    items
      .map(
        (s, i) =>
          `<button type="button" class="suggestion-btn" data-idx="${i}"${s.mode ? "" : " disabled"}>` +
          `<span class="chip-ico" aria-hidden="true">${SUGGESTION_ICONS[s.kind] || "💡"}</span>` +
          `<span class="suggestion-txt"><strong>${escapeHtml(s.title)}</strong><span>${escapeHtml(s.detail || "")}</span></span></button>`
      )
      .join("") +
    "</div>";
  box.querySelectorAll(".suggestion-btn").forEach((btn) =>
    btn.addEventListener("click", () => applySuggestion(items[Number(btn.dataset.idx)]))
  );
}

async function applySuggestion(s) {
  if (!s || !s.mode) return;
  const radio = document.querySelector(`input[name="mode"][value="${s.mode}"]`);
  if (!radio) return;
  radio.checked = true;
  radio.dispatchEvent(new Event("change", { bubbles: true }));
  if (s.mode === "h2h" && s.params) {
    const a = document.getElementById("h2h-team-a");
    const b = document.getElementById("h2h-team-b");
    // Las listas de equipos se cargan en segundo plano: esperar un poco.
    for (let i = 0; i < 20 && (a.options.length < 2 || b.options.length < 2); i++) {
      await new Promise((r) => setTimeout(r, 150));
    }
    const okA = selectTeamOption(a, s.params.team_a || "");
    const okB = selectTeamOption(b, s.params.team_b || "");
    if (!okA || !okB) return; // sin los dos equipos no se lanza nada
  }
  const btn = document.getElementById(SUGGESTION_GENERATE_BTN[s.mode]);
  if (btn && !btn.disabled) btn.click();
}

// ---------- Config banner ----------
async function checkConfig() {
  try {
    const cfg = await api("/api/config/check");
    const banner = document.getElementById("config-banner");
    const missing = [];
    if (!cfg.x_configured) missing.push("X (publicación)");
    if (missing.length) {
      banner.textContent = `Sin configurar: ${missing.join(", ")}. Puedes usar "Abrir en X" o "Copiar".`;
      banner.hidden = false;
    } else {
      banner.hidden = true;
    }
  } catch (e) {
    // silencioso: si /api/config/check falla, no bloqueamos la UI
  }
}

// ---------- Compose ----------
// Recordar el ultimo modo, ligas, alcance, etc. (solo en este navegador):
// ahorra 1-3 toques por sesion en el movil. localStorage puede no estar
// disponible (ventana privada), asi que todo va envuelto en try/catch y la app
// funciona igual sin el.
const PREFS_KEY = "ta-prefs";
const PREF_SELECTOR = "#tab-compose input:not([type=file]):not([type=text]), #tab-compose select";

function loadPrefs() {
  try {
    return JSON.parse(localStorage.getItem(PREFS_KEY) || "{}");
  } catch (e) {
    return {};
  }
}

function prefKey(el) {
  if (el.type === "radio") return el.name ? `r:${el.name}` : null;
  return el.id ? `i:${el.id}` : null;
}

function applyPref(el, prefs) {
  const key = prefKey(el);
  if (!key || !(key in prefs)) return;
  if (el.type === "radio") el.checked = el.value === prefs[key];
  else if (el.type === "checkbox") el.checked = !!prefs[key];
  else if (el.tagName === "SELECT") {
    if ([...el.options].some((o) => o.value === prefs[key])) el.value = prefs[key];
  }
}

function applyPrefs() {
  const prefs = loadPrefs();
  document.querySelectorAll(PREF_SELECTOR).forEach((el) => applyPref(el, prefs));
}

function trackPrefs() {
  document.getElementById("tab-compose").addEventListener("change", (event) => {
    const el = event.target;
    if (!el.matches(PREF_SELECTOR)) return;
    const key = prefKey(el);
    if (!key) return;
    try {
      const prefs = loadPrefs();
      prefs[key] = el.type === "checkbox" ? el.checked : el.value;
      localStorage.setItem(PREFS_KEY, JSON.stringify(prefs));
    } catch (e) {
      // sin localStorage: no se recuerda nada, la app sigue igual
    }
  });
}

function initCompose() {
  applyPrefs();
  trackPrefs();
  const modeRadios = document.querySelectorAll('input[name="mode"]');
  modeRadios.forEach((r) => r.addEventListener("change", updateComposeMode));
  updateComposeMode();

  const contentEl = document.getElementById("compose-content");
  contentEl.addEventListener("input", updateCharCounter);
  updateCharCounter();

  document.getElementById("image-picker").innerHTML = imagePickerHtml();
  bindImagePicker(document.getElementById("image-picker"));

  document.getElementById("save-draft-btn").addEventListener("click", () => handleSave(false));
  document.getElementById("publish-now-btn").addEventListener("click", () => handleSave(true));
  document.getElementById("calendar-generate-btn").addEventListener("click", handleCalendarGenerate);
  document.getElementById("results-generate-btn").addEventListener("click", handleResultsGenerate);
  document.getElementById("team-intro-generate-btn").addEventListener("click", handleTeamIntroGenerate);
  document.getElementById("team-intro-league").addEventListener("change", () => loadTeamIntroTeams(true));
  document.getElementById("stats-refresh-btn").addEventListener("click", refreshStats);
  document.getElementById("stats-days").addEventListener("change", loadStats);
  document.getElementById("stats-import-btn").addEventListener("click", () => document.getElementById("stats-import-file").click());
  document.getElementById("stats-import-file").addEventListener("change", (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (file) importStatsCsv(file);
  });
  document.getElementById("match-day-generate-btn").addEventListener("click", handleMatchDayPack);
  document.getElementById("weekly-pack-generate-btn").addEventListener("click", handleWeeklyPack);
  document.getElementById("weekly-pack-save-all-btn").addEventListener("click", handleWeeklyPackSaveAll);
  document.getElementById("stats-generate-btn").addEventListener("click", handleStatsGenerate);
  document.getElementById("h2h-autofill-btn").addEventListener("click", handleH2hAutofill);
  document.getElementById("h2h-generate-btn").addEventListener("click", handleH2hGenerate);
  document.getElementById("duel-autofill-btn").addEventListener("click", handleDuelAutofill);
  document.getElementById("duel-generate-btn").addEventListener("click", handleDuelGenerate);
  document.getElementById("top-ranking-generate-btn").addEventListener("click", handleTopRankingGenerate);
  document.getElementById("anniversary-generate-btn").addEventListener("click", handleAnniversaryGenerate);
  document.getElementById("lec-compare-generate-btn").addEventListener("click", handleLecCompareGenerate);
  bindCopyButton(document.getElementById("copy-content-btn"), () => document.getElementById("compose-content").value);
  bindOpenXButton(
    document.getElementById("open-x-btn"),
    () => document.getElementById("compose-content").value,
    () => document.getElementById("image-picker").dataset.imageUrl || ""
  );
  bindShareButton(
    document.getElementById("share-btn"),
    () => document.getElementById("compose-content").value,
    () => document.getElementById("image-picker").dataset.imageUrl || ""
  );

  loadTopRankingCategories();
  loadTeamOptions(["rivalry-team-a", "rivalry-team-b", "ranked-team-a", "ranked-team-b", "duel-team-a", "duel-team-b"]);
  // H2H usa una lista mas amplia que el resto de los modos: ademas de LES,
  // incluye los rivales de EMEA Masters (para poder armar H2H cuando un
  // equipo de LES juega ahi contra alguien que nunca jugo en LES).
  loadTeamOptions(["h2h-team-a", "h2h-team-b"], "/api/generate/stats/h2h-teams");
  refreshSuggestions();
}

async function loadTeamOptions(selectIds, endpoint = "/api/generate/stats/teams") {
  try {
    const teams = await api(endpoint);
    const options = teams.map((name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`).join("");
    const prefs = loadPrefs();
    selectIds.forEach((id) => {
      const select = document.getElementById(id);
      select.insertAdjacentHTML("beforeend", options);
      applyPref(select, prefs); // recuperar el equipo elegido la última vez
    });
  } catch (e) {
    // silencioso: si gol.gg no responde, el usuario todavia puede usar el resto de la app
  }
}

// lolesports.com y gol.gg no siempre usan el mismo nombre de equipo (ej.
// "UCAM Esports Club" vs "UCAM Esports", "Barça Esports" vs "Barca eSports"
// con tilde) -- mismo criterio que ya usa el backend (normalize_team_name):
// sacar acentos, pasar a minuscula, y matchear por substring en vez de
// igualdad exacta.
// Rango Unicode de marcas diacriticas combinantes (U+0300-U+036F) construido
// por codigo (String.fromCharCode) en vez de caracteres literales en el
// fuente -- evita cualquier ambiguedad de codificacion/visualizacion del
// archivo con caracteres combinantes sueltos (que no tienen una letra base
// antes en la clase de regex, se renderizan raro en editores/terminales).
const COMBINING_DIACRITICS_PATTERN = new RegExp(
  "[" + String.fromCharCode(0x300) + "-" + String.fromCharCode(0x36f) + "]",
  "g"
);

function normalizeTeamName(name) {
  return name.normalize("NFKD").replace(COMBINING_DIACRITICS_PATTERN, "").toLowerCase();
}

function selectTeamOption(selectEl, rawName) {
  const wanted = normalizeTeamName(rawName);
  const match = Array.from(selectEl.options).find((o) => {
    if (!o.value) return false;
    const norm = normalizeTeamName(o.value);
    return norm === wanted || norm.includes(wanted) || wanted.includes(norm);
  });
  if (match) selectEl.value = match.value;
  return !!match;
}

function updateComposeMode() {
  const mode = document.querySelector('input[name="mode"]:checked').value;
  setComposeFeedback("", false); // el mensaje del modo anterior no aplica al nuevo
  document.getElementById("mode-calendar").hidden = mode !== "calendar";
  document.getElementById("mode-match-day").hidden = mode !== "match-day";
  document.getElementById("mode-results").hidden = mode !== "results";
  document.getElementById("mode-weekly-pack").hidden = mode !== "weekly-pack";
  document.getElementById("mode-stats").hidden = mode !== "stats";
  document.getElementById("mode-h2h").hidden = mode !== "h2h";
  document.getElementById("mode-duel").hidden = mode !== "duel";
  document.getElementById("mode-top-ranking").hidden = mode !== "top-ranking";
  document.getElementById("mode-anniversary").hidden = mode !== "anniversary";
  document.getElementById("mode-team-intro").hidden = mode !== "team-intro";
  if (mode === "team-intro") loadTeamIntroTeams();
  document.getElementById("mode-lec-compare").hidden = mode !== "lec-compare";
  document.getElementById("single-compose-area").hidden =
    mode === "match-day" ||
    mode === "weekly-pack" ||
    mode === "h2h" ||
    mode === "duel" ||
    mode === "top-ranking" ||
    mode === "anniversary" ||
    mode === "lec-compare";
}

// ---------- Conoce al equipo ----------
let teamIntroTeamsLeague = null;

async function loadTeamIntroTeams(force = false) {
  const league = document.getElementById("team-intro-league").value;
  if (!force && teamIntroTeamsLeague === league) return;
  const select = document.getElementById("team-intro-team");
  select.innerHTML = '<option value="">Cargando equipos...</option>';
  try {
    const teams = await api(`/api/generate/team-intro/teams?league=${encodeURIComponent(league)}`);
    select.innerHTML =
      '<option value="">Elige un equipo</option>' +
      teams.map((t) => `<option value="${escapeHtml(t)}">${escapeHtml(t)}</option>`).join("");
    teamIntroTeamsLeague = league;
  } catch (e) {
    select.innerHTML = '<option value="">No se pudieron cargar los equipos</option>';
    toast(e.message, "error");
  }
}

async function handleTeamIntroGenerate() {
  const team = document.getElementById("team-intro-team").value;
  if (!team) {
    setComposeFeedback("Elige un equipo.", true);
    return;
  }
  const league = document.getElementById("team-intro-league").value;
  const lineup = document
    .getElementById("team-intro-lineup")
    .value.split(/[,\n]/)
    .map((h) => h.trim())
    .filter(Boolean);
  setComposeFeedback("Preparando el hilo del equipo...", false);
  const result = await fillComposeFromGenerate(
    "/api/generate/team-intro",
    { team, league, lineup },
    "Hilo generado: revisa cada parte antes de publicar."
  );
  if (result && result.warnings && result.warnings.length) {
    result.warnings.forEach((w) => toast(w, "info"));
  }
}

async function handleResultsGenerate() {
  const leagues = [];
  if (document.getElementById("results-les").checked) leagues.push("les");
  if (document.getElementById("results-lec").checked) leagues.push("lec");
  if (document.getElementById("results-emea-masters").checked) leagues.push("emea_masters");

  if (!leagues.length) {
    setComposeFeedback("Marca al menos una liga.", true);
    return;
  }
  setComposeFeedback("Consultando resultados...", false);
  await fillComposeFromGenerate(
    "/api/generate/results",
    { leagues },
    "Resultados generados. Puedes editarlos antes de guardar o publicar."
  );
}

// Pack "dia de partido": en un clic, el calendario de la semana + la preview
// H2H (2 variantes) de CADA partido de LES de hoy. Reutiliza los endpoints
// existentes (nada nuevo en el servidor). Los nombres de equipo de lolesports
// se reconcilian con los de gol.gg (mismo criterio que "Autocompletar").
async function handleMatchDayPack() {
  await generateResultCards({
    resultsElId: "match-day-results",
    btnId: "match-day-generate-btn",
    source: "match-day",
    metaFn: (r) => r._meta,
    loadingText: "Preparando el pack del día...",
    emptyMessage: "Hoy no hay partidos de LES. Prueba Resultados, Efeméride o Top/Ranking.",
    fetchResults: async () => {
      const matches = await api("/api/generate/stats/today-match");
      if (!matches.length) return [];
      const golTeams = await api("/api/generate/stats/h2h-teams").catch(() => []);
      const toGolName = (name) => {
        const wanted = normalizeTeamName(name);
        return (
          golTeams.find((t) => {
            const norm = normalizeTeamName(t);
            return norm === wanted || norm.includes(wanted) || wanted.includes(norm);
          }) || name
        );
      };
      const out = [];
      const calendar = await api("/api/generate/calendar", { method: "POST", body: JSON.stringify({ leagues: ["les"] }) });
      out.push({ ...calendar, _meta: "Calendario de la semana" });
      for (const m of matches) {
        const teamA = toGolName(m.team_a);
        const teamB = toGolName(m.team_b);
        try {
          const variants = await api("/api/generate/stats/head-to-head-preview", {
            method: "POST",
            body: JSON.stringify({ team_a: teamA, team_b: teamB }),
          });
          variants.forEach((v) =>
            out.push({ ...v, _meta: `${teamA} vs ${teamB} · ${v.angle === "historial" ? "historial" : "forma reciente"}` })
          );
        } catch (e) {
          out.push({ content: null, error: `${teamA} vs ${teamB}: ${e.message}`, _meta: "H2H no disponible" });
        }
      }
      return out;
    },
  });
}

// Pack semanal: calendario + resultados + top + efemeride de un clic
// (POST /api/generate/weekly-pack). Cada pieza es una tarjeta revisable; las que
// fallan salen con su motivo y no tumban a las demas.
async function handleWeeklyPack() {
  const actions = document.getElementById("weekly-pack-actions");
  actions.hidden = true;
  let items = [];
  await generateResultCards({
    resultsElId: "weekly-pack-results",
    btnId: "weekly-pack-generate-btn",
    source: "weekly-pack",
    // Cada pieza se guarda con el modo que la genera (calendar, results...):
    // asi el historial y la sugerencia del dia saben que ya esta hecha.
    saveSourceFn: (r) => r.kind || "weekly-pack",
    metaFn: (r) => r.label,
    loadingText: "Preparando el pack semanal...",
    fetchResults: async () => {
      const res = await api("/api/generate/weekly-pack", { method: "POST", body: JSON.stringify({ leagues: ["les"] }) });
      items = res.items;
      return items;
    },
  });
  const resultsEl = document.getElementById("weekly-pack-results");
  items.forEach((item, idx) => {
    if (!item.content || !item.thread || !item.thread.length) return;
    const card = resultsEl.children[idx];
    const thread = document.createElement("div");
    thread.className = "weekly-pack-thread";
    thread.innerHTML =
      `<div class="card-meta">Hilo completo (${item.thread.length} tweets)</div>` +
      item.thread
        .map(
          (part, i) => `
      <textarea class="card-edit thread-part" rows="4" aria-label="Parte ${i + 1} del hilo (editable)">${escapeHtml(part)}</textarea>
      <div class="card-actions">
        <button type="button" class="thread-save-btn">Guardar</button>
        <button type="button" class="thread-copy-btn">Copiar</button>
        <button type="button" class="thread-open-x-btn">Abrir en X</button>
      </div>`
        )
        .join("") +
      `<div class="card-actions"><button type="button" class="thread-publish-btn primary">Publicar hilo en X</button></div>`;
    card.appendChild(thread);
    const areas = thread.querySelectorAll(".thread-part");
    bindPublishThreadButton(
      thread.querySelector(".thread-publish-btn"),
      () => Array.from(areas).map((a) => a.value),
      item.kind || "weekly-pack",
      () => card.dataset.imageUrl
    );
    thread
      .querySelectorAll(".thread-save-btn")
      .forEach((b, i) => bindSaveButton(b, () => areas[i].value, item.kind || "weekly-pack"));
    thread.querySelectorAll(".thread-copy-btn").forEach((b, i) => bindCopyButton(b, () => areas[i].value));
    thread.querySelectorAll(".thread-open-x-btn").forEach((b, i) => bindOpenXButton(b, () => areas[i].value));
  });
  actions.hidden = !items.some((i) => i.content);
}

async function handleWeeklyPackSaveAll() {
  const btn = document.getElementById("weekly-pack-save-all-btn");
  const cards = Array.from(document.querySelectorAll("#weekly-pack-results > .card")).filter((c) =>
    c.querySelector(".card-edit-result")
  );
  if (!cards.length) return;
  btn.disabled = true;
  let saved = 0;
  let failed = 0;
  for (const card of cards) {
    const content = card.querySelector(".card-edit-result").value;
    if (!content.trim()) continue;
    try {
      await api("/api/tweets", {
        method: "POST",
        body: JSON.stringify({
          content,
          source: card.dataset.saveSource || "weekly-pack",
          image_url: card.dataset.imageUrl || null,
        }),
      });
      saved += 1;
    } catch (e) {
      failed += 1;
    }
  }
  btn.disabled = false;
  if (failed) toast(`Guardados ${saved} borradores; ${failed} no se pudieron guardar.`, "error");
  else toast(`${saved} borradores guardados.`, "success");
}

async function loadTopRankingCategories() {
  const select = document.getElementById("top-ranking-category");
  try {
    const categories = await api("/api/generate/top-ranking/categories");
    select.innerHTML = Object.entries(categories)
      .map(([key, label]) => `<option value="${escapeHtml(key)}">${escapeHtml(label)}</option>`)
      .join("");
  } catch (e) {
    // silencioso: si falla, el select queda vacio pero el resto de la app sigue andando
  }
}

async function handleLecCompareGenerate() {
  const focus = document.getElementById("lec-compare-focus").value.trim();

  await generateResultCards({
    endpoint: "/api/generate/league-comparison",
    payload: { focus: focus || null },
    resultsElId: "lec-compare-results",
    btnId: "lec-compare-generate-btn",
    source: "lec-compare",
    metaFn: (r) => (r.tone === "debate" ? "Tono: pregunta a debate" : "Tono: dato sorprendente"),
    loadingText: "Consultando gol.gg (LES y LEC)...",
  });
}

async function handleAnniversaryGenerate() {
  await generateResultCards({
    endpoint: "/api/generate/anniversary",
    payload: {},
    resultsElId: "anniversary-results",
    btnId: "anniversary-generate-btn",
    source: "anniversary",
    metaFn: (r) => {
      const formatLabel = r.format === "completo" ? "Versión completa" : "Dato rápido";
      const exactNote = r.is_exact ? "" : " (no es de hoy exacto, ver texto)";
      return `${formatLabel}${exactNote}`;
    },
    loadingText: "Buscando efeméride...",
  });
}

// Patron compartido por los botones "Autocompletar" de H2H y Duelo: pedir
// el partido de hoy/manana al endpoint indicado, completar los dos <select>
// de equipos (via selectTeamOption, porque lolesports.com y gol.gg no
// siempre usan el mismo nombre) y mostrar feedback de que paso. Solo cambian
// los IDs de los elementos, el endpoint y los mensajes cuando no hay partido
// o hay varios.
async function runTeamAutofill({ feedbackId, teamAId, teamBId, endpoint, loadingMessage, noMatchMessage, multiMessagePrefix }) {
  const feedback = document.getElementById(feedbackId);
  feedback.textContent = loadingMessage;
  try {
    const matches = await api(endpoint);
    if (matches.length === 0) {
      feedback.textContent = noMatchMessage;
    } else if (matches.length === 1) {
      const okA = selectTeamOption(document.getElementById(teamAId), matches[0].team_a);
      const okB = selectTeamOption(document.getElementById(teamBId), matches[0].team_b);
      feedback.textContent =
        okA && okB
          ? `Completado: ${matches[0].team_a} vs ${matches[0].team_b} (${matches[0].block_name}).`
          : `No encontramos "${matches[0].team_a} vs ${matches[0].team_b}" en la lista de gol.gg -- elige los equipos a mano.`;
    } else {
      const list = matches.map((m) => `${m.team_a} vs ${m.team_b}`).join(", ");
      feedback.textContent = `${multiMessagePrefix}, elige los equipos a mano: ${list}.`;
    }
  } catch (e) {
    feedback.textContent = e.message;
  }
}

async function handleH2hAutofill() {
  await runTeamAutofill({
    feedbackId: "h2h-autofill-feedback",
    teamAId: "h2h-team-a",
    teamBId: "h2h-team-b",
    endpoint: "/api/generate/stats/today-match",
    loadingMessage: "Consultando calendario de hoy...",
    noMatchMessage: "No hay partido de LES programado para hoy.",
    multiMessagePrefix: "Hay varios partidos hoy",
  });
}

async function handleH2hGenerate() {
  const teamA = document.getElementById("h2h-team-a").value;
  const teamB = document.getElementById("h2h-team-b").value;
  if (!teamA || !teamB) {
    document.getElementById("h2h-results").innerHTML = '<div class="empty-state">Elige los dos equipos.</div>';
    return;
  }

  await generateResultCards({
    endpoint: "/api/generate/stats/head-to-head-preview",
    payload: { team_a: teamA, team_b: teamB },
    resultsElId: "h2h-results",
    btnId: "h2h-generate-btn",
    source: "h2h",
    metaFn: (r) => (r.angle === "historial" ? "Enfoque: historial" : "Enfoque: forma reciente"),
    loadingText: "Generando...",
  });
}

async function handleDuelAutofill() {
  await runTeamAutofill({
    feedbackId: "duel-autofill-feedback",
    teamAId: "duel-team-a",
    teamBId: "duel-team-b",
    endpoint: "/api/generate/duel/today-match",
    loadingMessage: "Consultando calendario de hoy/mañana...",
    noMatchMessage: "No hay partido de LES programado para hoy ni mañana.",
    multiMessagePrefix: "Hay varios partidos",
  });
}

async function handleDuelGenerate() {
  const teamA = document.getElementById("duel-team-a").value;
  const teamB = document.getElementById("duel-team-b").value;
  if (!teamA || !teamB) {
    document.getElementById("duel-results").innerHTML = '<div class="empty-state">Elige los dos equipos.</div>';
    return;
  }

  await generateResultCards({
    endpoint: "/api/generate/duel",
    payload: { team_a: teamA, team_b: teamB },
    resultsElId: "duel-results",
    btnId: "duel-generate-btn",
    source: "duel",
    metaFn: (r) => `${r.role} · ${r.subject}`,
    loadingText: "Generando...",
    emptyMessage: "No hay ningún carril con datos suficientes en ambos equipos para armar un duelo.",
  });
}

async function handleTopRankingGenerate() {
  const category = document.getElementById("top-ranking-category").value;
  if (!category) {
    document.getElementById("top-ranking-results").innerHTML = '<div class="empty-state">Elige una categoría.</div>';
    return;
  }

  await generateResultCards({
    endpoint: "/api/generate/top-ranking",
    payload: { category },
    resultsElId: "top-ranking-results",
    btnId: "top-ranking-generate-btn",
    source: "top-ranking",
    metaFn: (r) => (r.variant === "top1" ? "Foco en el líder" : "Top 3 resumido"),
    loadingText: "Consultando gol.gg...",
  });
}

async function handleStatsGenerate() {
  const rivalryTeamA = document.getElementById("rivalry-team-a").value;
  const rivalryTeamB = document.getElementById("rivalry-team-b").value;
  const usingRivalry = rivalryTeamA && rivalryTeamB;

  const rankedPlayerA = document.getElementById("ranked-player-a").value.trim();
  const rankedPlayerB = document.getElementById("ranked-player-b").value.trim();
  const usingRankedPlayers = rankedPlayerA && rankedPlayerB;

  const rankedTeamA = document.getElementById("ranked-team-a").value;
  const rankedTeamB = document.getElementById("ranked-team-b").value;
  const usingRankedTeams = rankedTeamA && rankedTeamB;

  const categories = [];
  if (document.getElementById("stats-teams").checked) categories.push("teams");
  if (document.getElementById("stats-players").checked) categories.push("players");
  if (document.getElementById("stats-ranked").checked) categories.push("ranked");

  if (!usingRivalry && !usingRankedPlayers && !usingRankedTeams && !categories.length) {
    setComposeFeedback(
      "Marca al menos una categoría (equipos, jugadores o ranked), elige los dos equipos de rivalidad, o elige un par a comparar en elo.",
      true
    );
    return;
  }
  const focus = document.getElementById("stats-focus").value.trim();
  const scope = document.querySelector('input[name="stats-scope"]:checked').value;

  const usesLolpros = categories.includes("ranked") || usingRankedPlayers || usingRankedTeams;
  setComposeFeedback(
    usesLolpros ? "Consultando gol.gg y lolpros.gg (puede tardar unos segundos)..." : "Consultando gol.gg...",
    false
  );
  await fillComposeFromGenerate(
    "/api/generate/stats",
    {
      categories,
      focus: focus || null,
      scope,
      rivalry_team_a: rivalryTeamA || null,
      rivalry_team_b: rivalryTeamB || null,
      ranked_player_a: rankedPlayerA || null,
      ranked_player_b: rankedPlayerB || null,
      ranked_team_a: rankedTeamA || null,
      ranked_team_b: rankedTeamB || null,
    },
    "Stat generado. Puedes editarlo antes de guardar o publicar."
  );
}

async function handleCalendarGenerate() {
  const leagues = [];
  if (document.getElementById("calendar-les").checked) leagues.push("les");
  if (document.getElementById("calendar-lec").checked) leagues.push("lec");
  if (document.getElementById("calendar-emea-masters").checked) leagues.push("emea_masters");

  if (!leagues.length) {
    setComposeFeedback("Marca al menos una liga (LES o LEC).", true);
    return;
  }
  setComposeFeedback("Consultando calendario...", false);
  await fillComposeFromGenerate(
    "/api/generate/calendar",
    { leagues },
    "Calendario generado. Puedes editarlo antes de guardar o publicar."
  );
}

// Esqueleto de carga: el texto queda como etiqueta accesible (aria-label).
function skeletonHtml(label, cards = 2) {
  const card = '<div class="skeleton-card"><div class="skeleton-line short"></div><div class="skeleton-line"></div><div class="skeleton-line mid"></div></div>';
  return `<div class="skeleton-wrap" role="status" aria-label="${escapeHtml(label || "Cargando...")}">${card.repeat(cards)}</div>`;
}

// Vista previa tipo tweet: refleja en vivo el texto, el contador y la imagen.
function updatePreview() {
  const textEl = document.getElementById("tweet-preview-text");
  if (!textEl) return;
  const text = document.getElementById("compose-content").value;
  textEl.textContent = text || "Vista previa: el tweet aparecerá aquí tal y como se vería en X.";
  textEl.classList.toggle("empty", !text);
  const count = countChars(text);
  const countEl = document.getElementById("tweet-preview-count");
  countEl.textContent = `${count} / ${TWEET_CHAR_LIMIT}`;
  countEl.classList.toggle("over", count > TWEET_CHAR_LIMIT);
  countEl.classList.toggle("warn", count > 260 && count <= TWEET_CHAR_LIMIT);
  const imageUrl = document.getElementById("image-picker").dataset.imageUrl || "";
  const img = document.getElementById("tweet-preview-img");
  if (imageUrl) img.src = imageUrl;
  else img.removeAttribute("src");
  img.hidden = !imageUrl;
}

function initPreview() {
  updatePreview();
  if (typeof MutationObserver === "function") {
    new MutationObserver(updatePreview).observe(document.getElementById("image-picker"), {
      attributes: true,
      attributeFilter: ["data-image-url"],
    });
  }
}

// ---------- Tema (claro / oscuro / automatico) ----------
const THEME_KEY = "ta-theme";
const THEME_LABELS = { auto: "automático", light: "claro", dark: "oscuro" };
const THEME_ICONS = { auto: "🌓", light: "☀️", dark: "🌙" };

function getThemePref() {
  try {
    const v = localStorage.getItem(THEME_KEY);
    return v === "light" || v === "dark" ? v : "auto";
  } catch (e) {
    return "auto";
  }
}

function applyTheme(pref) {
  const root = document.documentElement;
  if (pref === "auto") root.removeAttribute("data-theme");
  else root.setAttribute("data-theme", pref);
  const dark =
    pref === "dark" ||
    (pref === "auto" && typeof matchMedia === "function" && matchMedia("(prefers-color-scheme: dark)").matches);
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", dark ? "#192028" : "#0f6cb6");
  const btn = document.getElementById("theme-btn");
  if (btn) {
    btn.textContent = THEME_ICONS[pref];
    btn.setAttribute("aria-label", `Cambiar tema (${THEME_LABELS[pref]})`);
    btn.title = `Tema: ${THEME_LABELS[pref]}`;
  }
}

function initTheme() {
  applyTheme(getThemePref());
  const btn = document.getElementById("theme-btn");
  if (btn) {
    btn.addEventListener("click", () => {
      const order = ["auto", "light", "dark"];
      const next = order[(order.indexOf(getThemePref()) + 1) % order.length];
      try {
        if (next === "auto") localStorage.removeItem(THEME_KEY);
        else localStorage.setItem(THEME_KEY, next);
      } catch (e) {
        // sin localStorage: el tema solo dura esta sesion
      }
      applyTheme(next);
    });
  }
  if (typeof matchMedia === "function") {
    const mq = matchMedia("(prefers-color-scheme: dark)");
    const onChange = () => {
      if (getThemePref() === "auto") applyTheme("auto");
    };
    if (mq.addEventListener) mq.addEventListener("change", onChange);
  }
}

function updateCharCounter() {
  updatePreview();
  const text = document.getElementById("compose-content").value;
  const count = countChars(text);
  const counter = document.getElementById("compose-char-counter");
  counter.textContent = `${count} / ${TWEET_CHAR_LIMIT}`;
  counter.classList.remove("warn", "over");
  if (count > TWEET_CHAR_LIMIT) counter.classList.add("over");
  else if (count > 260) counter.classList.add("warn");
  document.getElementById("publish-now-btn").disabled = count > TWEET_CHAR_LIMIT || count === 0;
}

function setComposeFeedback(message, isError) {
  // En movil el mensaje queda debajo del editor y de la barra fija, fuera de
  // pantalla: los errores tambien salen como aviso flotante.
  if (message && isError) toast(message, "error");
  const el = document.getElementById("compose-feedback");
  el.textContent = message || "";
  el.classList.toggle("error", !!isError);
  el.classList.toggle("success", !isError && !!message);
}

// Patron compartido por los modos de Compose que generan texto y lo vuelcan
// en el editor (Calendario, Stats): pegarle al endpoint,
// llenar compose-content, y mostrar feedback de exito/error.
async function fillComposeFromGenerate(endpoint, payload, successMessage) {
  const generateButtons = document.querySelectorAll("#tab-compose button[id$='-generate-btn']");
  generateButtons.forEach((b) => (b.disabled = true));
  try {
    const result = await api(endpoint, { method: "POST", body: JSON.stringify(payload) });
    document.getElementById("compose-content").value = result.content;
    updateCharCounter();
    // Re-arma el selector de imagen con las sugerencias de esta generacion
    // (ej. el escudo del equipo, si el resultado es de un equipo puntual) --
    // no se pisa una imagen ya elegida a mano si esta generacion no sugiere nada.
    const imagePicker = document.getElementById("image-picker");
    if (result.suggested_teams && result.suggested_teams.length) {
      imagePicker.innerHTML = imagePickerHtml();
      bindImagePicker(imagePicker, { suggestedTeams: result.suggested_teams });
    }
    attachCardButton(imagePicker, result.card);
    if (result.card) autoAttachImage(imagePicker, { card: result.card });
    renderThread(result.thread || []);
    setComposeFeedback(successMessage, false);
    return result;
  } catch (e) {
    setComposeFeedback(e.message, true);
  } finally {
    generateButtons.forEach((b) => (b.disabled = false));
  }
}

// Publicar un hilo en X: todas las partes encadenadas (cada una responde a la
// anterior). Si una falla, el boton pasa a "Continuar hilo" y retoma desde esa
// parte, sin volver a publicar las que ya salieron.
function bindPublishThreadButton(button, getParts, source, getImageUrl) {
  let pending = null; // ids (en orden) que faltan por publicar tras un fallo
  let done = false;
  const label = button.textContent;
  button.addEventListener("click", async () => {
    await withBusy([button], async () => {
      try {
        if (!pending) {
          const parts = getParts().map((p) => p.trim());
          if (parts.some((p) => !p)) throw new Error("Hay partes del hilo vacías.");
          const over = parts.findIndex((p) => countChars(p) > TWEET_CHAR_LIMIT);
          if (over >= 0) throw new Error(`La parte ${over + 1} supera los ${TWEET_CHAR_LIMIT} caracteres.`);
          const ok = await confirmDialog(
            `¿Publicar el hilo de ${parts.length} tweets en X? Se publican encadenados y es irreversible.`
          );
          if (!ok) return;
          const res = await api("/api/tweets/thread", {
            method: "POST",
            body: JSON.stringify({ parts, source, image_url: getImageUrl ? getImageUrl() || null : null }),
          });
          if (!res.error) {
            toast(`Hilo publicado (${res.published} tweets).`, "success");
            done = true;
            return;
          }
          pending = res.tweets.filter((t) => t.status !== "published").map((t) => t.id);
          throw new Error(`${res.error}. Pulsa "Continuar hilo" para seguir desde ahí.`);
        }
        while (pending.length) {
          const published = await api(`/api/tweets/${pending[0]}/publish`, { method: "POST" });
          if (published.status !== "published") {
            throw new Error(`No se pudo publicar: ${published.error_message}`);
          }
          pending.shift();
        }
        pending = null;
        toast("Hilo completado.", "success");
        done = true;
      } catch (e) {
        toast(e.message, "error");
      }
    });
    // withBusy reactiva el boton al terminar: un hilo ya publicado no se repite.
    button.textContent = done ? "Hilo publicado" : pending ? "Continuar hilo" : label;
    button.disabled = done;
  });
}

// Hilo (Resultados cuando no caben en un tweet): una tarjeta por parte con
// Guardar / Copiar / Abrir en X, y "Copiar todo el hilo".
function renderThread(parts) {
  let host = document.getElementById("thread-results");
  if (!host) {
    host = document.createElement("div");
    host.id = "thread-results";
    document.getElementById("compose-feedback").insertAdjacentElement("afterend", host);
  }
  if (!parts.length) {
    host.innerHTML = "";
    return;
  }
  host.innerHTML =
    `<div class="card-meta">Hilo de ${parts.length} tweets</div>
    <p class="hint thread-steps-hint">Para revisarlo en X antes de publicar: abre la parte 1 con «Abrir en X» y publícala; copia su enlace (Compartir → Copiar enlace) y pégalo en la parte 2, que se abrirá ya como respuesta. Repite hasta la última.</p>` +
    parts
      .map(
        (part, i) => `
    <div class="card thread-card">
      <div class="card-meta">${i + 1}/${parts.length}</div>
      <textarea class="card-edit thread-part" rows="4" aria-label="Parte ${i + 1} del hilo (editable)">${escapeHtml(part)}</textarea>
      ${
        i > 0
          ? `<input type="url" inputmode="url" class="thread-reply-link" placeholder="Enlace de la parte ${i} ya publicada en X" aria-label="Enlace de la parte ${i} ya publicada en X" />`
          : ""
      }
      <div class="card-actions">
        <button type="button" class="thread-save-btn">Guardar</button>
        <button type="button" class="thread-copy-btn">Copiar</button>
        <button type="button" class="thread-open-x-btn">${i > 0 ? "Abrir en X como respuesta" : "Abrir en X"}</button>
      </div>
    </div>`
      )
      .join("") +
    `<div class="card-actions">
      <button type="button" id="thread-copy-all-btn">Copiar todo el hilo</button>
      <button type="button" id="thread-publish-btn" class="primary">Publicar hilo en X</button>
    </div>`;
  const composeImage = () => document.getElementById("image-picker").dataset.imageUrl;
  const mode = document.querySelector('input[name="mode"]:checked')?.value || "manual";
  host.querySelectorAll(".thread-card").forEach((card, i) => {
    const getText = () => card.querySelector(".thread-part").value;
    bindSaveButton(card.querySelector(".thread-save-btn"), getText, mode);
    bindCopyButton(card.querySelector(".thread-copy-btn"), getText);
    const linkInput = card.querySelector(".thread-reply-link");
    const getReplyTo = linkInput
      ? () => {
          const id = tweetIdFromLink(linkInput.value);
          if (!id) {
            toast(`Pega antes el enlace de la parte ${i} ya publicada en X.`, "error");
            linkInput.focus();
          }
          return id || null;
        }
      : undefined;
    // La imagen del hilo va solo en la primera parte, como al publicar.
    bindOpenXButton(card.querySelector(".thread-open-x-btn"), getText, i === 0 ? composeImage : null, getReplyTo);
  });
  bindPublishThreadButton(
    host.querySelector("#thread-publish-btn"),
    () => Array.from(host.querySelectorAll(".thread-part")).map((t) => t.value),
    mode,
    composeImage
  );
  bindCopyButton(host.querySelector("#thread-copy-all-btn"), () =>
    Array.from(host.querySelectorAll(".thread-part"))
      .map((t) => t.value)
      .join("\n\n")
  );
}

// Tweet ya creado en el ultimo intento de "Publicar ahora" que fallo: si el
// usuario reintenta sin cambiar nada, se reintenta ESE tweet en vez de crear
// otro (antes cada reintento dejaba un tweet "fallido" duplicado).
let pendingComposeTweet = null;

function handleSave(publishNow) {
  const buttons = [document.getElementById("save-draft-btn"), document.getElementById("publish-now-btn")];
  return withBusy(buttons, () => doHandleSave(publishNow));
}

async function doHandleSave(publishNow) {
  const content = document.getElementById("compose-content").value.trim();
  if (!content) {
    setComposeFeedback("El contenido no puede estar vacío.", true);
    return;
  }
  if (countChars(content) > TWEET_CHAR_LIMIT) {
    setComposeFeedback(`El tweet supera el límite de ${TWEET_CHAR_LIMIT} caracteres.`, true);
    return;
  }
  const mode = document.querySelector('input[name="mode"]:checked').value;

  if (publishNow) {
    const confirmed = await confirmDialog("¿Publicar este tweet ahora en X? Esta acción es pública e irreversible.");
    if (!confirmed) return;
  }

  const imageUrl = document.getElementById("image-picker").dataset.imageUrl || null;

  try {
    const reuse =
      publishNow &&
      pendingComposeTweet &&
      pendingComposeTweet.content === content &&
      pendingComposeTweet.imageUrl === imageUrl;
    const tweet = reuse
      ? { id: pendingComposeTweet.id }
      : await api("/api/tweets", {
          method: "POST",
          body: JSON.stringify({ content, source: mode, image_url: imageUrl }),
        });
    pendingComposeTweet = null;

    if (!publishNow) {
      setComposeFeedback("Borrador guardado.", false);
      resetCompose();
      return;
    }

    pendingComposeTweet = { id: tweet.id, content, imageUrl };
    const published = await api(`/api/tweets/${tweet.id}/publish`, { method: "POST" });
    if (published.status === "published") {
      pendingComposeTweet = null;
      setComposeFeedback(`Tweet publicado (id ${published.tweet_id}).`, false);
      resetCompose();
    } else {
      setComposeFeedback(`No se pudo publicar: ${published.error_message}`, true);
    }
  } catch (e) {
    setComposeFeedback(e.message, true);
  }
}

function resetCompose() {
  pendingComposeTweet = null;
  document.getElementById("compose-content").value = "";
  const imagePicker = document.getElementById("image-picker");
  imagePicker.innerHTML = imagePickerHtml();
  bindImagePicker(imagePicker);
  updateCharCounter();
}

// ---------- Drafts ----------
async function loadDrafts() {
  const container = document.getElementById("drafts-list");
  container.innerHTML = skeletonHtml("Cargando...", 2);
  try {
    const drafts = await api("/api/tweets?status=draft");
    if (!drafts.length) {
      container.innerHTML = '<div class="empty-state">No hay borradores. Crea uno en Compose.</div>';
      return;
    }
    container.innerHTML = drafts.map(draftCardHtml).join("");
    drafts.forEach((d) => bindDraftCard(d));
  } catch (e) {
    container.innerHTML = `<div class="empty-state">Error cargando borradores: ${escapeHtml(e.message)}</div>`;
  }
}

function draftCardHtml(tweet) {
  return `
    <div class="card" data-id="${tweet.id}">
      <div class="card-header">
        <span class="badge badge-draft">Borrador</span>
        <span class="card-meta">${formatDate(tweet.created_at)} · ${escapeHtml(tweet.source)}</span>
      </div>
      <textarea class="card-edit" rows="3">${escapeHtml(tweet.content)}</textarea>
      <div class="char-counter draft-char-counter">0 / 280</div>
      ${imagePickerHtml()}
      <div class="card-actions">
        <button class="save-edit-btn">Guardar cambios</button>
        <button class="copy-draft-btn">Copiar</button>
        <button class="open-x-draft-btn" title="Abre X con el texto listo (con imagen: se copia, pégala con Ctrl+V)">Abrir en X</button>
        <button class="share-draft-btn" hidden>Compartir</button>
        <button class="publish-btn primary">Publicar ahora</button>
        <button class="delete-btn">Eliminar</button>
      </div>
      <div class="feedback card-feedback"></div>
    </div>
  `;
}

function bindDraftCard(tweet) {
  const card = document.querySelector(`#drafts-list .card[data-id="${tweet.id}"]`);
  const textarea = card.querySelector(".card-edit");
  const counter = card.querySelector(".draft-char-counter");
  const feedback = card.querySelector(".card-feedback");

  const updateCounter = () => {
    const count = countChars(textarea.value);
    counter.textContent = `${count} / ${TWEET_CHAR_LIMIT}`;
    counter.classList.remove("warn", "over");
    if (count > TWEET_CHAR_LIMIT) counter.classList.add("over");
    else if (count > 260) counter.classList.add("warn");
  };
  textarea.addEventListener("input", updateCounter);
  updateCounter();

  bindImagePicker(card, { initialUrl: tweet.image_url || null });
  bindCopyButton(card.querySelector(".copy-draft-btn"), () => textarea.value);
  bindOpenXButton(card.querySelector(".open-x-draft-btn"), () => textarea.value, () => card.dataset.imageUrl);
  bindShareButton(card.querySelector(".share-draft-btn"), () => textarea.value, () => card.dataset.imageUrl || "");

  const setFeedback = (message, isError) => {
    feedback.textContent = message;
    feedback.classList.toggle("error", isError);
    feedback.classList.toggle("success", !isError);
  };
  const actionButtons = [".save-edit-btn", ".publish-btn", ".delete-btn"].map((sel) => card.querySelector(sel));
  const busy = (fn) => () => withBusy(actionButtons, fn);

  card.querySelector(".save-edit-btn").addEventListener("click", busy(async () => {
    try {
      await api(`/api/tweets/${tweet.id}`, {
        method: "PUT",
        body: JSON.stringify({ content: textarea.value, image_url: card.dataset.imageUrl || null }),
      });
      setFeedback("Guardado.", false);
    } catch (e) {
      setFeedback(e.message, true);
    }
  }));

  card.querySelector(".publish-btn").addEventListener("click", busy(async () => {
    if (!(await confirmDialog("¿Publicar este tweet ahora en X? Esta acción es pública e irreversible."))) return;
    try {
      await api(`/api/tweets/${tweet.id}`, {
        method: "PUT",
        body: JSON.stringify({ content: textarea.value, image_url: card.dataset.imageUrl || null }),
      });
      const published = await api(`/api/tweets/${tweet.id}/publish`, { method: "POST" });
      if (published.status === "published") {
        loadDrafts();
      } else {
        // Un fallo deja el tweet "failed" y ya no se podria editar ni volver
        // a publicar desde aqui: se devuelve a borrador para reintentar.
        await returnToDraft(tweet.id);
        setFeedback(`No se pudo publicar: ${published.error_message}`, true);
      }
    } catch (e) {
      await returnToDraft(tweet.id);
      setFeedback(e.message, true);
    }
  }));

  card.querySelector(".delete-btn").addEventListener("click", busy(async () => {
    if (!(await confirmDialog("¿Eliminar este borrador?"))) return;
    try {
      await api(`/api/tweets/${tweet.id}`, { method: "DELETE" });
      loadDrafts();
    } catch (e) {
      setFeedback(e.message, true);
    }
  }));
}

async function returnToDraft(id) {
  try {
    const current = await api(`/api/tweets/${id}`);
    // Solo "failed": un "publishing" puede seguir en curso en el servidor
    // (p. ej. se corto la red) y reabrirlo arriesgaria publicarlo dos veces.
    if (current.status === "failed") {
      await api(`/api/tweets/${id}/retry`, { method: "POST" });
    }
  } catch (e) {
    // sin red: el tweet sigue en el Historial como fallido, con su Reintentar
  }
}

// ---------- History ----------
async function loadHistory() {
  const container = document.getElementById("history-list");
  container.innerHTML = skeletonHtml("Cargando...", 2);
  try {
    const [published, failed] = await Promise.all([
      api("/api/tweets?status=published"),
      api("/api/tweets?status=failed"),
    ]);
    // Los importados del CSV de X (publicados fuera de la app) solo cuentan en Stats.
    const items = [...published.filter((t) => t.source !== "x-import"), ...failed].sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
    if (!items.length) {
      container.innerHTML = '<div class="empty-state">Todavía no hay tweets publicados ni fallidos.</div>';
      return;
    }
    container.innerHTML = items.map(historyCardHtml).join("");
    items.filter((i) => i.status === "failed").forEach((i) => bindRetryButton(i));
    bindHistoryCopyButtons(items);
  } catch (e) {
    container.innerHTML = `<div class="empty-state">Error cargando historial: ${escapeHtml(e.message)}</div>`;
  }
}

function historyCardHtml(tweet) {
  const badgeClass = tweet.status === "published" ? "badge-published" : "badge-failed";
  const label = tweet.status === "published" ? "Publicado" : "Fallido";
  const link =
    tweet.status === "published" && tweet.tweet_id
      ? `<a href="https://x.com/i/web/status/${encodeURIComponent(tweet.tweet_id)}" target="_blank" rel="noopener">Ver en X</a>`
      : "";
  const error = tweet.error_message ? `<div class="card-error">${escapeHtml(tweet.error_message)}</div>` : "";
  const retryBtn = tweet.status === "failed" ? `<button class="retry-btn" data-id="${tweet.id}">Reintentar</button>` : "";
  const image = tweet.image_url ? `<img class="image-preview" src="${escapeHtml(tweet.image_url)}" alt="Imagen adjunta al tweet" />` : "";
  return `
    <div class="card" data-id="${tweet.id}">
      <div class="card-header">
        <span class="badge ${badgeClass}">${label}</span>
        <span class="card-meta">${formatDate(tweet.published_at || tweet.created_at)}</span>
      </div>
      <div class="card-content">${escapeHtml(tweet.content)}</div>
      ${image}
      ${error}
      <div class="card-actions">${link}<button class="copy-history-btn" data-id="${tweet.id}">Copiar</button>${retryBtn}</div>
    </div>
  `;
}

function bindRetryButton(tweet) {
  const btn = document.querySelector(`#history-list .retry-btn[data-id="${tweet.id}"]`);
  if (!btn) return;
  btn.addEventListener("click", () =>
    withBusy([btn], async () => {
      try {
        await api(`/api/tweets/${tweet.id}/retry`, { method: "POST" });
        switchTab("drafts");
      } catch (e) {
        toast(e.message, "error");
      }
    })
  );
}

function bindHistoryCopyButtons(items) {
  items.forEach((tweet) => {
    const btn = document.querySelector(`#history-list .copy-history-btn[data-id="${tweet.id}"]`);
    if (btn) bindCopyButton(btn, () => tweet.content);
  });
}

// ---------- Stats ----------
const numberFmt = new Intl.NumberFormat("es-ES");

function fmtNum(value) {
  return value === null || value === undefined ? "–" : numberFmt.format(value);
}

function fmtRate(value) {
  return value === null || value === undefined ? "–" : `${String(value).replace(".", ",")} %`;
}

function statsDays() {
  return document.getElementById("stats-days").value || "30";
}

async function loadStats() {
  const container = document.getElementById("stats-content");
  container.innerHTML = skeletonHtml("Cargando...", 2);
  try {
    const data = await api(`/api/stats/summary?days=${encodeURIComponent(statsDays())}`);
    container.innerHTML = statsHtml(data);
  } catch (e) {
    container.innerHTML = `<div class="empty-state">Error cargando estadísticas: ${escapeHtml(e.message)}</div>`;
  }
}

async function refreshStats() {
  const btn = document.getElementById("stats-refresh-btn");
  btn.disabled = true;
  try {
    const r = await api(`/api/stats/refresh?days=${encodeURIComponent(statsDays())}`, { method: "POST" });
    let msg = `Métricas actualizadas: ${r.updated} tweets.`;
    if (r.skipped_recent) msg += ` ${r.skipped_recent} ya estaban al día (menos de 1 h).`;
    if (r.missing) msg += ` ${r.missing} no aparecen en X (¿borrados?).`;
    toast(msg, "success");
    await loadStats();
  } catch (e) {
    toast(e.message, "error");
  } finally {
    btn.disabled = false;
  }
}

async function importStatsCsv(file) {
  const btn = document.getElementById("stats-import-btn");
  const form = new FormData();
  form.append("file", file);
  form.append("include_external", document.getElementById("stats-import-external").checked ? "true" : "false");
  btn.disabled = true;
  try {
    const r = await api("/api/stats/import-csv", { method: "POST", body: form });
    const parts = [`${r.updated} de la app actualizados`];
    if (r.added) parts.push(`${r.added} de fuera añadidos`);
    if (r.external_updated) parts.push(`${r.external_updated} de fuera actualizados`);
    if (r.skipped_external) parts.push(`${r.skipped_external} de fuera sin importar`);
    if (r.skipped_replies) parts.push(`${r.skipped_replies} respuestas omitidas`);
    if (r.skipped_invalid) parts.push(`${r.skipped_invalid} filas sin datos válidos`);
    toast(`CSV importado (${r.rows} filas): ${parts.join(", ")}.`, "success");
    await loadStats();
  } catch (e) {
    toast(e.message, "error");
  } finally {
    btn.disabled = false;
  }
}

function statsTableHtml(title, firstCol, rows) {
  if (!rows.length) return "";
  const best = Math.max(...rows.map((r) => r.avg_impressions));
  const body = rows
    .map((r) => {
      const width = best ? Math.max(2, Math.round((60 * r.avg_impressions) / best)) : 0;
      const cls = best && r.avg_impressions === best && rows.length > 1 ? ' class="stats-best"' : "";
      return `<tr${cls}><td>${escapeHtml(r.label)}</td><td>${fmtNum(r.posts)}</td>
        <td>${fmtNum(r.avg_impressions)}<span class="stats-bar" style="width:${width}px" aria-hidden="true"></span></td>
        <td>${fmtNum(r.avg_engagements)}</td><td>${fmtRate(r.engagement_rate)}</td></tr>`;
    })
    .join("");
  return `<div class="stats-section"><h3>${escapeHtml(title)}</h3><div class="stats-table-wrap"><table class="stats-table">
    <thead><tr><th>${escapeHtml(firstCol)}</th><th>Posts</th><th>Impr. media</th><th>Interacc. media</th><th>Engagement</th></tr></thead>
    <tbody>${body}</tbody></table></div></div>`;
}

function statsHtml(data) {
  if (!data.published) {
    return '<div class="empty-state">No hay tweets publicados desde la app en este periodo.</div>';
  }
  if (!data.measured) {
    return `<div class="empty-state">Hay ${fmtNum(data.published)} tweets publicados, pero todavía sin métricas. Pulsa «Actualizar desde X» o importa el CSV de X.</div>`;
  }
  const t = data.totals;
  const kpis = [
    ["Impresiones", fmtNum(t.impressions)],
    ["Interacciones", fmtNum(t.engagements)],
    ["Engagement", fmtRate(t.engagement_rate)],
    ["Likes", fmtNum(t.likes)],
    ["Retweets", fmtNum(t.retweets)],
    ["Respuestas", fmtNum(t.replies)],
  ]
    .map(([label, value]) => `<div class="stats-kpi"><div class="stats-kpi-value">${value}</div><div class="stats-kpi-label">${label}</div></div>`)
    .join("");
  const updated = data.last_updated ? `Última actualización: ${formatDate(data.last_updated)} · ` : "";
  const top = data.top
    .map((tw) => {
      const link = tw.tweet_id
        ? `<a href="https://x.com/i/web/status/${encodeURIComponent(tw.tweet_id)}" target="_blank" rel="noopener">Ver en X</a>`
        : "";
      return `<div class="card"><div class="card-header"><span class="card-meta">${escapeHtml(tw.source_label)} · ${tw.published_at ? formatDate(tw.published_at) : ""}</span></div>
        <div class="card-content">${escapeHtml(tw.content)}</div>
        <div class="card-meta">👁 ${fmtNum(tw.impressions)} · ❤️ ${fmtNum(tw.likes)} · 🔁 ${fmtNum(tw.retweets)} · 💬 ${fmtNum(tw.replies)} · 🔖 ${fmtNum(tw.bookmarks)}</div>
        <div class="card-actions">${link}</div></div>`;
    })
    .join("");
  return `
    <p class="hint">${updated}${fmtNum(data.measured)} de ${fmtNum(data.published)} tweets con métricas.</p>
    <div class="stats-kpis">${kpis}</div>
    ${statsTableHtml("Por formato", "Formato", data.by_source)}
    ${statsTableHtml("Por hora de publicación (Madrid)", "Hora", data.by_hour)}
    ${statsTableHtml("Por día de la semana", "Día", data.by_weekday)}
    <div class="stats-section"><h3>Mejores tweets</h3><div class="list">${top}</div></div>`;
}

// ---------- Sesion ----------
async function initLogout() {
  try {
    const status = await api("/api/auth/status");
    if (!status.enabled) return;
    const btn = document.getElementById("logout-btn");
    btn.hidden = false;
    btn.addEventListener("click", async () => {
      await api("/api/auth/logout", { method: "POST" });
      navigator.serviceWorker?.controller?.postMessage("clear-cache");
      window.location.replace("/login");
    });
  } catch (e) {
    // silencioso: sin boton de salir, el resto de la app sigue andando
  }
}

async function showVersion() {
  const el = document.getElementById("app-version");
  try {
    const v = await api("/api/version");
    const when = new Date(v.started_at).toLocaleString();
    let status = "";
    if (v.up_to_date === true) status = ' · <span class="version-ok">✓ última versión</span>';
    else if (v.up_to_date === false) {
      status = ` · <span class="version-old">hay una nueva (${escapeHtml(v.latest)}), recarga en unos minutos</span>`;
    }
    el.innerHTML = `Versión ${escapeHtml(v.commit)} · iniciada ${escapeHtml(when)}${status}`;
  } catch (e) {
    // silencioso: la version es informativa, no bloquea la app
  }
}

function initBackup() {
  const feedback = document.getElementById("backup-feedback");
  const fileInput = document.getElementById("backup-import-file");
  const say = (text) => {
    feedback.textContent = text;
  };

  document.getElementById("backup-export-btn").addEventListener("click", async () => {
    try {
      const data = await api("/api/backup");
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = `tweet-automation-backup-${new Date().toISOString().slice(0, 10)}.json`;
      link.click();
      // Revocar en el acto puede cancelar la descarga en Firefox/Safari.
      setTimeout(() => URL.revokeObjectURL(link.href), 10000);
      say(`Descargados ${data.tweets.length} tweets.`);
    } catch (e) {
      say(`Error: ${e.message}`);
    }
  });

  document.getElementById("backup-import-btn").addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", async () => {
    const file = fileInput.files[0];
    if (!file) return;
    try {
      const body = JSON.parse(await file.text());
      const res = await api("/api/restore", { method: "POST", body: JSON.stringify(body) });
      say(`Restaurado: ${res.tweets_added} tweets nuevos.`);
      loadDrafts();
    } catch (e) {
      say(`Error: ${e.message}`);
    } finally {
      fileInput.value = "";
    }
  });
}

// ---------- Init ----------
function restoreComposeDraft() {
  try {
    const text = sessionStorage.getItem(COMPOSE_DRAFT_KEY);
    if (!text) return;
    sessionStorage.removeItem(COMPOSE_DRAFT_KEY);
    const area = document.getElementById("compose-content");
    if (area && !area.value) {
      area.value = text;
      area.dispatchEvent(new Event("input"));
      toast("Recuperado el texto que tenías al caducar la sesión.", "success");
    }
  } catch (e) {
    // sin sessionStorage: nada que recuperar
  }
}

document.addEventListener("DOMContentLoaded", () => {
  ensureToastHost();
  initTheme();
  initTabs();
  initCompose();
  initPreview();
  checkConfig();
  showVersion();
  initBackup();
  initLogout();
  restoreComposeDraft();
});

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}

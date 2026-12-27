import { $, api, artistName, workDate, search, toast, updateFavorite } from "./common.js";

const styles = {
  auto: ["自动适配", "根据画作与主屏比例选择排版"],
  gallery: ["画廊", "全幅铺满屏幕，左下角展示作品信息"],
  minimal: ["极简", "全幅铺满屏幕，底部保留一行细字"],
  label: ["展签", "左侧作品，右侧米白展签"],
  editorial: ["杂志", "上方作品，下方深色刊头与标题"],
  mono: ["黑白", "去色画面搭配细线边框"],
  poster: ["海报", "米白底色，粗边框与大号标题"],
  archive: ["档案", "等宽文字搭配馆藏编号"],
  pedestal: ["基座", "深色背景，完整保留作品，适合竖幅"],
  column: ["侧栏", "左侧保留完整作品，右侧为深色信息栏"],
};
export const styleName = key => styles[key]?.[0] || key;
let available = Object.keys(styles);
api("/api/styles").then(({ styles }) => {
  available = styles.filter(key => key !== "random");
}).catch(() => {});

const drawer = $("drawer");
let current;
let applying = null;

function link(element, url) {
  element.hidden = !/^https?:\/\//i.test(url);
  if (!element.hidden) element.href = url;
}

async function loadNotes(work, lang) {
  work.notesController?.abort();
  work.notesController = new AbortController();
  const { signal } = work.notesController;
  $("notesText").textContent = "加载中…";
  $("notesSrc").hidden = true;
  document.querySelectorAll("[data-lang]").forEach(b => {
    b.setAttribute("aria-pressed", String(b.dataset.lang === lang));
    b.onclick = () => loadNotes(work, b.dataset.lang);
  });
  try {
    const { note } = await api("/api/notes/" + work.id + "?lang=" + lang, { signal });
    if (signal.aborted || work !== current) return;
    const text = note?.extract?.trim();
    // 初次没有简介时整段隐藏；切换语言后仍保留返回原语言的入口。
    if (!text && $("notes").hidden) return;
    $("notes").hidden = false;
    $("notesText").textContent = text || "暂无该语言的简介";
    if (text) link($("notesSrc"), note.url);
  } catch {
    if (signal.aborted || work !== current) return;
    $("notes").hidden = false;
    $("notesText").textContent = "简介加载失败，点击语言重试";
  }
}

function cancelImages(work) {
  work.previewRequest?.abort();
  if (work.blobURL) URL.revokeObjectURL(work.blobURL);
  work.blobURL = null;
  for (const image of work.images) {
    image.onload = image.onerror = null;
    image.removeAttribute("src");
  }
  work.images = [];
}

function cancelDetails() {
  if (!current) return;
  current.controller.abort();
  current.notesController?.abort();
  cancelImages(current);
  $("detailImg").removeAttribute("src");
  current = null;
}

// 原作先显示缓存图，高清图和预览都只允许更新当前选中的作品与风格。
async function showImage(preview) {
  const work = current;
  cancelImages(work);
  work.preview = preview;
  const { info, id, style } = work;
  const request = ++work.sequence;
  const active = () => drawer.open && current === work && request === work.sequence;
  $("original").setAttribute("aria-pressed", String(!preview));
  $("showPreview").setAttribute("aria-pressed", String(preview));
  $("sectionName").textContent = preview ? "壁纸预览" : "作品详情";
  $("imgRetry").hidden = true;
  $("imgRetry").onclick = () => showImage(preview);
  $("imgState").textContent = preview ? "正在生成预览…" : "正在加载作品…";
  $("detailImg").hidden = true;

  function display(url) {
    const target = $("detailImg");
    target.src = url;
    target.alt = info.title + (preview ? " · " + styleName(style) + "壁纸预览" : "");
    target.hidden = false;
    $("imgRetry").hidden = true;
    $("imgState").textContent = "";
  }
  function failed() {
    if (!active() || !$("detailImg").hidden) return;
    $("imgState").textContent = preview ? "暂时无法生成预览" : "图片加载失败";
    $("imgRetry").hidden = false;
  }
  if (preview) {
    work.previewRequest = new AbortController();
    try {
      const response = await fetch("/api/preview/" + id + "?style=" + encodeURIComponent(style),
        { signal: work.previewRequest.signal });
      if (!response.ok) return failed();
      const blob = await response.blob();
      if (!active()) return;
      work.blobURL = URL.createObjectURL(blob);
      const image = new Image();
      work.images.push(image);
      image.src = work.blobURL;
      await image.decode();
      if (!active()) return;
      work.resolved = response.headers.get("X-Wallpaper-Style");
      if (style === "auto" && work.resolved) {
        $("styleHint").textContent = "已选" + styleName(work.resolved) + " · " + styles[work.resolved][1];
      }
      display(image.src);
    } catch { failed(); }
  } else {
    const thumb = new Image();
    const full = new Image();
    work.images.push(thumb, full);
    let fullShown = false;
    thumb.onload = () => { if (active() && !fullShown) display(thumb.src); };
    thumb.onerror = failed;
    full.onload = () => {
      if (!active()) return;
      fullShown = true;
      display(full.src);
    };
    thumb.src = info.thumb;
    full.src = info.image;
  }
}

// 切换风格、系列或重新打开详情时，正在执行的应用任务仍属于原作品和原风格。
function updateApplyStatus(message = "") {
  const button = $("applyBtn");
  button.disabled = !!applying;
  button.querySelector("span").textContent = applying ? "正在设置壁纸…" : "设为壁纸";
  if (applying) {
    const same = applying.id === current?.id && applying.style === current.style;
    message = same ? "正在获取高清原图并排版，关闭详情后仍会继续。"
      : "正在设置《" + applying.title + "》的" + styleName(applying.style) + "壁纸，请稍候。";
  }
  $("dstatus").textContent = message;
}

function selectStyle(style, preview = true) {
  current.style = style;
  current.resolved = null;
  for (const button of $("styles").children) {
    button.setAttribute("aria-pressed", String(button.dataset.style === style));
  }
  $("styleHint").textContent = styles[style]?.[1] || style;
  updateApplyStatus();
  showImage(preview);
}

function renderDetails(work) {
  const { info, id, group } = work;
  $("detailTitle").textContent = info.title;
  $("artistLink").textContent = artistName(info);
  $("artistLink").disabled = !info.artist || info.artist === "Unknown artist";
  $("artistLink").onclick = () => {
    drawer.close();
    search(info.artist);
  };
  $("date").textContent = workDate(info) ? "  ·  " + workDate(info) : "";
  updateFavorite($("dfavBtn"), id);
  $("meta").replaceChildren();
  for (const [label, value] of [
    ["馆藏部门", info.department], ["材质", info.medium], ["文化", info.culture],
    ["尺寸", info.dimensions], ["来源", info.creditLine], ["藏品编号", info.accessionNumber],
  ]) {
    if (!value) continue;
    const key = document.createElement("dt");
    const description = document.createElement("dd");
    key.textContent = label;
    description.textContent = value;
    $("meta").append(key, description);
  }
  link($("source"), info.url);
  $("series").hidden = group.length < 2;
  $("gIdx").textContent = (group.indexOf(id) + 1) + " / " + group.length;
  $("styles").replaceChildren(...available.map(key => {
    const button = document.createElement("button");
    button.dataset.style = key;
    button.title = key;
    button.textContent = styleName(key);
    button.onclick = () => selectStyle(key);
    return button;
  }));
  $("random").onclick = () => {
    const other = available.filter(key => key !== "auto" && key !== (work.resolved || work.style));
    if (other.length) selectStyle(other[Math.floor(Math.random() * other.length)]);
  };
  selectStyle(available.includes(work.style) ? work.style : "auto", work.preview);
  $("detail").hidden = false;
  $("detailState").hidden = true;
  $("notes").hidden = true;
  loadNotes(work, "zh");
}

export async function openDetail(id, { style, preview = false, group } = {}) {
  const nav = [$("gNext"), $("gPrev")].find(button => button === document.activeElement);
  cancelDetails();
  const work = { id, style, preview, group, controller: new AbortController(), sequence: 0, images: [] };
  current = work;
  $("sectionName").textContent = preview ? "壁纸预览" : "作品详情";
  $("detailTitle").textContent = $("sectionName").textContent;
  $("detail").hidden = true;
  $("detailState").hidden = false;
  $("detailState").textContent = "正在加载作品…";
  $("dialogToast").hidden = true;
  if (!drawer.open) drawer.showModal();
  else $("drawerClose").focus({ preventScroll: true });
  drawer.scrollTop = 0;
  $("detail").querySelector(".details").scrollTop = 0;
  try {
    const data = await api("/api/work/" + id, { signal: work.controller.signal });
    if (work !== current || !drawer.open) return;
    work.info = data;
    work.group = group || data.group?.ids || [id];
    renderDetails(work);
    if (nav && document.activeElement === $("drawerClose")) nav.focus({ preventScroll: true });
  } catch (error) {
    if (work !== current || !drawer.open) return;
    const retry = document.createElement("button");
    retry.className = "button secondary";
    retry.textContent = "重试";
    retry.onclick = () => openDetail(id, { style, preview, group });
    $("detailState").replaceChildren(error.message, retry);
  }
}

function step(offset) {
  if (!current?.group || current.group.length < 2) return;
  const { group, id, style, preview } = current;
  const next = (group.indexOf(id) + offset + group.length) % group.length;
  openDetail(group[next], { group, style, preview });
}
$("gPrev").onclick = () => step(-1);
$("gNext").onclick = () => step(1);
let start;
const stage = drawer.querySelector(".stage");
stage.ontouchstart = e => { start = e.touches.length === 1 ? e.touches[0] : null; };
stage.ontouchcancel = () => { start = null; };
stage.ontouchend = e => {
  if (!start || e.touches.length) return;
  const end = e.changedTouches[0];
  const dx = end.clientX - start.clientX;
  const dy = end.clientY - start.clientY;
  start = null;
  if (Math.abs(dx) > Math.max(45, Math.abs(dy))) step(dx > 0 ? -1 : 1);
};
drawer.onkeydown = e => {
  if (e.altKey || e.metaKey || e.ctrlKey || e.shiftKey || e.isComposing) return;
  if (e.key === "ArrowLeft") step(-1);
  if (e.key === "ArrowRight") step(1);
};
$("drawerClose").onclick = () => drawer.close();
drawer.onclick = e => { if (e.target === drawer) drawer.close(); };
drawer.onclose = () => {
  // close 事件异步派发，快速重开时旧事件不能终止新请求。
  if (!drawer.open) cancelDetails();
};
$("original").onclick = () => showImage(false);
$("showPreview").onclick = () => showImage(true);

$("applyBtn").onclick = async () => {
  if (applying) return;
  const { id, style, info, resolved } = current;
  applying = { id, style, title: info.title };
  updateApplyStatus();
  let message;
  try {
    // 预览后锁定具体风格，避免原图与小图的像素舍入差异改变临界值判断。
    const result = await api("/api/apply/" + id + "?style=" + encodeURIComponent(resolved || style),
      { method: "POST", timeout: 210000 });
    message = result.warning || "已设为壁纸 · " + styleName(result.style);
    document.dispatchEvent(new Event("applied"));
  } catch (error) {
    message = error.name === "TimeoutError"
      ? "请求超时，壁纸可能仍在设置。请先检查桌面或历史记录。"
      : error.message;
  } finally {
    applying = null;
    const active = drawer.open && current?.info && current.id === id && current.style === style;
    updateApplyStatus(active ? message : "");
    if (!active) toast(info.title + " · " + message);
  }
};

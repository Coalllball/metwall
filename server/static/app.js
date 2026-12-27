import { $, api, toast, byline, loadFavorites, updateFavorite, hasFavorite, search } from "./common.js";
import { openDetail, styleName } from "./detail.js";

const grid = $("grid");
const box = $("searchBox");
const filter = $("orientation");
const batchSize = 24;

// 外观与浏览布局
let layout = "masonry";
try { if (localStorage.getItem("metwall-layout") === "grid") layout = "grid"; } catch {}

function setLayout(value) {
  layout = value;
  grid.dataset.layout = value;
  document.querySelectorAll("button[data-layout]").forEach(button => {
    button.setAttribute("aria-pressed", String(button.dataset.layout === value));
  });
}
setLayout(layout);
document.querySelectorAll("button[data-layout]").forEach(button => {
  button.onclick = () => {
    setLayout(button.dataset.layout);
    try { localStorage.setItem("metwall-layout", layout); } catch {}
  };
});

function nameTheme() {
  const dark = getComputedStyle(document.documentElement).colorScheme === "dark";
  const title = dark ? "切换到浅色模式" : "切换到深色模式";
  $("themeBtn").title = title;
  $("themeBtn").setAttribute("aria-label", title);
  return dark;
}
nameTheme();
const systemTheme = matchMedia("(prefers-color-scheme: dark)");
const followTheme = event => {
  document.documentElement.dataset.theme = event.matches ? "dark" : "light";
  nameTheme();
};
try {
  if (!localStorage.getItem("metwall-theme")) systemTheme.addEventListener("change", followTheme);
} catch {}
$("themeBtn").onclick = () => {
  systemTheme.removeEventListener("change", followTheme);
  const theme = nameTheme() ? "light" : "dark";
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem("metwall-theme", theme); } catch {}
  nameTheme();
};

// 精选使用本地宽幅作品，只在手动操作时切换。
let featured = [];
let slide = 0;
let requestedSlide = 0;
async function showSlide(index) {
  if (!featured.length) return;
  const target = (index + featured.length) % featured.length;
  requestedSlide = target;
  const work = featured[target];
  const cover = new Image();
  cover.src = work.thumb;
  try { await cover.decode(); } catch {
    if (requestedSlide === target) {
      requestedSlide = slide;
      toast("精选图片加载失败，请稍后再试");
    }
    return;
  }
  if (target !== requestedSlide) return;
  slide = target;
  $("feature").hidden = page.view !== "explore";
  $("cover").src = work.thumb;
  $("featureTitle").textContent = work.title;
  $("byline").textContent = byline(work);
  $("position").textContent = [slide + 1, featured.length].map(i => String(i).padStart(2, "0")).join("   /   ");
  $("feature").querySelector(".arrows").hidden = featured.length < 2;
  updateFavorite($("save"), work.id);
  $("preview").onclick = () => openDetail(work.id, { preview: true });
  $("cover").onclick = () => openDetail(work.id);
}
$("previous").onclick = () => showSlide(requestedSlide - 1);
$("next").onclick = () => showSlide(requestedSlide + 1);
$("cover").onerror = () => { $("feature").hidden = true; };

// 按卡片实际高度跨行，追加时已有作品不会被重新分栏。
const heights = new ResizeObserver(entries => {
  for (const entry of entries) {
    const rows = Math.ceil((entry.contentRect.height + 24) / 2);
    entry.target.parentElement.style.gridRowEnd = "span " + rows;
  }
});

function buildCard(work) {
  const card = $("cardTemplate").content.firstElementChild.cloneNode(true);
  const button = card.querySelector(".art");
  const picture = card.querySelector(".picture");
  const image = picture.querySelector("img");
  const fav = card.querySelector(".fav");
  let active = work.id;
  card.dataset.id = work.id;
  picture.style.setProperty("--ratio", work.ratio || 4 / 3);
  image.onload = () => {
    if (!card.isConnected) return;
    image.hidden = false;
    picture.querySelector(".img-error").hidden = true;
    // 远端搜索结果可能还没有真实宽高比。
    if (active !== work.id || work.cached) return;
    work.ratio = image.naturalWidth / image.naturalHeight;
    work.cached = true;
    picture.style.setProperty("--ratio", work.ratio);
    if (!matches(work)) {
      heights.unobserve(button);
      card.remove();
      $("count").textContent = grid.childElementCount + " 件作品";
      if (!page.busy) showResult();
    }
  };
  image.onerror = () => {
    image.hidden = true;
    picture.querySelector(".img-error").hidden = false;
  };
  image.src = work.thumb;
  card.querySelector(".title").textContent = work.title;
  card.querySelector(".caption").textContent = byline(work);
  button.title = work.title + " · " + byline(work);
  if (work.time) {
    const record = card.querySelector(".record");
    record.hidden = false;
    record.textContent = work.time + "  ·  " + styleName(work.style);
  }
  updateFavorite(fav, active);
  button.onclick = () => openDetail(active, { style: work.style, preview: !!work.style });

  if (work.group?.count > 1) {
    const stack = card.querySelector(".stack");
    stack.hidden = false;
    stack.querySelector("span").textContent = work.group.count;
    const ids = work.group.ids;
    let timer, next;
    const stop = () => {
      clearInterval(timer);
      next = null;
      active = work.id;
      image.src = work.thumb;
      updateFavorite(fav, active);
    };
    card.onmouseenter = () => {
      if (ids.length < 2 || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
      timer = setInterval(() => {
        if (!card.isConnected || $("drawer").open) return stop();
        const id = ids[(ids.indexOf(active) + 1) % ids.length];
        const pending = new Image();
        next = pending;
        pending.onload = () => {
          if (pending !== next || !card.isConnected) return;
          active = id;
          image.src = pending.src;
          updateFavorite(fav, id);
        };
        pending.src = "/media/img/" + id + "_small.jpg";
      }, 1800);
    };
    card.onmouseleave = stop;
  }
  heights.observe(button);
  return card;
}

function matches(work) {
  if (filter.value === "all" || !work.cached) return true;
  const ratio = work.ratio || 1;
  const shape = ratio > 1.1 ? "landscape" : ratio < 0.91 ? "portrait" : "square";
  return shape === filter.value;
}

function render(cards, append = false) {
  if (!append) {
    heights.disconnect();
    grid.replaceChildren();
  }
  const visible = cards.filter(matches);
  grid.append(...visible.map(buildCard));
  $("count").textContent = grid.childElementCount + " 件作品";
  if (page.view !== "explore") return;
  const ids = visible.map(c => c.id).filter(id => !page.seen.has(id));
  ids.forEach(id => page.seen.add(id));
  for (let i = 0; i < ids.length; i += 200) {
    api("/api/seen", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids: ids.slice(i, i + 200) }),
    }).catch(() => {});
  }
}

function feedback(message = "", label = "", action = null, loading = false) {
  $("feedback").hidden = !message && !label;
  $("message").textContent = message;
  $("retry").hidden = !label;
  $("retry").textContent = label;
  $("retry").onclick = action;
  $("feedback").querySelector(".spinner").hidden = !loading;
}

const resetFilter = () => { filter.value = "all"; filter.onchange(); };
function showResult() {
  if (page.items.length && !grid.childElementCount) {
    feedback("已加载的作品中没有这种画幅", "显示全部画幅", resetFilter);
  } else if (page.view === "explore") {
    if (!page.items.length) feedback("暂时没有可浏览的作品", "重新加载", () => loadBatch());
    else if (page.more) feedback("", "加载更多", () => loadBatch());
    else feedback("已浏览当前全部作品", "检查新作品", () => loadBatch());
  } else if (!page.items.length) {
    const message = {
      favorites: "还没有收藏，点击作品上的爱心就能在这里找到它。",
      history: "还没有使用记录，设置过的壁纸会出现在这里。",
      search: "没有找到匹配的作品，试试英文标题或艺术家姓名。",
    };
    feedback(message[page.view], "返回发现", () => search(""));
  } else feedback();
}

filter.onchange = () => {
  render(page.items);
  if (!page.busy) showResult();
};

// 发现、收藏、历史、搜索各自独立。切换页面时取消旧请求。
let page;
let savedExplore;
function setBusy(busy) {
  page.busy = busy;
  $("refresh").disabled = busy;
  grid.setAttribute("aria-busy", String(busy));
  if (busy) feedback("正在加载作品…", "", null, true);
}

async function loadBatch(replace = false) {
  if (page.busy || page.view !== "explore") return;
  const current = page;
  const exclude = new Set(page.items.map(c => c.id));
  setBusy(true);
  try {
    const query = [...exclude].slice(-1000).join(",");
    const data = await api("/api/candidates?count=" + batchSize + "&exclude=" + query, { signal: page.controller.signal });
    if (page !== current) return;
    const cards = data.cards.filter(c => {
      if (exclude.has(c.id)) return false;
      exclude.add(c.id);
      return true;
    });
    page.more = cards.length >= batchSize || (cards.length > 0 && data.prefetching);
    if (cards.length) {
      page.retried = false;
      page.items = replace ? cards : [...page.items, ...cards];
      render(cards, !replace);
    } else if (replace && page.items.length) {
      // 无新作品时保留已有内容，离线也能换个顺序浏览。
      for (let i = page.items.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        [page.items[i], page.items[j]] = [page.items[j], page.items[i]];
      }
      render(page.items);
      toast("暂时没有新作品，已将本地馆藏重新排序");
    }
    if (replace) $("heading").scrollIntoView({ block: "start" });
    showResult();
    if (!cards.length && data.prefetching && !page.retried && !replace) {
      page.retried = true;
      feedback("正在获取更多作品…", "", null, true);
      setTimeout(() => { if (page === current && current.retried) loadBatch(); }, 4000);
    }
  } catch (error) {
    if (current === page) {
      page.more = false;
      feedback(error.message, "重试", () => loadBatch(replace));
    }
  } finally {
    if (current === page) setBusy(false);
  }
}

async function loadView() {
  const { view, query } = page;
  // 同页重新搜索或刷新时，上一轮请求也不能回写。
  page.controller.abort();
  page.controller = new AbortController();
  const { signal } = page.controller;
  setBusy(true);
  $("notice").hidden = true;
  try {
    if (view === "search") {
      // 先给出本地命中，网络结果稍后补齐；搜索只取一批。
      const url = "/api/search?q=" + encodeURIComponent(query);
      const local = api(url + "&local=true", { signal }).catch(() => null);
      const remote = api(url, { signal }).then(data => ({ data }), error => ({ error }));
      const first = await local;
      if (signal.aborted) return;
      if (first?.cards.length) {
        page.items = first.cards;
        render(page.items);
        feedback("正在搜索 Met 在线馆藏…", "", null, true);
      }
      const { data, error } = await remote;
      if (signal.aborted) return;
      if (error) throw error;
      page.items = data.cards;
      if (data.local) {
        $("notice").textContent = "暂时无法连接 Met，当前只搜索了本地馆藏。";
        $("notice").hidden = false;
      }
    } else {
      if (view === "favorites") loadFavorites();
      const data = await api(view === "favorites" ? "/api/favorites" : "/api/history", { signal });
      if (signal.aborted) return;
      page.items = view === "favorites" ? data.items.reverse() : data.items;
    }
    render(page.items);
    showResult();
  } catch (error) {
    if (!signal.aborted) feedback(error.message, "重试", loadView);
  } finally {
    if (!signal.aborted) setBusy(false);
  }
}

function navigate() {
  const hash = location.hash.slice(1);
  const query = (new URLSearchParams(hash).get("q") || "").trim().slice(0, 200);
  const view = query ? "search" : ["favorites", "history"].includes(hash) ? hash : "explore";
  if ($("drawer").open) $("drawer").close();
  if (page?.view === "explore") {
    savedExplore = { items: page.items, more: page.more, seen: page.seen, scroll: window.scrollY, filter: filter.value };
  }
  page?.controller.abort();
  const controller = new AbortController();
  page = { view, query, controller, items: [], more: false, seen: new Set() };
  const explore = view === "explore";
  document.querySelectorAll("nav a").forEach(a => {
    if (a.dataset.view === view) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  $("heading").textContent = {
    explore: "探索馆藏", favorites: "我的收藏", history: "历史记录", search: "“" + query + "” 的搜索结果",
  }[view];
  $("feature").hidden = !explore || !featured.length;
  $("refresh").hidden = !explore;
  $("back").hidden = view !== "search";
  $("notice").hidden = true;
  filter.value = "all";
  box.value = query;
  box.oninput();
  window.scrollTo(0, 0);
  if (explore && savedExplore?.items.length) {
    page.items = savedExplore.items;
    page.seen = savedExplore.seen;
    page.more = savedExplore.more;
    filter.value = savedExplore.filter;
    render(page.items);
    setBusy(false);
    showResult();
    const current = page;
    requestAnimationFrame(() => requestAnimationFrame(() => {
      if (current === page) window.scrollTo(0, savedExplore.scroll);
    }));
  } else {
    render([]);
    $("count").textContent = "";
    if (explore) loadBatch();
    else loadView();
  }
}

document.addEventListener("favoriteschange", ({ detail: id }) => {
  if (page.view !== "favorites") return;
  if (hasFavorite(id) || page.busy) return loadView();
  const index = [...grid.children].indexOf(document.activeElement.closest(".card"));
  page.items = page.items.filter(c => c.id !== id);
  render(page.items);
  showResult();
  if (index >= 0) (grid.children[Math.min(index, grid.childElementCount - 1)]?.querySelector(".fav") || $("retry")).focus();
});
document.addEventListener("applied", () => { if (page.view === "history") loadView(); });
$("refresh").onclick = () => loadBatch(true);
window.addEventListener("scroll", () => {
  if (page.more && window.innerHeight + scrollY > document.documentElement.scrollHeight - 800) loadBatch();
}, { passive: true });
function focusSearch() {
  $("search").classList.add("expanded");
  box.focus();
}
$("searchButton").onclick = event => {
  if (box.getClientRects().length) return;
  event.preventDefault();
  focusSearch();
};
$("search").addEventListener("focusout", event => {
  if (!$("search").contains(event.relatedTarget)) $("search").classList.remove("expanded");
});
box.oninput = () => {
  $("clear").hidden = !box.value;
  $("search").querySelector("kbd").hidden = !!box.value;
};
$("search").onsubmit = event => {
  event.preventDefault();
  box.blur();
  if (page.query && box.value.trim() === page.query) loadView();
  else search(box.value.trim());
};
$("clear").onclick = () => {
  box.value = "";
  box.oninput();
  if (page.query) search("");
  focusSearch();
};
document.addEventListener("keydown", event => {
  if ($("drawer").open || event.isComposing) return;
  if (event.key === "/" && event.target !== box && !event.ctrlKey && !event.metaKey) {
    event.preventDefault();
    focusSearch();
    box.select();
  } else if (event.key === "Escape" && event.target === box) {
    event.preventDefault();
    $("clear").click();
    box.blur();
  }
});

history.scrollRestoration = "manual";
window.addEventListener("hashchange", navigate);
navigate();
loadFavorites();
api("/api/featured").then(data => {
  featured = data.cards;
  showSlide(0);
}).catch(() => {});

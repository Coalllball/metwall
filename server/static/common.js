// 面板共用的请求、收藏状态和反馈。
export const $ = id => document.getElementById(id);

export async function api(url, { signal, timeout = 30000, ...options } = {}) {
  const controller = new AbortController();
  const cancel = () => controller.abort();
  signal?.addEventListener("abort", cancel, { once: true });
  const timer = setTimeout(cancel, timeout);
  try {
    if (signal?.aborted) cancel();
    const response = await fetch(url, { ...options, signal: controller.signal });
    const data = await response.json().catch(error => {
      if (error.name === "AbortError") throw error;
      return null;
    });
    if (!response.ok || !data) {
      throw new Error(typeof data?.detail === "string" ? data.detail : "服务暂时不可用，请稍后重试");
    }
    return data;
  } catch (error) {
    if (error.name === "AbortError" && !signal?.aborted) {
      throw new DOMException("请求超时，请稍后重试", "TimeoutError");
    }
    if (error instanceof TypeError) throw new Error("无法连接到面板，请检查服务是否在运行");
    throw error;
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", cancel);
  }
}

let toastTimer;
export function toast(message) {
  const inDialog = $("drawer").open;
  const target = $(inDialog ? "dialogToast" : "toast");
  $(inDialog ? "toast" : "dialogToast").hidden = true;
  target.textContent = message;
  target.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { target.hidden = true; }, 2600);
}

// 初次同步完成前，未知状态不能视作「未收藏」来决定写操作。
let favorites = null;
let loadingFavorites = null;
const pending = new Set();
let revision = 0;
export const hasFavorite = id => favorites?.has(id) ?? false;

function sync() {
  $("favCount").textContent = favorites?.size || 0;
  $("favCount").hidden = !favorites?.size;
  document.querySelectorAll(".fav[data-id]").forEach(b => updateFavorite(b, Number(b.dataset.id)));
}

export function loadFavorites() {
  if (loadingFavorites) return loadingFavorites;
  const version = revision;
  loadingFavorites = api("/api/favorites?ids_only=true").then(({ ids }) => {
    if (version === revision) favorites = new Set(ids);
  }).catch(error => {
    toast("收藏状态未同步，" + error.message);
  }).finally(() => {
    loadingFavorites = null;
    sync();
  });
  return loadingFavorites;
}

export function updateFavorite(button, id) {
  const saved = hasFavorite(id);
  button.dataset.id = id;
  if (favorites) button.setAttribute("aria-pressed", String(saved));
  else button.removeAttribute("aria-pressed");
  button.title = !favorites ? "同步收藏状态" : saved ? "取消收藏" : "收藏作品";
  button.setAttribute("aria-label", button.title);
  // 保留键盘焦点，重复操作由 pending 拦截。
  button.setAttribute("aria-disabled", String(pending.has(id)));
}

document.addEventListener("click", async event => {
  const button = event.target.closest(".fav[data-id]");
  if (!button) return;
  const id = Number(button.dataset.id);
  if (pending.has(id)) return;
  pending.add(id);
  sync();
  try {
    if (!favorites || loadingFavorites) await loadFavorites();
    if (!favorites) return;
    const remove = hasFavorite(id);
    await api("/api/favorites/" + id, { method: remove ? "DELETE" : "POST" });
    revision++;
    if (remove) favorites.delete(id);
    else favorites.add(id);
    toast(remove ? "已取消收藏" : "已加入我的收藏");
    document.dispatchEvent(new CustomEvent("favoriteschange", { detail: id }));
  } catch (error) {
    toast("收藏未更新，" + error.message);
  } finally {
    pending.delete(id);
    sync();
  }
});

export const artistName = work => work.artist === "Unknown artist" ? "佚名" : work.artist;
export const workDate = work => work.date === "n.d." ? "" : work.date;
export const byline = work => [artistName(work), workDate(work)].filter(Boolean).join("  ·  ");

export function search(query) {
  location.hash = query ? "q=" + encodeURIComponent(query) : "";
}

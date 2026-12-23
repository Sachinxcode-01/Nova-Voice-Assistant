import {
  Bell,
  Camera,
  Check,
  ExternalLink,
  Package,
  RefreshCw,
  Search,
  ShieldCheck,
  ShoppingBag,
  ShoppingCart,
  Star,
  Trash2,
  X,
} from 'lucide-solid';
import { For, Show, createMemo, createSignal, onMount } from 'solid-js';
import { ultronStore } from '../state/ultronStore';
import type { ShoppingProduct, ShoppingStore } from '../types/ultron';

type DrawerTab = 'compare' | 'cart' | 'orders';
type StoreFilter = 'all' | ShoppingStore;
type SortMode = 'relevance' | 'price_asc' | 'rating';

const STORE_META: Record<ShoppingStore, { label: string; color: string; bg: string }> = {
  flipkart: {
    label: 'Flipkart',
    color: '#60a5fa',
    bg: 'rgba(59, 130, 246, 0.16)',
  },
  amazon: {
    label: 'Amazon.in',
    color: '#fbbf24',
    bg: 'rgba(245, 158, 11, 0.16)',
  },
  ajio: {
    label: 'AJIO',
    color: '#fb7185',
    bg: 'rgba(244, 63, 94, 0.16)',
  },
};

function formatTimeAgo(ts?: number): string {
  if (!ts) return '';
  const mins = Math.floor((Date.now() - ts) / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

export function ShoppingDrawer() {
  const [tab, setTab] = createSignal<DrawerTab>('compare');
  const [storeFilter, setStoreFilter] = createSignal<StoreFilter>('all');
  const [sortMode, setSortMode] = createSignal<SortMode>('relevance');
  const [searchText, setSearchText] = createSignal(ultronStore.shoppingState().query || '');
  const [loading, setLoading] = createSignal(false);
  const [ordersLoading, setOrdersLoading] = createSignal(false);
  const [statusMsg, setStatusMsg] = createSignal('');
  const [errorMsg, setErrorMsg] = createSignal('');

  const [selectedSizes, setSelectedSizes] = createSignal<Record<string, string>>({});
  const [busyCartId, setBusyCartId] = createSignal<string | null>(null);
  const [addedIds, setAddedIds] = createSignal<Record<string, boolean>>({});
  const [watchDraftId, setWatchDraftId] = createSignal<string | null>(null);
  const [watchTarget, setWatchTarget] = createSignal('');

  const baseUrl = () => ultronStore.getBackendHttpBase();

  const refreshState = async () => {
    try {
      const res = await fetch(`${baseUrl()}/shopping/state`);
      if (!res.ok) return;
      const data = await res.json();
      ultronStore.setShoppingState((prev) => ({
        ...prev,
        cartItems: Array.isArray(data.cartItems) ? data.cartItems : prev.cartItems,
        priceWatches: Array.isArray(data.priceWatches) ? data.priceWatches : prev.priceWatches,
        products:
          Array.isArray(data.products) && data.products.length > 0 ? data.products : prev.products,
        query: typeof data.query === 'string' && data.query ? data.query : prev.query,
        orders: Array.isArray(data.orders) && data.orders.length > 0 ? data.orders : prev.orders,
        ts: Date.now(),
      }));
    } catch {
      // backend may be starting up
    }
  };

  onMount(() => {
    void refreshState();
  });

  const filteredProducts = createMemo<ShoppingProduct[]>(() => {
    const raw = ultronStore.shoppingState().products || [];
    const st = storeFilter();
    const sort = sortMode();
    const list = st === 'all' ? [...raw] : raw.filter((p) => p.store === st);

    const real = list.filter((p) => !p.fallback);
    const fallbacks = list.filter((p) => p.fallback);
    if (sort === 'price_asc') {
      real.sort((a, b) => (a.price ?? 1e12) - (b.price ?? 1e12));
    } else if (sort === 'rating') {
      real.sort((a, b) => (b.rating ?? 0) - (a.rating ?? 0) || (a.price ?? 1e12) - (b.price ?? 1e12));
    }
    return [...real, ...fallbacks];
  });

  const runSearch = async (e?: Event) => {
    e?.preventDefault();
    const q = searchText().trim();
    if (!q) return;
    setLoading(true);
    setErrorMsg('');
    setStatusMsg('');
    setTab('compare');
    try {
      const res = await fetch(`${baseUrl()}/shopping/search`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          query: q,
          stores: storeFilter() === 'all' ? ['flipkart', 'amazon', 'ajio'] : [storeFilter()],
          sortBy: sortMode(),
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setErrorMsg(data.error || 'Search failed.');
      } else {
        ultronStore.setShoppingState((prev) => ({
          ...prev,
          query: data.query || q,
          products: Array.isArray(data.products) ? data.products : [],
          ts: Date.now(),
        }));
      }
    } catch (err) {
      setErrorMsg(`Could not reach Nova shopping bridge: ${String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const triggerScreenShop = () => {
    setStatusMsg('Capturing screen to identify product…');
    setErrorMsg('');
    void ultronStore.sendCommand('find what is on my screen and compare prices across Flipkart, Amazon, and AJIO');
  };

  const handleAddToCart = async (product: ShoppingProduct) => {
    const size = selectedSizes()[product.id] || '';
    if (product.isApparel && (product.sizes?.length ?? 0) > 0 && !size) {
      setErrorMsg(`Please pick a size for "${product.title.slice(0, 36)}…" before adding to cart.`);
      return;
    }
    setBusyCartId(product.id);
    setErrorMsg('');
    setStatusMsg('');
    try {
      const res = await fetch(`${baseUrl()}/shopping/cart/add`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          productUrl: product.productUrl,
          store: product.store,
          size,
          title: product.title,
          price: product.price,
          imageUrl: product.imageUrl || '',
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setErrorMsg(data.error || 'Could not add item to cart.');
      } else {
        setAddedIds((prev) => ({ ...prev, [product.id]: true }));
        setStatusMsg(`Added to ${STORE_META[product.store].label} cart. Review & checkout manually.`);
        if (Array.isArray(data.cartItems)) {
          ultronStore.setShoppingState((prev) => ({ ...prev, cartItems: data.cartItems, ts: Date.now() }));
        }
      }
    } catch (err) {
      setErrorMsg(`Add to cart failed: ${String(err)}`);
    } finally {
      setBusyCartId(null);
    }
  };

  const openWatchPrompt = (product: ShoppingProduct) => {
    if (watchDraftId() === product.id) {
      setWatchDraftId(null);
      return;
    }
    const suggested = product.price ? Math.max(99, Math.round(product.price * 0.9)) : 999;
    setWatchTarget(String(suggested));
    setWatchDraftId(product.id);
  };

  const saveWatch = async (product: ShoppingProduct) => {
    const target = Number(watchTarget());
    if (!Number.isFinite(target) || target <= 0) {
      setErrorMsg('Enter a valid target price in INR.');
      return;
    }
    setErrorMsg('');
    try {
      const res = await fetch(`${baseUrl()}/shopping/watches/add`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          productUrl: product.productUrl,
          store: product.store,
          targetPrice: Math.round(target),
          currentPrice: product.price,
          title: product.title,
          imageUrl: product.imageUrl || '',
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setErrorMsg(data.error || 'Could not save price watch.');
      } else {
        setWatchDraftId(null);
        setStatusMsg(`Watching "${product.title.slice(0, 32)}…" for ₹${Math.round(target)}.`);
        if (Array.isArray(data.watches)) {
          ultronStore.setShoppingState((prev) => ({ ...prev, priceWatches: data.watches, ts: Date.now() }));
        }
      }
    } catch (err) {
      setErrorMsg(`Watch save failed: ${String(err)}`);
    }
  };

  const deleteWatch = async (id: number) => {
    try {
      const res = await fetch(`${baseUrl()}/shopping/watches/delete`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id }),
      });
      const data = await res.json();
      if (Array.isArray(data.watches)) {
        ultronStore.setShoppingState((prev) => ({ ...prev, priceWatches: data.watches, ts: Date.now() }));
      }
    } catch {
      // ignore transient error
    }
  };

  const checkOrders = async () => {
    setOrdersLoading(true);
    setErrorMsg('');
    try {
      const res = await fetch(`${baseUrl()}/shopping/orders/check?store=${storeFilter()}`);
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setErrorMsg(data.error || 'Gmail order check failed.');
      } else {
        ultronStore.setShoppingState((prev) => ({
          ...prev,
          orders: Array.isArray(data.orders) ? data.orders : [],
          ts: Date.now(),
        }));
      }
    } catch (err) {
      setErrorMsg(`Could not check orders: ${String(err)}`);
    } finally {
      setOrdersLoading(false);
    }
  };

  const cartCount = () => ultronStore.shoppingState().cartItems.length;
  const watchCount = () => ultronStore.shoppingState().priceWatches.length;

  return (
    <>
      <div class="jv-drawer-backdrop" onClick={() => ultronStore.setShoppingOpen(false)} />
      <aside
        class="jv-drawer flex flex-col"
        aria-label="Shopping Co-Pilot"
        style={{
          width: 'min(520px, 95vw)',
          background: 'linear-gradient(180deg, rgba(20, 5, 8, 0.96) 0%, rgba(10, 3, 5, 0.98) 100%)',
          'border-left': '1px solid color-mix(in srgb, var(--acc) 36%, rgba(245, 158, 11, 0.25))',
        }}
      >
        {/* Header */}
        <div class="jv-drawer-head shrink-0">
          <div class="flex items-center gap-2.5">
            <span
              class="inline-flex h-8 w-8 items-center justify-center rounded-lg"
              style={{
                background: 'linear-gradient(135deg, rgba(255,42,31,0.22), rgba(245,158,11,0.22))',
                border: '1px solid rgba(245,158,11,0.35)',
                color: '#fbbf24',
              }}
            >
              <ShoppingBag size={16} />
            </span>
            <div>
              <h2 class="jv-log-title" style={{ margin: 0 }}>
                Shopping Co-Pilot
              </h2>
              <div class="jv-log-sub">Flipkart · Amazon.in · AJIO</div>
            </div>
          </div>
          <button
            type="button"
            class="jv-icon"
            aria-label="Close shopping drawer"
            onClick={() => ultronStore.setShoppingOpen(false)}
          >
            <X size={18} />
          </button>
        </div>

        {/* Search + From Screen */}
        <form onSubmit={runSearch} class="flex items-center gap-2 px-4 pb-3 pt-1 shrink-0">
          <div
            class="flex flex-1 items-center gap-2 rounded-xl px-3 py-2"
            style={{
              background: 'rgba(255,255,255,0.04)',
              border: '1px solid rgba(255,255,255,0.1)',
            }}
          >
            <Search size={14} class="shrink-0 opacity-60" />
            <input
              type="text"
              value={searchText()}
              onInput={(e) => setSearchText(e.currentTarget.value)}
              placeholder="Search earbuds, sneakers, kurta…"
              class="w-full bg-transparent text-sm outline-none placeholder:opacity-45"
              style={{ color: 'var(--text)' }}
            />
          </div>
          <button
            type="submit"
            disabled={loading()}
            class="rounded-xl px-3.5 py-2 text-xs font-semibold transition cursor-pointer"
            style={{
              background: 'linear-gradient(135deg, #ff2a1f, #f59e0b)',
              color: '#090304',
              opacity: loading() ? 0.6 : 1,
            }}
          >
            {loading() ? '…' : 'Compare'}
          </button>
          <button
            type="button"
            title="Find what's on my screen"
            onClick={triggerScreenShop}
            class="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl transition cursor-pointer"
            style={{
              background: 'rgba(245, 158, 11, 0.12)',
              border: '1px solid rgba(245, 158, 11, 0.35)',
              color: '#fbbf24',
            }}
          >
            <Camera size={15} />
          </button>
        </form>

        {/* Primary Tabs */}
        <div
          class="flex items-center gap-1.5 px-4 pb-3 shrink-0"
          style={{ 'border-bottom': '1px solid rgba(255,255,255,0.08)' }}
        >
          {(
            [
              { id: 'compare', label: 'Compare', icon: ShoppingBag },
              { id: 'cart', label: `Cart & Alerts (${cartCount() + watchCount()})`, icon: ShoppingCart },
              { id: 'orders', label: 'Orders', icon: Package },
            ] as const
          ).map((t) => (
            <button
              type="button"
              onClick={() => {
                setTab(t.id);
                if (t.id === 'cart') void refreshState();
                if (t.id === 'orders' && ultronStore.shoppingState().orders.length === 0) {
                  void checkOrders();
                }
              }}
              class="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition cursor-pointer"
              style={{
                background:
                  tab() === t.id
                    ? 'color-mix(in srgb, var(--acc) 22%, rgba(245, 158, 11, 0.14))'
                    : 'rgba(255,255,255,0.04)',
                border:
                  tab() === t.id
                    ? '1px solid color-mix(in srgb, var(--acc) 55%, #f59e0b)'
                    : '1px solid rgba(255,255,255,0.08)',
                color: tab() === t.id ? '#fff' : 'var(--muted)',
              }}
            >
              <t.icon size={13} />
              <span>{t.label}</span>
            </button>
          ))}
        </div>

        {/* Status / Error Banner */}
        <Show when={statusMsg() || errorMsg()}>
          <div class="px-4 pt-2.5 shrink-0">
            <div
              class="rounded-lg px-3 py-2 text-xs"
              style={{
                background: errorMsg()
                  ? 'rgba(239, 68, 68, 0.14)'
                  : 'rgba(245, 158, 11, 0.14)',
                border: errorMsg()
                  ? '1px solid rgba(239, 68, 68, 0.35)'
                  : '1px solid rgba(245, 158, 11, 0.35)',
                color: errorMsg() ? '#fca5a5' : '#fde68a',
              }}
            >
              {errorMsg() || statusMsg()}
            </div>
          </div>
        </Show>

        {/* Scrollable Body */}
        <div class="flex-1 overflow-y-auto px-4 py-3 space-y-3">
          {/* COMPARE TAB */}
          <Show when={tab() === 'compare'}>
            {/* Store Filter Pills + Sort */}
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="flex flex-wrap items-center gap-1.5">
                {(
                  [
                    { id: 'all', label: 'All' },
                    { id: 'flipkart', label: 'Flipkart' },
                    { id: 'amazon', label: 'Amazon' },
                    { id: 'ajio', label: 'AJIO' },
                  ] as const
                ).map((pill) => (
                  <button
                    type="button"
                    onClick={() => setStoreFilter(pill.id)}
                    class="rounded-full px-3 py-1 text-[11px] font-semibold transition cursor-pointer"
                    style={{
                      background:
                        storeFilter() === pill.id
                          ? 'rgba(245, 158, 11, 0.22)'
                          : 'rgba(255,255,255,0.04)',
                      border:
                        storeFilter() === pill.id
                          ? '1px solid #f59e0b'
                          : '1px solid rgba(255,255,255,0.1)',
                      color: storeFilter() === pill.id ? '#fde68a' : 'var(--muted)',
                    }}
                  >
                    {pill.label}
                  </button>
                ))}
              </div>
              <select
                value={sortMode()}
                onChange={(e) => setSortMode(e.currentTarget.value as SortMode)}
                aria-label="Sort products"
                class="rounded-lg px-2.5 py-1 text-[11px] outline-none cursor-pointer"
                style={{
                  background: 'rgba(255,255,255,0.05)',
                  border: '1px solid rgba(255,255,255,0.12)',
                  color: 'var(--text)',
                }}
              >
                <option value="relevance" style={{ background: '#140608' }}>Relevance</option>
                <option value="price_asc" style={{ background: '#140608' }}>Lowest Price</option>
                <option value="rating" style={{ background: '#140608' }}>Top Rated</option>
              </select>
            </div>

            {/* Product Cards */}
            <Show
              when={filteredProducts().length > 0}
              fallback={
                <div class="rounded-xl p-6 text-center text-xs" style={{ background: 'rgba(255,255,255,0.03)', color: 'var(--muted)' }}>
                  Ask Nova to compare products, click the camera icon to shop from your screen, or search above.
                </div>
              }
            >
              <div class="space-y-2.5">
                <For each={filteredProducts()}>
                  {(p) => {
                    const meta = () => STORE_META[p.store] || STORE_META.amazon;
                    const chosenSize = () => selectedSizes()[p.id] || '';
                    return (
                      <div
                        class="rounded-xl p-3 space-y-2.5 transition"
                        style={{
                          background: 'rgba(255,255,255,0.035)',
                          border: '1px solid rgba(255,255,255,0.09)',
                        }}
                      >
                        <div class="flex gap-3">
                          {/* Thumbnail */}
                          <Show
                            when={p.imageUrl}
                            fallback={
                              <div
                                class="flex h-20 w-20 shrink-0 items-center justify-center rounded-lg"
                                style={{
                                  background: meta().bg,
                                  color: meta().color,
                                }}
                              >
                                <ShoppingBag size={22} />
                              </div>
                            }
                          >
                            <img
                              src={p.imageUrl}
                              alt={p.title}
                              class="h-20 w-20 shrink-0 rounded-lg object-cover"
                              style={{ background: 'rgba(255,255,255,0.06)' }}
                              loading="lazy"
                            />
                          </Show>

                          {/* Details */}
                          <div class="min-w-0 flex-1 space-y-1">
                            <div class="flex items-center justify-between gap-2">
                              <span
                                class="inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide"
                                style={{ background: meta().bg, color: meta().color }}
                              >
                                {meta().label}
                              </span>
                              <Show when={typeof p.rating === 'number'}>
                                <span class="inline-flex items-center gap-1 text-[11px] font-semibold" style={{ color: '#fbbf24' }}>
                                  <Star size={11} />
                                  {p.rating}
                                </span>
                              </Show>
                            </div>

                            <div class="line-clamp-2 text-[12.5px] font-medium leading-snug" style={{ color: 'var(--text)' }}>
                              {p.title}
                            </div>

                            <div class="flex flex-wrap items-baseline gap-2">
                              <span class="text-sm font-bold" style={{ color: '#ffe8e4' }}>
                                {p.priceFormatted}
                              </span>
                              <Show when={p.originalPriceFormatted}>
                                <span class="text-[11px] line-through opacity-50">
                                  {p.originalPriceFormatted}
                                </span>
                              </Show>
                              <Show when={p.discountPct}>
                                <span
                                  class="rounded px-1.5 py-0.5 text-[10px] font-bold"
                                  style={{ background: 'rgba(34, 197, 94, 0.16)', color: '#4ade80' }}
                                >
                                  {`${p.discountPct}% off`}
                                </span>
                              </Show>
                            </div>

                            <Show when={p.reviewSummary}>
                              <div class="text-[11px] leading-snug" style={{ color: 'var(--muted)' }}>
                                {p.reviewSummary}
                              </div>
                            </Show>
                          </div>
                        </div>

                        {/* Quick Size Selector */}
                        <Show when={(p.sizes?.length ?? 0) > 0 && !p.fallback}>
                          <div class="flex flex-wrap items-center gap-1.5">
                            <span class="text-[10.5px] opacity-60 mr-1">Size:</span>
                            <For each={p.sizes}>
                              {(sz) => (
                                <button
                                  type="button"
                                  onClick={() =>
                                    setSelectedSizes((prev) => ({ ...prev, [p.id]: sz }))
                                  }
                                  class="rounded-md px-2 py-0.5 text-[10.5px] font-semibold transition cursor-pointer"
                                  style={{
                                    background:
                                      chosenSize() === sz
                                        ? 'rgba(255, 42, 31, 0.25)'
                                        : 'rgba(255,255,255,0.05)',
                                    border:
                                      chosenSize() === sz
                                        ? '1px solid var(--acc)'
                                        : '1px solid rgba(255,255,255,0.12)',
                                    color: chosenSize() === sz ? '#fff' : 'var(--muted)',
                                  }}
                                >
                                  {sz}
                                </button>
                              )}
                            </For>
                          </div>
                        </Show>

                        {/* Actions */}
                        <div class="flex items-center gap-2 pt-0.5">
                          <Show
                            when={!p.fallback}
                            fallback={
                              <a
                                href={p.productUrl}
                                target="_blank"
                                rel="noreferrer"
                                class="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold"
                                style={{
                                  background: meta().bg,
                                  color: meta().color,
                                  border: `1px solid ${meta().color}44`,
                                }}
                              >
                                <ExternalLink size={12} />
                                {`Open ${meta().label}`}
                              </a>
                            }
                          >
                            <button
                              type="button"
                              disabled={busyCartId() === p.id}
                              onClick={() => void handleAddToCart(p)}
                              class="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition cursor-pointer"
                              style={{
                                background: addedIds()[p.id]
                                  ? 'rgba(34, 197, 94, 0.2)'
                                  : 'linear-gradient(135deg, rgba(255,42,31,0.88), rgba(245,158,11,0.88))',
                                color: addedIds()[p.id] ? '#4ade80' : '#0b0304',
                                border: addedIds()[p.id]
                                  ? '1px solid rgba(34, 197, 94, 0.45)'
                                  : 'none',
                                opacity: busyCartId() === p.id ? 0.65 : 1,
                              }}
                            >
                              <Show when={addedIds()[p.id]} fallback={<ShoppingCart size={13} />}>
                                <Check size={13} />
                              </Show>
                              <span>
                                {busyCartId() === p.id
                                  ? 'Adding…'
                                  : addedIds()[p.id]
                                    ? 'In Cart'
                                    : 'Add to Cart'}
                              </span>
                            </button>

                            <button
                              type="button"
                              title="Track price drop"
                              aria-label="Track price"
                              onClick={() => openWatchPrompt(p)}
                              class="inline-flex h-8 w-8 items-center justify-center rounded-lg transition cursor-pointer"
                              style={{
                                background:
                                  watchDraftId() === p.id
                                    ? 'rgba(245, 158, 11, 0.25)'
                                    : 'rgba(255,255,255,0.06)',
                                border: '1px solid rgba(245, 158, 11, 0.35)',
                                color: '#fbbf24',
                              }}
                            >
                              <Bell size={13} />
                            </button>

                            <a
                              href={p.productUrl}
                              target="_blank"
                              rel="noreferrer"
                              title={`Open on ${meta().label}`}
                              aria-label={`Open on ${meta().label}`}
                              class="inline-flex h-8 w-8 items-center justify-center rounded-lg"
                              style={{
                                background: 'rgba(255,255,255,0.06)',
                                border: '1px solid rgba(255,255,255,0.1)',
                                color: 'var(--text)',
                              }}
                            >
                              <ExternalLink size={13} />
                            </a>
                          </Show>
                        </div>

                        {/* Inline Price Watch Input */}
                        <Show when={watchDraftId() === p.id}>
                          <div class="flex items-center gap-2 rounded-lg p-2" style={{ background: 'rgba(245, 158, 11, 0.08)', border: '1px solid rgba(245, 158, 11, 0.28)' }}>
                            <span class="text-[11px] font-medium" style={{ color: '#fde68a' }}>
                              Alert ≤ ₹
                            </span>
                            <input
                              type="number"
                              min={1}
                              value={watchTarget()}
                              onInput={(e) => setWatchTarget(e.currentTarget.value)}
                              class="w-24 rounded px-2 py-1 text-xs outline-none"
                              style={{ background: 'rgba(0,0,0,0.45)', border: '1px solid rgba(255,255,255,0.14)', color: '#fff' }}
                            />
                            <button
                              type="button"
                              onClick={() => void saveWatch(p)}
                              class="ml-auto rounded-md px-2.5 py-1 text-[11px] font-bold cursor-pointer"
                              style={{ background: '#f59e0b', color: '#090304' }}
                            >
                              Save Watch
                            </button>
                          </div>
                        </Show>
                      </div>
                    );
                  }}
                </For>
              </div>
            </Show>
          </Show>

          {/* CART & ALERTS TAB */}
          <Show when={tab() === 'cart'}>
            <Show when={ultronStore.shoppingState().lastAlerts.length > 0}>
              <div class="space-y-2">
                <div class="text-[11px] font-bold uppercase tracking-wider" style={{ color: '#fbbf24' }}>
                  Triggered Price Alerts
                </div>
                <For each={ultronStore.shoppingState().lastAlerts}>
                  {(a) => (
                    <div
                      class="rounded-xl p-3 text-xs space-y-1"
                      style={{
                        background: 'rgba(245, 158, 11, 0.14)',
                        border: '1px solid rgba(245, 158, 11, 0.45)',
                      }}
                    >
                      <div class="font-semibold" style={{ color: '#fde68a' }}>
                        {`${a.storeLabel} · ${a.reason}`}
                      </div>
                      <div class="truncate opacity-90">{a.title}</div>
                    </div>
                  )}
                </For>
              </div>
            </Show>

            <div class="space-y-2">
              <div class="flex items-center justify-between">
                <span class="text-[11px] font-bold uppercase tracking-wider" style={{ color: 'var(--muted)' }}>
                  Recently Added to Cart
                </span>
                <span class="text-[11px] opacity-60">{cartCount()}</span>
              </div>
              <Show
                when={cartCount() > 0}
                fallback={
                  <div class="rounded-xl p-4 text-xs" style={{ background: 'rgba(255,255,255,0.03)', color: 'var(--muted)' }}>
                    No items added yet. Use “Add to Cart” on any comparison card.
                  </div>
                }
              >
                <For each={ultronStore.shoppingState().cartItems}>
                  {(item) => {
                    const meta = STORE_META[item.store] || STORE_META.amazon;
                    return (
                      <div
                        class="flex items-center gap-3 rounded-xl p-2.5"
                        style={{ background: 'rgba(255,255,255,0.035)', border: '1px solid rgba(255,255,255,0.08)' }}
                      >
                        <div class="min-w-0 flex-1">
                          <div class="flex items-center gap-1.5 text-[10px]">
                            <span class="rounded-full px-1.5 py-0.5 font-bold" style={{ background: meta.bg, color: meta.color }}>
                              {meta.label}
                            </span>
                            <Show when={item.size}>
                              <span class="opacity-70">{`Size ${item.size}`}</span>
                            </Show>
                            <span class="ml-auto opacity-50">{formatTimeAgo(item.addedTs)}</span>
                          </div>
                          <div class="truncate text-xs font-medium mt-1">{item.title}</div>
                          <Show when={item.priceFormatted}>
                            <div class="text-xs font-bold mt-0.5" style={{ color: '#fde68a' }}>
                              {item.priceFormatted}
                            </div>
                          </Show>
                        </div>
                        <a
                          href={item.productUrl}
                          target="_blank"
                          rel="noreferrer"
                          class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg"
                          style={{ background: 'rgba(255,255,255,0.06)', color: 'var(--text)' }}
                        >
                          <ExternalLink size={13} />
                        </a>
                      </div>
                    );
                  }}
                </For>
              </Show>
            </div>

            <div class="space-y-2 pt-2">
              <div class="flex items-center justify-between">
                <span class="text-[11px] font-bold uppercase tracking-wider" style={{ color: 'var(--muted)' }}>
                  Active Price Watches (nova.db)
                </span>
                <span class="text-[11px] opacity-60">{watchCount()}</span>
              </div>
              <Show
                when={watchCount() > 0}
                fallback={
                  <div class="rounded-xl p-4 text-xs" style={{ background: 'rgba(255,255,255,0.03)', color: 'var(--muted)' }}>
                    No active price alerts. Click the bell icon on any card to watch for drops.
                  </div>
                }
              >
                <For each={ultronStore.shoppingState().priceWatches}>
                  {(w) => {
                    const meta = STORE_META[w.store] || STORE_META.amazon;
                    return (
                      <div
                        class="flex items-center gap-3 rounded-xl p-2.5"
                        style={{ background: 'rgba(255,255,255,0.035)', border: '1px solid rgba(255,255,255,0.08)' }}
                      >
                        <div class="min-w-0 flex-1">
                          <div class="flex items-center gap-1.5 text-[10px]">
                            <span class="rounded-full px-1.5 py-0.5 font-bold" style={{ background: meta.bg, color: meta.color }}>
                              {meta.label}
                            </span>
                            <span style={{ color: '#fbbf24' }}>{`Target ${w.targetPriceFormatted}`}</span>
                            <Show when={w.lastPriceFormatted}>
                              <span class="opacity-65">{`· Last ${w.lastPriceFormatted}`}</span>
                            </Show>
                          </div>
                          <div class="truncate text-xs font-medium mt-1">{w.title}</div>
                        </div>
                        <button
                          type="button"
                          aria-label="Remove watch"
                          onClick={() => void deleteWatch(w.id)}
                          class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg cursor-pointer"
                          style={{ background: 'rgba(239, 68, 68, 0.14)', color: '#fca5a5' }}
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    );
                  }}
                </For>
              </Show>
            </div>
          </Show>

          {/* ORDERS TAB */}
          <Show when={tab() === 'orders'}>
            <div class="flex items-center justify-between">
              <span class="text-[11px] font-bold uppercase tracking-wider" style={{ color: 'var(--muted)' }}>
                Gmail Order Digest
              </span>
              <button
                type="button"
                disabled={ordersLoading()}
                onClick={() => void checkOrders()}
                class="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                style={{
                  background: 'rgba(255,255,255,0.06)',
                  border: '1px solid rgba(255,255,255,0.12)',
                  color: 'var(--text)',
                }}
              >
                <RefreshCw size={11} class={ordersLoading() ? 'animate-spin' : ''} />
                <span>{ordersLoading() ? 'Scanning…' : 'Refresh'}</span>
              </button>
            </div>

            <Show
              when={ultronStore.shoppingState().orders.length > 0}
              fallback={
                <div class="rounded-xl p-5 text-center text-xs" style={{ background: 'rgba(255,255,255,0.03)', color: 'var(--muted)' }}>
                  No recent Flipkart, Amazon, or AJIO order updates found. Make sure Gmail IMAP credentials are set.
                </div>
              }
            >
              <div class="space-y-2">
                <For each={ultronStore.shoppingState().orders}>
                  {(o) => {
                    const meta = STORE_META[o.store] || STORE_META.amazon;
                    return (
                      <div
                        class="rounded-xl p-3 space-y-1"
                        style={{ background: 'rgba(255,255,255,0.035)', border: '1px solid rgba(255,255,255,0.08)' }}
                      >
                        <div class="flex items-center justify-between gap-2 text-[10.5px]">
                          <span class="rounded-full px-2 py-0.5 font-bold" style={{ background: meta.bg, color: meta.color }}>
                            {o.storeLabel}
                          </span>
                          <span class="font-semibold" style={{ color: '#4ade80' }}>
                            {o.status}
                          </span>
                        </div>
                        <div class="text-xs font-medium">{o.subject}</div>
                        <Show when={o.eta}>
                          <div class="text-[11px]" style={{ color: '#fde68a' }}>{o.eta}</div>
                        </Show>
                        <Show when={o.snippet}>
                          <div class="line-clamp-2 text-[11px] opacity-65">{o.snippet}</div>
                        </Show>
                      </div>
                    );
                  }}
                </For>
              </div>
            </Show>
          </Show>
        </div>

        {/* Checkout Safety Guard Footer */}
        <div
          class="flex items-center gap-2 px-4 py-2.5 text-[11px] shrink-0"
          style={{
            background: 'rgba(255, 42, 31, 0.08)',
            'border-top': '1px solid rgba(255, 42, 31, 0.25)',
            color: '#fecaca',
          }}
        >
          <ShieldCheck size={14} class="shrink-0" style={{ color: '#fbbf24' }} />
          <span>Checkout safety on: Nova stops at the cart and never places orders or handles payments.</span>
        </div>
      </aside>
    </>
  );
}

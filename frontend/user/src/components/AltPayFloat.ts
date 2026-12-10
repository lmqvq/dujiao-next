/**
 * 站点定制：首页右下角「支付宝 / 微信分店」入口
 *
 * 业务背景：主站支付通道只有 USDT 链上收款，人民币用户需要去合作分店下单。
 *
 * 实现约束：
 * - 纯 DOM + 注入样式，不进入 Vue 组件树，升级官方前端时冲突面最小
 * - 颜色全部取站点主题变量（--ui-*），暗色模式自动跟随，不写死品牌色
 * - 只在首页（pathname === '/'）出现，其他页面（结算/支付/控制台）一律不渲染
 */

const ENTRY_URL = 'https://catfk.com/shop/lmqicu'
const ROOT_ID = 'lldcard-altpay'
const STYLE_ID = 'lldcard-altpay-style'
const COLLAPSE_KEY = 'lldcard-altpay-collapsed'
const PATH_POLL_MS = 700

const CSS = `
#${ROOT_ID}{
  position:fixed;
  right:16px;
  bottom:calc(3.5rem + env(safe-area-inset-bottom, 0px) + 4.25rem);
  z-index:60;
  display:flex;
  flex-direction:column;
  align-items:flex-end;
  gap:10px;
  font-family:inherit;
  pointer-events:none;
}
#${ROOT_ID} > *{pointer-events:auto}
#${ROOT_ID}[hidden]{display:none!important}
@media (min-width:1024px){
  #${ROOT_ID}{bottom:calc(1.5rem + 3.75rem);right:24px}
}
/* 卡片：与站点 --ui-bg-elevated / --ui-border / --ui-radius 保持一致 */
#${ROOT_ID} .apf-card{
  position:relative;
  width:290px;
  max-width:calc(100vw - 32px);
  padding:14px 16px 14px;
  border-radius:var(--ui-radius-lg, 1rem);
  background:var(--ui-bg-elevated, #fff);
  border:1px solid var(--ui-border, rgba(0,0,0,.12));
  box-shadow:var(--ui-shadow-card, 0 24px 52px -32px rgba(0,0,0,.35));
  animation:apf-pop .18s ease-out;
}
#${ROOT_ID} .apf-title{
  display:flex;align-items:center;gap:7px;
  margin:0 22px 6px 0;
  font-size:14px;font-weight:600;line-height:1.4;
  color:var(--ui-text-primary, #1d1d1f);
  letter-spacing:-0.01em;
}
#${ROOT_ID} .apf-dot{
  flex:none;width:6px;height:6px;border-radius:50%;
  background:var(--ui-accent, #0071e3);
  box-shadow:0 0 0 3px var(--ui-accent-soft, rgba(0,113,227,.14));
}
#${ROOT_ID} .apf-desc{
  margin:0 0 12px;
  font-size:12px;line-height:1.6;
  color:var(--ui-text-muted, #6e6e73);
}
/* 按钮：站点主色纯色，不用渐变 */
#${ROOT_ID} .apf-go{
  display:flex;align-items:center;justify-content:center;gap:6px;
  width:100%;height:38px;
  border:0;border-radius:var(--ui-radius-md, .75rem);
  background:var(--ui-accent, #0071e3);
  color:var(--ui-text-on-accent, #fff);
  font-size:13px;font-weight:600;
  text-decoration:none;cursor:pointer;
  transition:background-color .15s ease;
}
#${ROOT_ID} .apf-go:hover{background:var(--ui-accent-hover, #0067d2)}
#${ROOT_ID} .apf-go:active{opacity:.92}
#${ROOT_ID} .apf-close{
  position:absolute;top:9px;right:9px;
  width:22px;height:22px;padding:0;
  display:flex;align-items:center;justify-content:center;
  border:0;border-radius:999px;
  background:var(--ui-bg-soft, #f2f2f4);
  color:var(--ui-text-muted, #6e6e73);
  font-size:11px;line-height:1;cursor:pointer;
  transition:background-color .15s ease,color .15s ease;
}
#${ROOT_ID} .apf-close:hover{
  background:var(--ui-bg-muted, #ececf0);
  color:var(--ui-text-primary, #1d1d1f);
}
#${ROOT_ID} .apf-pill{
  display:inline-flex;align-items:center;gap:7px;
  height:40px;padding:0 16px;
  border:1px solid var(--ui-border, rgba(0,0,0,.12));
  border-radius:999px;
  background:var(--ui-bg-elevated, #fff);
  color:var(--ui-text-primary, #1d1d1f);
  font-size:13px;font-weight:600;cursor:pointer;
  box-shadow:var(--ui-shadow-soft, 0 12px 30px -24px rgba(0,0,0,.28));
  transition:border-color .15s ease,background-color .15s ease;
}
#${ROOT_ID} .apf-pill:hover{
  border-color:var(--ui-border-strong, rgba(0,0,0,.2));
  background:var(--ui-bg-soft, #f2f2f4);
}
#${ROOT_ID} .apf-pill svg{color:var(--ui-accent, #0071e3)}
#${ROOT_ID} .apf-go svg{flex:none}
@keyframes apf-pop{
  from{opacity:0;transform:translateY(6px)}
  to{opacity:1;transform:translateY(0)}
}
@media (prefers-reduced-motion:reduce){
  #${ROOT_ID} .apf-card{animation:none}
}
`

const ICON =
  '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="5" width="20" height="14" rx="3"/><path d="M2 10h20"/><path d="M16 15h2"/></svg>'

function readCollapsed(): boolean {
  try {
    return window.localStorage.getItem(COLLAPSE_KEY) === '1'
  } catch {
    return false
  }
}

function writeCollapsed(value: boolean): void {
  try {
    window.localStorage.setItem(COLLAPSE_KEY, value ? '1' : '0')
  } catch {
    /* 隐私模式下忽略 */
  }
}

function injectStyle(): void {
  if (document.getElementById(STYLE_ID)) return
  const style = document.createElement('style')
  style.id = STYLE_ID
  style.textContent = CSS
  document.head.appendChild(style)
}

function buildRoot(): HTMLElement {
  const root = document.createElement('div')
  root.id = ROOT_ID
  root.setAttribute('role', 'complementary')
  root.setAttribute('aria-label', '支付宝 / 微信分店入口')

  const card = document.createElement('div')
  card.className = 'apf-card'

  const close = document.createElement('button')
  close.type = 'button'
  close.className = 'apf-close'
  close.setAttribute('aria-label', '收起')
  close.textContent = '✕'

  const title = document.createElement('div')
  title.className = 'apf-title'
  const dot = document.createElement('span')
  dot.className = 'apf-dot'
  const titleText = document.createElement('span')
  titleText.textContent = '主站仅收 USDT'
  title.appendChild(dot)
  title.appendChild(titleText)

  const desc = document.createElement('p')
  desc.className = 'apf-desc'
  desc.textContent = '需人民币付款，请前往支付宝 / 微信分店下单。'

  const go = document.createElement('a')
  go.className = 'apf-go'
  go.href = ENTRY_URL
  go.target = '_blank'
  go.rel = 'noopener noreferrer'
  go.innerHTML = ICON + '<span>支付宝 / 微信分店</span>'

  card.appendChild(close)
  card.appendChild(title)
  card.appendChild(desc)
  card.appendChild(go)

  const pill = document.createElement('button')
  pill.type = 'button'
  pill.className = 'apf-pill'
  pill.innerHTML = ICON + '<span>支付宝 / 微信</span>'

  root.appendChild(card)
  root.appendChild(pill)

  const setCollapsed = (value: boolean) => {
    card.style.display = value ? 'none' : ''
    pill.style.display = value ? '' : 'none'
    writeCollapsed(value)
  }

  close.addEventListener('click', (event) => {
    event.preventDefault()
    setCollapsed(true)
  })
  pill.addEventListener('click', () => setCollapsed(false))

  setCollapsed(readCollapsed())

  return root
}

/** 只在首页展示；结算、支付、分销控制台等页面一律不渲染 */
function isHomePath(pathname: string): boolean {
  return pathname === '/' || pathname === ''
}

/**
 * 挂载点选择：
 * atelier / vault 模板把 --ui-* 令牌覆盖在 .atelier-scope / .vault-scope 容器内，
 * 挂在 body 上取不到覆盖值，会退回站点默认色。所以优先挂进模板容器，
 * 容器不存在（classic 模板）时退回 body。
 */
function resolveHost(): HTMLElement {
  const scope =
    document.querySelector<HTMLElement>('.atelier-scope') ||
    document.querySelector<HTMLElement>('.vault-scope')
  return scope || document.body
}

export function mountAltPayFloat(): void {
  if (typeof document === 'undefined') return
  if (document.getElementById(ROOT_ID)) return

  injectStyle()
  const root = buildRoot()
  resolveHost().appendChild(root)

  let lastPath: string | null = null
  const sync = () => {
    // 模板切换会重建容器，这里跟随重挂，保证始终在正确的变量作用域内
    const host = resolveHost()
    if (root.parentElement !== host) host.appendChild(root)

    const path = window.location.pathname
    if (path !== lastPath) {
      lastPath = path
      root.hidden = !isHomePath(path)
    }
  }
  sync()
  window.setInterval(sync, PATH_POLL_MS)
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', mountAltPayFloat, { once: true })
} else {
  mountAltPayFloat()
}

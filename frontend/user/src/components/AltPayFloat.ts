/**
 * 站点定制：右下角「支付宝 / 微信分店」悬浮入口
 *
 * 背景：主站支付通道只有 USDT 链上收款，人民币用户需要去合作分店下单。
 * 实现：纯 DOM + 注入样式，不进入 Vue 组件树、不依赖主题变量与 i18n，
 *       由 main.ts 以 side-effect import 引入（升级官方代码时冲突面最小）。
 */

const ENTRY_URL = 'https://catfk.com/shop/lmqicu'
const ROOT_ID = 'lldcard-altpay'
const STYLE_ID = 'lldcard-altpay-style'
const COLLAPSE_KEY = 'lldcard-altpay-collapsed'
const HIDE_PREFIXES = ['/checkout', '/pay', '/reseller']
const PATH_POLL_MS = 800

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
#${ROOT_ID} .apf-card{
  position:relative;
  width:292px;
  max-width:calc(100vw - 32px);
  padding:15px 16px 14px;
  border-radius:14px;
  background:#fff;
  border:1px solid rgba(15,23,42,.07);
  box-shadow:0 14px 36px rgba(15,23,42,.16),0 2px 8px rgba(15,23,42,.06);
  animation:apf-pop .18s ease-out;
}
.dark #${ROOT_ID} .apf-card{
  background:#18181b;
  border-color:rgba(255,255,255,.09);
  box-shadow:0 14px 36px rgba(0,0,0,.5),0 2px 8px rgba(0,0,0,.35);
}
#${ROOT_ID} .apf-title{
  display:flex;align-items:center;gap:6px;
  margin:0 22px 6px 0;
  font-size:14px;font-weight:700;line-height:1.35;color:#0f172a;
}
.dark #${ROOT_ID} .apf-title{color:#f4f4f5}
#${ROOT_ID} .apf-dot{
  flex:none;width:7px;height:7px;border-radius:50%;
  background:#1677ff;box-shadow:0 0 0 3px rgba(22,119,255,.16);
}
#${ROOT_ID} .apf-desc{
  margin:0 0 12px;
  font-size:12px;line-height:1.6;color:#64748b;
}
.dark #${ROOT_ID} .apf-desc{color:#a1a1aa}
#${ROOT_ID} .apf-go{
  display:flex;align-items:center;justify-content:center;gap:6px;
  width:100%;height:40px;
  border:0;border-radius:10px;
  background:linear-gradient(135deg,#1677ff,#0b57d0);
  color:#fff;font-size:14px;font-weight:600;
  text-decoration:none;cursor:pointer;
  box-shadow:0 6px 16px rgba(22,119,255,.28);
  transition:transform .15s ease,box-shadow .15s ease;
}
#${ROOT_ID} .apf-go:hover{transform:translateY(-1px);box-shadow:0 9px 22px rgba(22,119,255,.34)}
#${ROOT_ID} .apf-go:active{transform:translateY(0)}
#${ROOT_ID} .apf-close{
  position:absolute;top:9px;right:9px;
  width:22px;height:22px;padding:0;
  display:flex;align-items:center;justify-content:center;
  border:0;border-radius:50%;
  background:rgba(15,23,42,.06);
  color:#64748b;font-size:13px;line-height:1;cursor:pointer;
  transition:background .15s ease,color .15s ease;
}
#${ROOT_ID} .apf-close:hover{background:rgba(15,23,42,.12);color:#0f172a}
.dark #${ROOT_ID} .apf-close{background:rgba(255,255,255,.1);color:#d4d4d8}
#${ROOT_ID} .apf-pill{
  display:inline-flex;align-items:center;gap:7px;
  height:42px;padding:0 17px;
  border:0;border-radius:999px;
  background:linear-gradient(135deg,#1677ff,#0b57d0);
  color:#fff;font-size:13px;font-weight:600;cursor:pointer;
  box-shadow:0 8px 22px rgba(22,119,255,.32);
  transition:transform .15s ease,box-shadow .15s ease;
}
#${ROOT_ID} .apf-pill:hover{transform:translateY(-1px);box-shadow:0 11px 26px rgba(22,119,255,.38)}
#${ROOT_ID} .apf-pill svg{flex:none}
@keyframes apf-pop{
  from{opacity:0;transform:translateY(6px) scale(.97)}
  to{opacity:1;transform:translateY(0) scale(1)}
}
@media (prefers-reduced-motion:reduce){
  #${ROOT_ID} .apf-card{animation:none}
  #${ROOT_ID} .apf-go,#${ROOT_ID} .apf-pill{transition:none}
}
`

const WALLET_ICON =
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
  desc.textContent = '人民币付款请走合作分店，支付宝 / 微信一键直达。'

  const go = document.createElement('a')
  go.className = 'apf-go'
  go.href = ENTRY_URL
  go.target = '_blank'
  go.rel = 'noopener noreferrer'
  go.innerHTML = WALLET_ICON + '<span>支付宝 / 微信</span>'

  card.appendChild(close)
  card.appendChild(title)
  card.appendChild(desc)
  card.appendChild(go)

  const pill = document.createElement('button')
  pill.type = 'button'
  pill.className = 'apf-pill'
  pill.innerHTML = WALLET_ICON + '<span>支付宝 / 微信</span>'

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

function shouldHide(pathname: string): boolean {
  return HIDE_PREFIXES.some((prefix) => pathname.startsWith(prefix))
}

export function mountAltPayFloat(): void {
  if (typeof document === 'undefined') return
  if (document.getElementById(ROOT_ID)) return

  injectStyle()
  const root = buildRoot()
  document.body.appendChild(root)

  let lastPath = ''
  const sync = () => {
    const path = window.location.pathname
    if (path === lastPath) return
    lastPath = path
    root.hidden = shouldHide(path)
  }
  sync()
  window.setInterval(sync, PATH_POLL_MS)
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', mountAltPayFloat, { once: true })
} else {
  mountAltPayFloat()
}

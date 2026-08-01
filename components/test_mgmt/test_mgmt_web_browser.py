"""测试管理功能容器：嵌入式 Chromium 浏览器（PyQt6-WebEngine）。"""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from PyQt6.QtCore import QDateTime, QEventLoop, QTimer, QUrl, Qt
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from utils.theme_palette import text_muted, text_primary

_WEBENGINE_ERROR: str | None
try:
    from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
    from PyQt6.QtWebEngineWidgets import QWebEngineView

    _WEBENGINE_OK = True
    _WEBENGINE_ERROR = None
except Exception as exc:  # noqa: BLE001 — 缺依赖时降级
    QWebEnginePage = None  # type: ignore[misc, assignment]
    QWebEngineProfile = None  # type: ignore[misc, assignment]
    QWebEngineView = None  # type: ignore[misc, assignment]
    _WEBENGINE_OK = False
    _WEBENGINE_ERROR = str(exc)

try:
    from PyQt6.QtNetwork import QNetworkCookie
except Exception:  # noqa: BLE001
    QNetworkCookie = None  # type: ignore[misc, assignment]


# 不默认打开外网主页：Bing/CDN 在部分网络下 TLS 失败会刷屏，并触发站点脚本 ReferenceError。
_DEFAULT_START_URL = "about:blank"
DEFAULT_JS_TIMEOUT_MS = 8_000
DEFAULT_LOAD_TIMEOUT_MS = 30_000
DEFAULT_SNAPSHOT_MAX_CHARS = 8_000
DEFAULT_ELEMENTS_CAP = 80
DEFAULT_NETWORKIDLE_SETTLE_MS = 500
DEFAULT_NETWORKIDLE_QUIET_MS = 300
DEFAULT_EVAL_MAX_CHARS = 12_000
DEFAULT_EVAL_TIMEOUT_MS = 8_000
DEFAULT_COOKIE_COLLECT_MS = 1_500
DEFAULT_COOKIE_STABLE_TICKS = 2
DEFAULT_COOKIE_POLL_MS = 80

# Soft guard only — not a security boundary.
_EVAL_DANGEROUS_RE = re.compile(
    r"(fetch\s*\(|XMLHttpRequest|eval\s*\(|Function\s*\(|import\s*\()",
    re.IGNORECASE,
)

_HOME_HTML_TMPL = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>浏览器</title>
<style>
  html, body {{
    margin: 0; height: 100%;
    font-family: {ui};
    background: #f4f5f7; color: #1f2329;
  }}
  .wrap {{
    min-height: 100%;
    display: flex; flex-direction: column;
    align-items: center; justify-content: center;
    padding: 32px 24px; box-sizing: border-box;
  }}
  h1 {{ font-size: 20px; font-weight: 600; margin: 0 0 8px; }}
  p {{ margin: 0; font-size: 13px; color: #646a73; line-height: 1.6; text-align: center; max-width: 420px; }}
  code {{
    font-family: {mono};
    background: rgba(0,0,0,0.06); padding: 1px 6px; border-radius: 4px;
  }}
</style>
</head>
<body>
  <div class="wrap">
    <h1>浏览器</h1>
    <p>在上方地址栏输入网址后按回车访问。<br/>
    例如 <code>https://example.com</code></p>
  </div>
</body>
</html>
"""


def _home_html() -> str:
    from utils.design_tokens import font_stack

    return _HOME_HTML_TMPL.format(ui=font_stack("ui"), mono=font_stack("mono"))


# 外部站点脚本噪声：CDN/TLS 失败后常见，对应用无诊断价值
_JS_NOISE_MARKERS = (
    "_w is not defined",
    "sb_st",
    "uet",
)


def normalize_http_url(raw: str) -> str | None:
    """仅允许 http(s)；自动补 https://。拒绝 javascript: 等。"""
    text = str(raw or "").strip()
    if not text:
        return None
    lower = text.lower()
    if lower.startswith(("javascript:", "data:", "file:", "vbscript:")):
        return None
    if "://" not in text:
        text = "https://" + text
    try:
        parsed = urlparse(text)
    except Exception:
        return None
    if parsed.scheme not in {"http", "https"}:
        return None
    if not parsed.netloc:
        return None
    return text


def _css_escape_for_js_string(value: str) -> str:
    return json.dumps(str(value or ""), ensure_ascii=False)


# Shared JS helpers for visibility / hit-test (also asserted in unit tests).
_JS_HIT_HELPERS = (
    "var __tmIsVis=function(n){"
    "  if(!n)return false;"
    "  var r=n.getBoundingClientRect();"
    "  if(r.width<2||r.height<2)return false;"
    "  var st=window.getComputedStyle(n);"
    "  return st.visibility!=='hidden'&&st.display!=='none'&&Number(st.opacity)>0.05;"
    "};"
    "var __tmDescNode=function(n){"
    "  if(!n)return null;"
    "  return {tag:(n.tagName||'').toLowerCase(),id:n.id||'',"
    "    cls:String(n.className||'').slice(0,50),"
    "    text:String(n.innerText||n.textContent||'').trim().slice(0,40)};"
    "};"
    "var __tmHitOk=function(el,hit){"
    "  return !!hit&&(hit===el||el.contains(hit)||hit.contains(el));"
    "};"
    "var __tmCenterHit=function(el){"
    "  var r=el.getBoundingClientRect();"
    "  var cx=Math.floor(r.left+r.width/2),cy=Math.floor(r.top+r.height/2);"
    "  var hit=doc.elementFromPoint(cx,cy);"
    "  return {hit:hit,cx:cx,cy:cy,hitOk:__tmHitOk(el,hit)};"
    "};"
    "var __tmRestorePe=function(restored){"
    "  for(var i=0;i<restored.length;i++){"
    "    var item=restored[i];"
    "    if(item.prev)item.node.style.pointerEvents=item.prev;"
    "    else item.node.style.removeProperty('pointer-events');"
    "  }"
    "};"
    "var __tmTryClearOverlay=function(el,restored){"
    "  var info=__tmCenterHit(el);"
    "  if(info.hitOk)return info;"
    "  var cur=info.hit;"
    "  while(cur&&cur!==el&&cur!==doc.documentElement){"
    "    if(cur!==el&&!el.contains(cur)&&!cur.contains(el)){"
    "      restored.push({node:cur,prev:cur.style.pointerEvents||''});"
    "      cur.style.setProperty('pointer-events','none','important');"
    "    }"
    "    cur=cur.parentElement;"
    "  }"
    "  return __tmCenterHit(el);"
    "};"
)


def _probe_inputs_js(*, frame_prelude: str, selector_js: str) -> str:
    """Compact probe: placeholder / hitTarget / activeElement for type results."""
    return (
        "(function(){"
        f"{frame_prelude}"
        f"{_JS_HIT_HELPERS}"
        f"var s={selector_js};"
        "var el=doc.querySelector(s);"
        "if(!el)return {ok:false,error:'元素未找到'};"
        "var info=__tmCenterHit(el);"
        "var ae=doc.activeElement;"
        "return {ok:true,"
        "  placeholder:String(el.placeholder||'').slice(0,40),"
        "  hitTarget:__tmDescNode(info.hit),"
        "  activeElement:{tag:(ae&&ae.tagName||'').toLowerCase(),"
        "    id:(ae&&ae.id)||'',isTarget:ae===el||el.contains(ae)},"
        "  hitOk:info.hitOk};"
        "})()"
    )


def _click_selector_js(*, frame_prelude: str, selector_js: str) -> str:
    return (
        "(function(){"
        f"{frame_prelude}"
        f"{_JS_HIT_HELPERS}"
        f"var s={selector_js};"
        "var el=doc.querySelector(s);"
        "if(!el)return {ok:false,error:'元素未找到'};"
        "try{el.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});}"
        "catch(e){try{el.scrollIntoView();}catch(e2){}}"
        "var restored=[];"
        "var info=__tmTryClearOverlay(el,restored);"
        "var overlays=[];"
        "if(!info.hitOk&&info.hit){overlays.push(__tmDescNode(info.hit));}"
        "if(!info.hitOk){"
        "  __tmRestorePe(restored);"
        "  return {ok:false,error:'元素被遮挡，无法点击',hit_ok:false,"
        "    hitTarget:__tmDescNode(info.hit),overlays:overlays};"
        "}"
        "var urlBefore=String(win.location&&win.location.href||'');"
        "var activeBefore=__tmDescNode(doc.activeElement);"
        "try{el.focus();}catch(e){}"
        "try{el.click();}catch(e2){"
        "  __tmRestorePe(restored);"
        "  return {ok:false,error:String(e2&&e2.message||e2||'点击失败')};"
        "}"
        "var urlAfter=String(win.location&&win.location.href||'');"
        "var out={ok:true,tag:(el.tagName||'').toLowerCase(),hit_ok:true,"
        "  hitTarget:__tmDescNode(info.hit),overlays:overlays,"
        "  url_changed:urlBefore!==urlAfter,url_before:urlBefore,url_after:urlAfter,"
        "  activeElement:__tmDescNode(doc.activeElement),"
        "  activeElement_before:activeBefore};"
        "  __tmRestorePe(restored);"
        "  return out;"
        "})()"
    )


def _type_selector_js(
    *,
    frame_prelude: str,
    selector_js: str,
    text_js: str,
    clear: bool,
) -> str:
    """Input script: scrollIntoView, hit-test, native setter + input/change."""
    clear_js = "true" if clear else "false"
    return (
        "(function(){"
        f"{frame_prelude}"
        f"{_JS_HIT_HELPERS}"
        f"var s={selector_js};var t={text_js};var clear={clear_js};"
        "var read=function(node){"
        "  if(node && 'value' in node) return String(node.value||'');"
        "  return String((node && (node.innerText||node.textContent))||'');"
        "};"
        "var setNative=function(node,val){"
        "  try{"
        "    var proto=node instanceof HTMLTextAreaElement"
        "      ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;"
        "    var desc=Object.getOwnPropertyDescriptor(proto,'value');"
        "    if(desc && desc.set){desc.set.call(node,val);return true;}"
        "  }catch(e){}"
        "  try{node.value=val;return true;}catch(e2){}"
        "  return false;"
        "};"
        "var fireInput=function(node,data){"
        "  try{"
        "    node.dispatchEvent(new InputEvent('input',{bubbles:true,cancelable:true,"
        "      data:data,inputType:'insertText'}));"
        "  }catch(e){node.dispatchEvent(new Event('input',{bubbles:true}));}"
        "  try{node.dispatchEvent(new Event('change',{bubbles:true}));}catch(e2){}"
        "};"
        "var el=doc.querySelector(s);"
        "if(!el)return {ok:false,error:'元素未找到'};"
        "try{el.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});}"
        "catch(e){try{el.scrollIntoView();}catch(e2){}}"
        "var restored=[];"
        "var info=__tmTryClearOverlay(el,restored);"
        "var overlays=[];"
        "if(!info.hitOk&&info.hit){overlays.push(__tmDescNode(info.hit));}"
        "if(!info.hitOk){"
        "  __tmRestorePe(restored);"
        "  return {ok:false,error:'元素被遮挡，无法输入',hit_ok:false,"
        "    hitTarget:__tmDescNode(info.hit),overlays:overlays};"
        "}"
        "try{el.focus();}catch(e){}"
        "try{el.click();}catch(e){}"
        "var ae=doc.activeElement;"
        "var focusOk=(ae===el||el.contains(ae));"
        "if(!focusOk){"
        "  __tmRestorePe(restored);"
        "  return {ok:false,error:'无法聚焦目标元素',hit_ok:true,focusOk:false,"
        "    hitTarget:__tmDescNode(info.hit),overlays:overlays,"
        "    probe:{placeholder:String(el.placeholder||'').slice(0,40),"
        "      hitTarget:__tmDescNode(info.hit),"
        "      activeElement:__tmDescNode(ae)}};"
        "}"
        "var before=read(el);"
        "var id=el.id||'';var name=el.getAttribute('name')||'';"
        "var typ=(el.type||el.tagName||'').toString().toLowerCase();"
        "var next=clear?t:((before||'')+t);"
        "if(clear){setNative(el,'');fireInput(el,'');}"
        "var wrote=setNative(el,next);"
        "fireInput(el,t);"
        "try{el.placeholder='';}catch(e){}"
        "try{"
        "  if(clear){try{el.select();}catch(e){}"
        "    document.execCommand('selectAll',false,null);}"
        "  if(document.execCommand('insertText',false,t)){wrote=true;}"
        "}catch(e){}"
        "var after=read(el);"
        "var matches=clear?(after===t):after.endsWith(t);"
        "var probe={placeholder:String(el.placeholder||'').slice(0,40),"
        "  hitTarget:__tmDescNode(info.hit),"
        "  activeElement:__tmDescNode(doc.activeElement)};"
        "var out={ok:matches,tag:(el.tagName||'').toLowerCase(),valueBefore:before,"
        "  valueAfter:after,id:id,name:name,inputType:typ,wanted:t,wrote:wrote,"
        "  hit_ok:true,focusOk:true,hitTarget:__tmDescNode(info.hit),overlays:overlays,"
        "  probe:probe};"
        "if(!matches){"
        "  out.error='输入未生效：页面值与期望不一致';"
        "}"
        "  __tmRestorePe(restored);"
        "  return out;"
        "})()"
    )


def _visible_wait_js(*, frame_prelude: str, selector_js: str) -> str:
    """Playwright-like visible: exists, layout box, not hidden, center hittable."""
    return (
        "(function(){"
        f"{frame_prelude}"
        f"{_JS_HIT_HELPERS}"
        f"var s={selector_js};"
        "var el=doc.querySelector(s);"
        "if(!el)return false;"
        "if(!__tmIsVis(el))return false;"
        "var info=__tmCenterHit(el);"
        "return info.hitOk;"
        "})()"
    )


def _fill_selector_js(
    *,
    frame_prelude: str,
    selector_js: str,
    text_js: str,
    clear: bool,
) -> str:
    """contenteditable / 通用可编辑区域填充（input/textarea 请用 browser_type）。"""
    clear_js = "true" if clear else "false"
    return (
        "(function(){"
        f"{frame_prelude}"
        f"var s={selector_js};var t={text_js};var clear={clear_js};"
        "var el=doc.querySelector(s);"
        "if(!el)return {ok:false,error:'元素未找到'};"
        "var tag=(el.tagName||'').toLowerCase();"
        "if(tag==='input'||tag==='textarea'){"
        "  return {ok:false,error:'input/textarea 请用 browser_type'};"
        "}"
        "var isCE=!!el.isContentEditable||el.getAttribute('contenteditable')==='true';"
        "var role=(el.getAttribute('role')||'').toLowerCase();"
        "if(!isCE&&role!=='textbox'){"
        "  return {ok:false,error:'非 contenteditable/可编辑区域'};"
        "}"
        "var read=function(n){"
        "  return String((n.innerText||n.textContent||'')).replace(/\\s+$/,'');"
        "};"
        "var before=read(el);"
        "try{el.focus();}catch(e){}"
        "try{el.click();}catch(e){}"
        "var next=clear?t:((before||'')+t);"
        "if(clear){"
        "  try{el.innerHTML='';}catch(e){el.textContent='';}"
        "}"
        "var wrote=false;"
        "try{"
        "  if(document.execCommand('insertText',false,t)){wrote=true;}"
        "  else{el.textContent=next;wrote=true;}"
        "}catch(e){el.textContent=next;wrote=true;}"
        "try{"
        "  el.dispatchEvent(new InputEvent('input',{bubbles:true,cancelable:true,data:t}));"
        "}catch(e2){el.dispatchEvent(new Event('input',{bubbles:true}));}"
        "try{el.dispatchEvent(new Event('change',{bubbles:true}));}catch(e3){}"
        "var after=read(el);"
        "var matches=clear?(after===t):after.endsWith(t);"
        "return {ok:matches,tag:tag,valueBefore:before,valueAfter:after,wanted:t,"
        "  isContentEditable:isCE,error:matches?'':'填充未生效'};"
        "})()"
    )


def _scroll_js(
    *,
    frame_prelude: str,
    selector_js: str | None,
    delta_y: int,
    to: str,
) -> str:
    sel_part = "null" if selector_js is None else selector_js
    to_js = _css_escape_for_js_string(str(to or ""))
    return (
        "(function(){"
        f"{frame_prelude}"
        f"var s={sel_part};var deltaY={int(delta_y)};var to={to_js};"
        "var target=null;"
        "if(s){target=doc.querySelector(s);if(!target)return {ok:false,error:'元素未找到'};}"
        "var scrollEl=function(node,dy,mode){"
        "  if(mode==='top'){node.scrollTop=0;return;}"
        "  if(mode==='bottom'){node.scrollTop=node.scrollHeight;return;}"
        "  if(mode==='into_view'){"
        "    try{node.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});}"
        "    catch(e){node.scrollIntoView();}"
        "    return;"
        "  }"
        "  if(dy){node.scrollBy(0,dy);}"
        "};"
        "if(target){scrollEl(target,deltaY,to);"
        "  return {ok:true,scope:'element',scrollTop:target.scrollTop,scrollLeft:target.scrollLeft};"
        "}"
        "if(to==='top'){win.scrollTo(0,0);}"
        "else if(to==='bottom'){"
        "  var h=Math.max(doc.body.scrollHeight,doc.documentElement.scrollHeight);"
        "  win.scrollTo(0,h);"
        "}"
        "else if(to==='into_view'){return {ok:false,error:'into_view 需要 selector/ref'};}"
        "else if(deltaY){win.scrollBy(0,deltaY);}"
        "else{return {ok:false,error:'缺少 delta_y 或 to'};}"
        "return {ok:true,scope:'window',scrollTop:win.scrollY||doc.documentElement.scrollTop,"
        "  scrollLeft:win.scrollX||doc.documentElement.scrollLeft};"
        "})()"
    )


def _select_option_js(
    *,
    frame_prelude: str,
    selector_js: str,
    value_js: str | None,
    label_js: str | None,
    index: int | None,
) -> str:
    val = value_js if value_js is not None else "null"
    lbl = label_js if label_js is not None else "null"
    idx = "null" if index is None else str(int(index))
    return (
        "(function(){"
        f"{frame_prelude}"
        f"var s={selector_js};var val={val};var lbl={lbl};var idx={idx};"
        "var el=doc.querySelector(s);"
        "if(!el)return {ok:false,error:'元素未找到'};"
        "if((el.tagName||'').toLowerCase()!=='select'){"
        "  return {ok:false,error:'不是 select 元素'};"
        "}"
        "var opt=null;"
        "if(idx!==null&&idx>=0&&idx<el.options.length){opt=el.options[idx];}"
        "else if(val!==null){opt=Array.prototype.find.call(el.options,function(o){return o.value===val;});}"
        "else if(lbl!==null){"
        "  opt=Array.prototype.find.call(el.options,function(o){"
        "    return String(o.text||o.label||'').trim()===String(lbl).trim();"
        "  });"
        "}"
        "else{return {ok:false,error:'缺少 value/label/index'};}"
        "if(!opt)return {ok:false,error:'选项未找到'};"
        "el.value=opt.value;"
        "opt.selected=true;"
        "try{el.dispatchEvent(new Event('input',{bubbles:true}));}catch(e){}"
        "try{el.dispatchEvent(new Event('change',{bubbles:true}));}catch(e2){}"
        "return {ok:true,tag:'select',value:el.value,label:String(opt.text||opt.label||''),"
        "  index:opt.index};"
        "})()"
    )


def _hover_js(*, frame_prelude: str, selector_js: str) -> str:
    return (
        "(function(){"
        f"{frame_prelude}"
        f"var s={selector_js};"
        "var el=doc.querySelector(s);"
        "if(!el)return {ok:false,error:'元素未找到'};"
        "var r=el.getBoundingClientRect();"
        "var cx=Math.floor(r.left+r.width/2);"
        "var cy=Math.floor(r.top+r.height/2);"
        "var mk=function(type){"
        "  return new MouseEvent(type,{bubbles:true,cancelable:true,view:win,"
        "    clientX:cx,clientY:cy,screenX:cx,screenY:cy});"
        "};"
        "try{el.dispatchEvent(mk('mouseover'));}catch(e){}"
        "try{el.dispatchEvent(mk('mouseenter'));}catch(e){}"
        "try{el.dispatchEvent(mk('mousemove'));}catch(e){}"
        "var hit=doc.elementFromPoint(cx,cy);"
        "var hitOk=!!hit&&(hit===el||el.contains(hit)||hit.contains(el));"
        "return {ok:true,tag:(el.tagName||'').toLowerCase(),hitMatches:hitOk,"
        "  hitTag:hit?(hit.tagName||'').toLowerCase():''};"
        "})()"
    )


def _key_event_js(*, frame_prelude: str, selector_js: str | None, key_js: str) -> str:
    sel_part = "null" if selector_js is None else selector_js
    return (
        "(function(){"
        f"{frame_prelude}"
        f"var s={sel_part};var keyName={key_js};"
        "var map={"
        "  Enter:{key:'Enter',code:'Enter',keyCode:13},"
        "  Tab:{key:'Tab',code:'Tab',keyCode:9},"
        "  Escape:{key:'Escape',code:'Escape',keyCode:27},"
        "  Backspace:{key:'Backspace',code:'Backspace',keyCode:8},"
        "  Delete:{key:'Delete',code:'Delete',keyCode:46},"
        "  ArrowUp:{key:'ArrowUp',code:'ArrowUp',keyCode:38},"
        "  ArrowDown:{key:'ArrowDown',code:'ArrowDown',keyCode:40},"
        "  ArrowLeft:{key:'ArrowLeft',code:'ArrowLeft',keyCode:37},"
        "  ArrowRight:{key:'ArrowRight',code:'ArrowRight',keyCode:39},"
        "  Home:{key:'Home',code:'Home',keyCode:36},"
        "  End:{key:'End',code:'End',keyCode:35},"
        "  PageUp:{key:'PageUp',code:'PageUp',keyCode:33},"
        "  PageDown:{key:'PageDown',code:'PageDown',keyCode:34},"
        "  Space:{key:' ',code:'Space',keyCode:32}"
        "};"
        "var info=map[keyName]||{key:keyName,code:keyName,keyCode:0};"
        "var el=doc.activeElement||doc.body;"
        "if(s){el=doc.querySelector(s);if(!el)return {ok:false,error:'元素未找到'};"
        "  try{el.focus();}catch(e){} try{el.click();}catch(e2){}}"
        "var opts={key:info.key,code:info.code,bubbles:true,cancelable:true};"
        "try{el.dispatchEvent(new KeyboardEvent('keydown',opts));}catch(e3){}"
        "try{el.dispatchEvent(new KeyboardEvent('keypress',opts));}catch(e4){}"
        "try{el.dispatchEvent(new KeyboardEvent('keyup',opts));}catch(e5){}"
        "return {ok:true,tag:(el.tagName||'').toLowerCase(),key:info.key,method:'js'};"
        "})()"
    )


def _normalize_key_name(raw: str) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    aliases = {
        "enter": "Enter",
        "return": "Enter",
        "tab": "Tab",
        "escape": "Escape",
        "esc": "Escape",
        "backspace": "Backspace",
        "delete": "Delete",
        "del": "Delete",
        "arrowup": "ArrowUp",
        "up": "ArrowUp",
        "arrowdown": "ArrowDown",
        "down": "ArrowDown",
        "arrowleft": "ArrowLeft",
        "left": "ArrowLeft",
        "arrowright": "ArrowRight",
        "right": "ArrowRight",
        "home": "Home",
        "end": "End",
        "pageup": "PageUp",
        "pagedown": "PageDown",
        "space": "Space",
        " ": "Space",
    }
    lower = text.lower()
    if lower in aliases:
        return aliases[lower]
    if len(text) == 1:
        return text.upper() if text.isalpha() else text
    return text


def _qt_key_for_name(key_name: str) -> Any:
    from PyQt6.QtCore import Qt

    mapping = {
        "Enter": Qt.Key.Key_Return,
        "Tab": Qt.Key.Key_Tab,
        "Escape": Qt.Key.Key_Escape,
        "Backspace": Qt.Key.Key_Backspace,
        "Delete": Qt.Key.Key_Delete,
        "ArrowUp": Qt.Key.Key_Up,
        "ArrowDown": Qt.Key.Key_Down,
        "ArrowLeft": Qt.Key.Key_Left,
        "ArrowRight": Qt.Key.Key_Right,
        "Home": Qt.Key.Key_Home,
        "End": Qt.Key.Key_End,
        "PageUp": Qt.Key.Key_PageUp,
        "PageDown": Qt.Key.Key_PageDown,
        "Space": Qt.Key.Key_Space,
    }
    if key_name in mapping:
        return mapping[key_name]
    if len(key_name) == 1:
        return ord(key_name.upper())
    return None


def _parse_qt_modifiers(raw: Any) -> Any:
    from PyQt6.QtCore import Qt

    mods = Qt.KeyboardModifier.NoModifier
    items: list[str] = []
    if isinstance(raw, str):
        items = [p.strip() for p in raw.replace("+", ",").split(",") if p.strip()]
    elif isinstance(raw, list):
        items = [str(x).strip() for x in raw if str(x).strip()]
    for item in items:
        low = item.lower()
        if low in {"ctrl", "control"}:
            mods |= Qt.KeyboardModifier.ControlModifier
        elif low in {"shift"}:
            mods |= Qt.KeyboardModifier.ShiftModifier
        elif low in {"alt", "option"}:
            mods |= Qt.KeyboardModifier.AltModifier
        elif low in {"meta", "cmd", "command", "win"}:
            mods |= Qt.KeyboardModifier.MetaModifier
    return mods


def resolve_target_selector(*, selector: str = "", ref: str = "") -> str | None:
    """Prefer ``data-tm-ref`` from snapshot; else CSS selector. None if neither."""
    ref_s = str(ref or "").strip()
    if ref_s:
        # CSS attribute selector; escape quotes in ref value
        safe = ref_s.replace("\\", "\\\\").replace('"', '\\"')
        return f'[data-tm-ref="{safe}"]'
    sel = str(selector or "").strip()
    return sel or None


def eval_expression_rejected(expression: str) -> str | None:
    """Soft guard: return error string if expression looks dangerous; else None."""
    text = str(expression or "")
    if not text.strip():
        return "缺少 expression"
    if _EVAL_DANGEROUS_RE.search(text):
        return (
            "expression 含有软拦截模式（fetch/XMLHttpRequest/eval/Function/import）；"
            "此为启发式防护，非安全边界"
        )
    return None


def _frame_resolve_js(frame_selector: str) -> str:
    """JS snippet: resolve `doc`/`win` for optional same-origin iframe (no nesting)."""
    fs = _css_escape_for_js_string(str(frame_selector or "").strip())
    return (
        "var __tmFr=%s;"
        "var doc=document,win=window;"
        "if(__tmFr){"
        "var iframe=document.querySelector(__tmFr);"
        "if(!iframe)return {ok:false,error:'iframe 未找到'};"
        "try{"
        "doc=iframe.contentDocument||"
        "(iframe.contentWindow&&iframe.contentWindow.document)||null;"
        "}catch(e){return {ok:false,error:'跨域 iframe 不可访问'};}"
        "if(!doc)return {ok:false,error:'跨域 iframe 不可访问'};"
        "win=iframe.contentWindow||window;"
        "}" % fs
    )


_ELEMENTS_MARK_JS = """
(function(){
  %s
  var cap = %d;
  var prev = doc.querySelectorAll('[data-tm-ref]');
  for (var i = 0; i < prev.length; i++) prev[i].removeAttribute('data-tm-ref');
  var sel = 'a[href], button, input, textarea, select, [role="button"], [role="link"], [role="textbox"], [role="checkbox"], [role="radio"], [role="combobox"], [role="menuitem"], [role="tab"], [onclick]';
  var nodes = doc.querySelectorAll(sel);
  var out = [];
  var n = 0;
  for (var i = 0; i < nodes.length && n < cap; i++) {
    var el = nodes[i];
    try {
      var st = (win.getComputedStyle || window.getComputedStyle)(el);
      if (st && (st.display === 'none' || st.visibility === 'hidden')) continue;
      if (el.disabled) continue;
    } catch (e) {}
    n += 1;
    var ref = 'e' + n;
    el.setAttribute('data-tm-ref', ref);
    var tag = (el.tagName || '').toLowerCase();
    var role = (el.getAttribute('role') || '').trim();
    if (!role) {
      if (tag === 'a') role = 'link';
      else if (tag === 'button') role = 'button';
      else if (tag === 'input') role = (el.type || 'textbox');
      else if (tag === 'textarea') role = 'textbox';
      else if (tag === 'select') role = 'combobox';
      else role = tag || 'element';
    }
    var name = (el.getAttribute('aria-label') || el.getAttribute('placeholder') ||
      el.getAttribute('title') || el.getAttribute('name') || el.getAttribute('alt') ||
      (el.innerText || el.textContent || '')).replace(/\\s+/g, ' ').trim();
    if (name.length > 80) name = name.slice(0, 77) + '…';
    var id = el.id ? ('#' + el.id) : '';
    var cls = '';
    try {
      if (el.classList && el.classList.length) {
        cls = '.' + Array.prototype.slice.call(el.classList, 0, 2).join('.');
      }
    } catch (e2) {}
    var selector = tag + id + cls;
    out.push({ref: ref, role: role, name: name, selector: selector, tag: tag});
  }
  return {ok: true, elements: out, count: out.length};
})()
"""


class _QuietWebEnginePage(QWebEnginePage if QWebEnginePage is not None else object):  # type: ignore[misc]
    """过滤外站常见控制台噪声；证书错误默认拒绝（不静默放行）。"""

    def javaScriptConsoleMessage(self, level, message, lineNumber, sourceID) -> None:  # noqa: N802
        text = str(message or "")
        if any(marker in text for marker in _JS_NOISE_MARKERS):
            return
        try:
            super().javaScriptConsoleMessage(level, message, lineNumber, sourceID)
        except Exception:
            pass


def _coerce_js_result(result: Any, *, default_error: str) -> dict[str, Any]:
    if isinstance(result, dict):
        ok = bool(result.get("ok"))
        return {
            "ok": ok,
            "error": "" if ok else str(result.get("error") or default_error),
            "tag": str(result.get("tag") or ""),
        }
    if result is True:
        return {"ok": True, "error": "", "tag": ""}
    if result is False or result is None:
        return {"ok": False, "error": default_error, "tag": ""}
    return {"ok": True, "error": "", "tag": "", "raw": result}


_webengine_warm_view: Any = None


def warm_webengine_process(parent: QWidget | None = None) -> bool:
    """提前拉起 Chromium 子进程，避免首次 Agent 开页时整窗闪白/像重载。"""
    global _webengine_warm_view
    if not _WEBENGINE_OK or QWebEngineView is None:
        return False
    if _webengine_warm_view is not None:
        return True
    try:
        view = QWebEngineView(parent)
        view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        view.resize(1, 1)
        view.hide()
        view.setHtml("<!DOCTYPE html><html><head><meta charset='utf-8'/></head><body></body></html>", QUrl("about:blank"))
        _webengine_warm_view = view
        return True
    except Exception:
        return False


class TestMgmtWebBrowser(QWidget):
    """简易地址栏 + QWebEngineView；不可用时显示安装提示。"""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        start_url: str = _DEFAULT_START_URL,
        show_home: bool = True,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("TestMgmtWebBrowser")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self._load_ok: bool | None = None
        self._loading = False
        self._busy = False
        self._wait_gen = 0
        self._shutting_down = False
        self._profile = None
        self._btn_back = None
        self._btn_fwd = None
        self._btn_reload = None
        # 复用等待器，避免每次 QEventLoop(self) 产生孤儿 QObject
        self._wait_loop = QEventLoop(self)
        self._wait_timer = QTimer(self)
        self._wait_timer.setSingleShot(True)

        if not _WEBENGINE_OK or QWebEngineView is None:
            err = (_WEBENGINE_ERROR or "import failed").strip()
            if "AA_ShareOpenGLContexts" in err or "QtWebEngineWidgets must be imported" in err:
                tip_text = (
                    "浏览器引擎初始化失败（需在启动时启用 WebEngine）。\n"
                    "请完全退出后重新启动应用。\n\n"
                    f"详情：{err}"
                )
            else:
                tip_text = (
                    "未安装或无法加载 PyQt6-WebEngine，无法嵌入 Chromium 浏览器。\n"
                    "请执行：pip install PyQt6-WebEngine\n\n"
                    f"详情：{err}"
                )
            tip = QLabel(tip_text, self)
            tip.setObjectName("TestMgmtWebBrowserMissing")
            tip.setWordWrap(True)
            tip.setAlignment(Qt.AlignmentFlag.AlignCenter)
            tip.setMargin(24)
            root.addWidget(tip, 1)
            self._view = None
            self._url = None
            self.apply_theme()
            return

        bar = QHBoxLayout()
        bar.setContentsMargins(8, 6, 8, 6)
        bar.setSpacing(6)
        self._btn_back = QPushButton("←", self)
        self._btn_fwd = QPushButton("→", self)
        self._btn_reload = QPushButton("↻", self)
        for btn in (self._btn_back, self._btn_fwd, self._btn_reload):
            btn.setFixedSize(28, 28)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            bar.addWidget(btn)
        self._url = QLineEdit(self)
        self._url.setObjectName("TestMgmtBrowserUrl")
        self._url.setPlaceholderText("输入网址，例如 https://example.com")
        self._url.returnPressed.connect(self._navigate)
        bar.addWidget(self._url, 1)
        root.addLayout(bar)

        self._view = QWebEngineView(self)
        # 每页签独立命名 Profile（非 OTR），关闭时清理；Cookie 导入/导出仍可用
        if QWebEnginePage is not None and QWebEngineProfile is not None:
            profile_name = f"tm_browser_{uuid.uuid4().hex[:12]}"
            self._profile = QWebEngineProfile(profile_name, self)
            self._view.setPage(_QuietWebEnginePage(self._profile, self._view))
        elif QWebEnginePage is not None:
            self._view.setPage(_QuietWebEnginePage(self._view))
        root.addWidget(self._view, 1)
        self._view.urlChanged.connect(self._on_url_changed)
        self._view.loadStarted.connect(self._on_load_started)
        self._view.loadFinished.connect(self._on_load_finished)
        self._btn_back.clicked.connect(self._view.back)
        self._btn_fwd.clicked.connect(self._view.forward)
        self._btn_reload.clicked.connect(self._on_reload)

        self.apply_theme()
        # Agent 首次导航：直接 load 目标 URL，避免先 setHtml 首页再跳转造成「整页重载」感
        initial = str(start_url or "").strip() or _DEFAULT_START_URL
        http_target = normalize_http_url(initial)
        if http_target:
            self._load_ok = None
            self._loading = True
            if self._url is not None:
                self._url.setText(http_target)
            self._view.load(QUrl(http_target))
        elif show_home:
            self._open_start(initial)
        else:
            # 空白起步，等后续 navigate；不渲染本地欢迎页
            self._load_ok = True
            self._loading = False
            try:
                self._view.setUrl(QUrl("about:blank"))
            except Exception:
                pass

    def _on_load_started(self) -> None:
        self._loading = True
        self._load_ok = None

    def _on_load_finished(self, ok: bool) -> None:
        self._loading = False
        self._load_ok = bool(ok)

    def is_available(self) -> bool:
        return self._view is not None

    def current_url(self) -> str:
        if self._view is None:
            return ""
        try:
            return str(self._view.url().toString() or "")
        except Exception:
            return ""

    def navigate(
        self,
        url: str,
        *,
        wait: bool = True,
        timeout_ms: int = DEFAULT_LOAD_TIMEOUT_MS,
        wait_until: str = "load",
    ) -> dict[str, Any]:
        """可编程导航；仅 http(s)。

        wait_until:
          - ``load``：等待 loadFinished（默认）
          - ``domcontentloaded``：轮询 ``document.readyState`` 至 interactive/complete
          - ``networkidle``：load 完成 + DOM complete + 短 quiet 窗口（非真实网络空闲）
        """
        if self._view is None:
            return {"ok": False, "error": "浏览器引擎不可用", "url": ""}
        target = normalize_http_url(url)
        if not target:
            return {"ok": False, "error": "仅支持 http(s) URL", "url": str(url or "")}
        until = str(wait_until or "load").strip().lower() or "load"
        if until not in {"load", "domcontentloaded", "networkidle"}:
            until = "load"
        if self._url is not None:
            self._url.setText(target)
        self._load_ok = None
        self._loading = True
        self._view.load(QUrl(target))
        if wait:
            if until == "domcontentloaded":
                loaded = self._wait_ready_state(timeout_ms=timeout_ms)
            else:
                loaded = self.wait_loaded(timeout_ms=timeout_ms)
                if loaded and until == "networkidle":
                    self._settle_ms(DEFAULT_NETWORKIDLE_SETTLE_MS)
                    loaded = self._wait_load_quiet(
                        quiet_ms=DEFAULT_NETWORKIDLE_QUIET_MS
                    )
            return {
                "ok": bool(loaded and self._load_ok is not False),
                "url": self.current_url() or target,
                "loaded": loaded,
                "wait_until": until,
                "error": "" if loaded else f"加载超时（>{int(timeout_ms)}ms）",
            }
        return {
            "ok": True,
            "url": target,
            "loaded": False,
            "wait_until": until,
            "error": "",
        }

    def _begin_wait(self) -> int | None:
        """Acquire reusable wait loop; None if busy / shutting down."""
        if self._shutting_down or self._busy:
            return None
        if self._wait_loop.isRunning():
            return None
        self._busy = True
        self._wait_gen += 1
        return self._wait_gen

    def _end_wait(self, gen: int) -> None:
        if gen == self._wait_gen:
            self._busy = False
        try:
            self._wait_timer.stop()
        except RuntimeError:
            pass
        try:
            self._wait_timer.timeout.disconnect()
        except (TypeError, RuntimeError):
            pass

    def _exec_wait(self, timeout_ms: int, *, gen: int) -> None:
        """Run reusable event loop until timeout or quit(); ignore stale gen."""
        try:
            self._wait_timer.timeout.disconnect()
        except (TypeError, RuntimeError):
            pass

        def _on_timeout() -> None:
            if gen != self._wait_gen:
                return
            if self._wait_loop.isRunning():
                self._wait_loop.quit()

        self._wait_timer.timeout.connect(_on_timeout)
        self._wait_timer.start(max(0, int(timeout_ms)))
        if not self._wait_loop.isRunning():
            self._wait_loop.exec()
        try:
            self._wait_timer.stop()
        except RuntimeError:
            pass

    def _settle_ms(self, ms: int) -> bool:
        """Block for ms using reusable waiters. False if reentrant/busy."""
        gen = self._begin_wait()
        if gen is None:
            return False
        try:
            self._exec_wait(max(0, int(ms)), gen=gen)
            return True
        finally:
            self._end_wait(gen)

    def _wait_ready_state(self, *, timeout_ms: int) -> bool:
        """近似 DOMContentLoaded：readyState 为 interactive/complete。"""
        deadline = time.monotonic() + max(0.1, int(timeout_ms) / 1000.0)
        script = (
            "(function(){try{var s=document.readyState||'';"
            "return s==='interactive'||s==='complete';}catch(e){return false;}})()"
        )
        while time.monotonic() < deadline:
            if self._shutting_down:
                return False
            if self.run_js(script, timeout_ms=min(DEFAULT_JS_TIMEOUT_MS, 2000)):
                return True
            # 若主帧已 loadFinished 也算成功
            if not self._loading and self._load_ok is not None:
                return True
            if not self._settle_ms(100):
                # reentrant/busy：短暂让出，避免忙等占死
                time.sleep(0.05)
        return bool(not self._loading and self._load_ok is not None)

    def wait_loaded(self, *, timeout_ms: int = DEFAULT_LOAD_TIMEOUT_MS) -> bool:
        if self._view is None or self._shutting_down:
            return False
        if not self._loading and self._load_ok is not None:
            return True
        gen = self._begin_wait()
        if gen is None:
            return False

        def _done(_ok: bool = False) -> None:
            if gen != self._wait_gen:
                return
            if self._wait_loop.isRunning():
                self._wait_loop.quit()

        try:
            self._view.loadFinished.connect(_done)
            if self._loading or self._load_ok is None:
                self._exec_wait(max(100, int(timeout_ms)), gen=gen)
        finally:
            try:
                self._view.loadFinished.disconnect(_done)
            except (TypeError, RuntimeError):
                pass
            self._end_wait(gen)
        return not self._loading and self._load_ok is not None

    def _wait_load_quiet(self, *, quiet_ms: int = DEFAULT_NETWORKIDLE_QUIET_MS) -> bool:
        """After load: brief quiet window while readyState stays complete."""
        deadline = time.monotonic() + max(0.3, int(quiet_ms) / 1000.0 + 0.5)
        stable_since = time.monotonic()
        while time.monotonic() < deadline:
            if self._shutting_down or self._loading:
                stable_since = time.monotonic()
            else:
                rs = self.run_js(
                    "(function(){try{return document.readyState||'';}catch(e){return '';}})()",
                    timeout_ms=min(DEFAULT_JS_TIMEOUT_MS, 1500),
                )
                if rs != "complete":
                    stable_since = time.monotonic()
                elif time.monotonic() - stable_since >= int(quiet_ms) / 1000.0:
                    return True
            if not self._settle_ms(50):
                time.sleep(0.05)
        return not self._loading and self._load_ok is not False

    def run_js(self, script: str, *, timeout_ms: int = DEFAULT_JS_TIMEOUT_MS) -> Any:
        """同步执行 JS，超时返回 None。"""
        if self._view is None or self._shutting_down:
            return None
        page = self._view.page()
        if page is None:
            return None
        gen = self._begin_wait()
        if gen is None:
            return None
        box: dict[str, Any] = {"done": False, "value": None}

        def _cb(result: Any) -> None:
            if gen != self._wait_gen:
                return
            box["done"] = True
            box["value"] = result
            if self._wait_loop.isRunning():
                self._wait_loop.quit()

        try:
            page.runJavaScript(str(script or ""), _cb)
            if not box["done"]:
                self._exec_wait(max(100, int(timeout_ms)), gen=gen)
        finally:
            self._end_wait(gen)
        if not box["done"]:
            return None
        return box["value"]

    def snapshot_text(
        self,
        *,
        max_chars: int = DEFAULT_SNAPSHOT_MAX_CHARS,
        frame_selector: str = "",
    ) -> dict[str, Any]:
        if self._view is None:
            return {"ok": False, "error": "浏览器引擎不可用", "url": "", "text": ""}
        limit = max(200, min(int(max_chars or DEFAULT_SNAPSHOT_MAX_CHARS), 24_000))
        fr = _frame_resolve_js(frame_selector)
        raw = self.run_js(
            "(function(){%s try{return (doc.body && doc.body.innerText) || "
            "doc.documentElement.innerText || '';}catch(e){return '';}})()"
            % fr
        )
        if isinstance(raw, dict) and raw.get("ok") is False:
            return {
                "ok": False,
                "error": str(raw.get("error") or "快照失败"),
                "url": self.current_url(),
                "text": "",
                "frame_selector": str(frame_selector or ""),
            }
        text = str(raw or "").strip()
        if len(text) > limit:
            text = text[:limit].rstrip() + "\n…（已截断）"
        out = {
            "ok": True,
            "url": self.current_url(),
            "text": text,
            "chars": len(text),
            "error": "",
        }
        if str(frame_selector or "").strip():
            out["frame_selector"] = str(frame_selector).strip()
        return out

    def snapshot_elements(
        self,
        *,
        max_elements: int = DEFAULT_ELEMENTS_CAP,
        frame_selector: str = "",
    ) -> dict[str, Any]:
        """标记可交互元素 ``data-tm-ref``，返回结构化列表。"""
        if self._view is None:
            return {
                "ok": False,
                "error": "浏览器引擎不可用",
                "url": "",
                "elements": [],
                "text": "",
            }
        cap = max(1, min(int(max_elements or DEFAULT_ELEMENTS_CAP), 120))
        fr = _frame_resolve_js(frame_selector)
        raw = self.run_js(
            _ELEMENTS_MARK_JS % (fr, cap), timeout_ms=DEFAULT_JS_TIMEOUT_MS
        )
        if isinstance(raw, dict) and raw.get("ok") is False and "elements" not in raw:
            return {
                "ok": False,
                "error": str(raw.get("error") or "元素快照失败"),
                "url": self.current_url(),
                "elements": [],
                "text": "",
                "frame_selector": str(frame_selector or ""),
            }
        elements: list[dict[str, Any]] = []
        if isinstance(raw, dict):
            items = raw.get("elements")
            if isinstance(items, list):
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    elements.append(
                        {
                            "ref": str(item.get("ref") or ""),
                            "role": str(item.get("role") or ""),
                            "name": str(item.get("name") or ""),
                            "selector": str(item.get("selector") or ""),
                        }
                    )
        url = self.current_url()
        lines = [f"URL: {url}", f"可交互元素（{len(elements)}）："]
        if str(frame_selector or "").strip():
            lines.insert(1, f"frame: {str(frame_selector).strip()}")
        for el in elements:
            name = el.get("name") or ""
            role = el.get("role") or "element"
            ref = el.get("ref") or ""
            bit = f"  [{ref}] {role}"
            if name:
                bit += f" «{name}»"
            lines.append(bit)
        text = "\n".join(lines)
        out = {
            "ok": True,
            "url": url,
            "elements": elements,
            "text": text,
            "count": len(elements),
            "error": "",
        }
        if str(frame_selector or "").strip():
            out["frame_selector"] = str(frame_selector).strip()
        return out

    def screenshot(self, save_path: str) -> dict[str, Any]:
        """视口截图（``QWebEngineView.grab()``）保存为 PNG。"""
        path = str(save_path or "").strip()
        if not path:
            return {"ok": False, "error": "缺少保存路径", "path": ""}
        if self._view is None:
            return {"ok": False, "error": "浏览器引擎不可用", "path": ""}
        try:
            pixmap = self._view.grab()
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"截图失败：{exc}", "path": ""}
        if pixmap is None or pixmap.isNull():
            return {"ok": False, "error": "截图失败（空画面）", "path": ""}
        try:
            ok = bool(pixmap.save(path, "PNG"))
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"保存 PNG 失败：{exc}", "path": ""}
        if not ok:
            return {"ok": False, "error": "保存 PNG 失败", "path": ""}
        return {
            "ok": True,
            "path": path,
            "url": self.current_url(),
            "error": "",
        }

    def click_selector(
        self,
        css: str = "",
        *,
        ref: str = "",
        frame_selector: str = "",
    ) -> dict[str, Any]:
        sel = resolve_target_selector(selector=css, ref=ref)
        if not sel:
            return {"ok": False, "error": "缺少 selector 或 ref"}
        if self._view is None:
            return {"ok": False, "error": "浏览器引擎不可用"}
        fr = _frame_resolve_js(frame_selector)
        script = _click_selector_js(
            frame_prelude=fr,
            selector_js=_css_escape_for_js_string(sel),
        )
        result = self.run_js(script)
        out = _coerce_js_result(result, default_error="点击失败")
        if isinstance(result, dict):
            for key in (
                "hit_ok",
                "hitTarget",
                "overlays",
                "url_changed",
                "url_before",
                "url_after",
                "activeElement",
                "activeElement_before",
            ):
                if key in result:
                    out[key] = result[key]
        out["selector"] = sel
        if str(ref or "").strip():
            out["ref"] = str(ref).strip()
        if str(frame_selector or "").strip():
            out["frame_selector"] = str(frame_selector).strip()
        return out

    def _read_selector_value(
        self, sel: str, *, frame_selector: str = ""
    ) -> dict[str, Any]:
        fr = _frame_resolve_js(frame_selector)
        script = (
            "(function(){%s var s=%s;var el=doc.querySelector(s);"
            "if(!el)return {ok:false,error:'元素未找到',value:''};"
            "var v=('value' in el)?String(el.value||''):String(el.innerText||el.textContent||'');"
            "return {ok:true,value:v,id:el.id||'',tag:(el.tagName||'').toLowerCase()};})()"
            % (fr, _css_escape_for_js_string(sel))
        )
        raw = self.run_js(script)
        if isinstance(raw, dict):
            return raw
        return {"ok": False, "error": "读取失败", "value": ""}

    def _focus_selector_for_keys(
        self, sel: str, *, clear: bool, frame_selector: str = ""
    ) -> dict[str, Any]:
        fr = _frame_resolve_js(frame_selector)
        script = (
            "(function(){%s var s=%s;var clear=%s;var el=doc.querySelector(s);"
            "if(!el)return {ok:false,error:'元素未找到'};"
            "try{el.focus();}catch(e){}"
            "try{el.click();}catch(e){}"
            "if(clear){try{el.select();}catch(e){}"
            "try{document.execCommand('selectAll',false,null);}catch(e){}}"
            "return {ok:true,tag:(el.tagName||'').toLowerCase()};})()"
            % (
                fr,
                _css_escape_for_js_string(sel),
                "true" if clear else "false",
            )
        )
        raw = self.run_js(script)
        return raw if isinstance(raw, dict) else {"ok": False, "error": "聚焦失败"}

    def _type_via_qt_keys(self, text: str, *, clear: bool) -> dict[str, Any]:
        """经 Qt 向 WebEngine 视图注入真实按键（绕过部分站点对 JS 赋值的拦截）。"""
        if self._view is None:
            return {"ok": False, "error": "浏览器引擎不可用", "method": "qt_keys"}
        try:
            from PyQt6.QtGui import QKeySequence
            from PyQt6.QtTest import QTest
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"QTest 不可用: {exc}", "method": "qt_keys"}
        try:
            self._view.setFocus(Qt.FocusReason.OtherFocusReason)
            target = self._view.focusProxy() or self._view
            target.setFocus(Qt.FocusReason.OtherFocusReason)
            if clear:
                try:
                    QTest.keySequence(
                        target, QKeySequence(QKeySequence.StandardKey.SelectAll)
                    )
                except Exception:
                    QTest.keyClick(
                        target,
                        Qt.Key.Key_A,
                        Qt.KeyboardModifier.ControlModifier,
                    )
                QTest.keyClick(target, Qt.Key.Key_Backspace)
            if text:
                QTest.keyClicks(target, text, delay=5)
            return {"ok": True, "method": "qt_keys", "error": ""}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc), "method": "qt_keys"}

    def type_selector(
        self,
        css: str = "",
        text: str = "",
        *,
        clear: bool = True,
        ref: str = "",
        frame_selector: str = "",
    ) -> dict[str, Any]:
        sel = resolve_target_selector(selector=css, ref=ref)
        if not sel:
            return {"ok": False, "error": "缺少 selector 或 ref"}
        if self._view is None:
            return {"ok": False, "error": "浏览器引擎不可用"}
        fr = _frame_resolve_js(frame_selector)
        wanted = str(text or "")
        method = "js"
        before = ""
        pre = self._read_selector_value(sel, frame_selector=frame_selector)
        if pre.get("ok"):
            before = str(pre.get("value") or "")

        script = _type_selector_js(
            frame_prelude=fr,
            selector_js=_css_escape_for_js_string(sel),
            text_js=_css_escape_for_js_string(wanted),
            clear=bool(clear),
        )
        result = self.run_js(script)

        def _matches(val: str) -> bool:
            return val == wanted or ((not clear) and val.endswith(wanted))

        after = ""
        hit_ok = None
        probe: dict[str, Any] = {}
        if isinstance(result, dict):
            after = str(result.get("valueAfter") or "")
            if "hit_ok" in result:
                hit_ok = bool(result.get("hit_ok"))
            raw_probe = result.get("probe")
            if isinstance(raw_probe, dict):
                probe = raw_probe

        matches = _matches(after) if isinstance(result, dict) and result.get("ok") else False

        # 站点异步回写：结算后再验
        self._settle_ms(280)
        settled = self._read_selector_value(sel, frame_selector=frame_selector)
        settled_val = str(settled.get("value") or "")
        if bool(settled.get("ok")) and _matches(settled_val):
            after = settled_val
            matches = True
        elif isinstance(result, dict) and not result.get("ok"):
            matches = False
            after = settled_val or after
        else:
            matches = bool(settled.get("ok")) and _matches(settled_val)
            after = settled_val or after

        if not probe:
            probe_raw = self.run_js(
                _probe_inputs_js(
                    frame_prelude=fr, selector_js=_css_escape_for_js_string(sel)
                )
            )
            if isinstance(probe_raw, dict) and probe_raw.get("ok"):
                probe = {
                    "placeholder": probe_raw.get("placeholder"),
                    "hitTarget": probe_raw.get("hitTarget"),
                    "activeElement": probe_raw.get("activeElement"),
                }
                if hit_ok is None:
                    hit_ok = bool(probe_raw.get("hitOk"))

        # 复验失败：Qt 真实按键（须 hit-test 通过且聚焦成功）
        if (
            not matches
            and isinstance(result, dict)
            and result.get("hit_ok") is not False
            and result.get("focusOk") is not False
        ):
            focus = self._focus_selector_for_keys(
                sel, clear=bool(clear), frame_selector=frame_selector
            )
            if focus.get("ok"):
                method = "qt_keys"
                keys = self._type_via_qt_keys(wanted, clear=bool(clear))
                if not keys.get("ok"):
                    out = _coerce_js_result(result, default_error="输入失败")
                    out["ok"] = False
                    out["selector"] = sel
                    out["wanted"] = wanted
                    out["value_before"] = before
                    out["value_after"] = after
                    out["value_matches"] = False
                    out["method"] = method
                    out["hit_ok"] = hit_ok if hit_ok is not None else False
                    if probe:
                        out["probe"] = probe
                    out["error"] = str(keys.get("error") or "Qt 按键注入失败")
                    if str(ref or "").strip():
                        out["ref"] = str(ref).strip()
                    if str(frame_selector or "").strip():
                        out["frame_selector"] = str(frame_selector).strip()
                    return out
                self.run_js(script)
                self._settle_ms(280)
                verify = self._read_selector_value(sel, frame_selector=frame_selector)
                after = str(verify.get("value") or "")
                matches = bool(verify.get("ok")) and _matches(after)
            elif isinstance(result, dict) and result.get("hit_ok") is False:
                matches = False

        out = _coerce_js_result(
            result if isinstance(result, dict) else {"ok": matches},
            default_error="输入失败",
        )
        out["ok"] = bool(matches)
        out["selector"] = sel
        out["wanted"] = wanted
        out["value_before"] = before
        out["value_after"] = after
        out["value_matches"] = matches
        out["method"] = method
        if hit_ok is not None:
            out["hit_ok"] = hit_ok
        elif isinstance(result, dict) and "hit_ok" in result:
            out["hit_ok"] = bool(result.get("hit_ok"))
        if probe:
            out["probe"] = probe
        if isinstance(result, dict):
            out["element_id"] = str(result.get("id") or "")
            out["element_name"] = str(result.get("name") or "")
            out["input_type"] = str(result.get("inputType") or "")
            out["tag"] = str(result.get("tag") or out.get("tag") or "")
            if result.get("hitTarget"):
                out["hitTarget"] = result.get("hitTarget")
            if result.get("overlays"):
                out["overlays"] = result.get("overlays")
        if not matches:
            out["error"] = (
                f"输入未生效（页面可能异步覆盖）：期望 {wanted!r}，结算后实际 {after!r}"
            )
        else:
            out["error"] = ""
        if str(ref or "").strip():
            out["ref"] = str(ref).strip()
        if str(frame_selector or "").strip():
            out["frame_selector"] = str(frame_selector).strip()
        return out

    def scroll_target(
        self,
        css: str = "",
        *,
        ref: str = "",
        delta_y: int = 0,
        to: str = "",
        frame_selector: str = "",
    ) -> dict[str, Any]:
        sel = resolve_target_selector(selector=css, ref=ref)
        to_mode = str(to or "").strip().lower()
        if to_mode not in {"", "top", "bottom", "into_view"}:
            to_mode = ""
        dy = int(delta_y or 0)
        if not sel and to_mode == "into_view":
            return {"ok": False, "error": "into_view 需要 selector 或 ref"}
        if not sel and not to_mode and dy == 0:
            return {"ok": False, "error": "缺少 delta_y 或 to"}
        if self._view is None:
            return {"ok": False, "error": "浏览器引擎不可用"}
        fr = _frame_resolve_js(frame_selector)
        sel_js = _css_escape_for_js_string(sel) if sel else None
        script = _scroll_js(
            frame_prelude=fr,
            selector_js=sel_js,
            delta_y=dy,
            to=to_mode,
        )
        result = self.run_js(script)
        out = _coerce_js_result(result, default_error="滚动失败")
        if sel:
            out["selector"] = sel
        if str(ref or "").strip():
            out["ref"] = str(ref).strip()
        if str(frame_selector or "").strip():
            out["frame_selector"] = str(frame_selector).strip()
        out["delta_y"] = dy
        if to_mode:
            out["to"] = to_mode
        return out

    def press_key_target(
        self,
        key: str = "",
        *,
        modifiers: Any = None,
        css: str = "",
        ref: str = "",
        frame_selector: str = "",
    ) -> dict[str, Any]:
        key_name = _normalize_key_name(key)
        if not key_name:
            return {"ok": False, "error": "缺少 key"}
        if self._view is None:
            return {"ok": False, "error": "浏览器引擎不可用"}
        sel = resolve_target_selector(selector=css, ref=ref)
        fr = _frame_resolve_js(frame_selector)
        sel_js = _css_escape_for_js_string(sel) if sel else None
        script = _key_event_js(
            frame_prelude=fr,
            selector_js=sel_js,
            key_js=_css_escape_for_js_string(key_name),
        )
        result = self.run_js(script)
        out = _coerce_js_result(result, default_error="按键失败")
        method = "js"
        if not out.get("ok") and sel:
            focus = self._focus_selector_for_keys(
                sel, clear=False, frame_selector=frame_selector
            )
            if not focus.get("ok"):
                out["error"] = str(focus.get("error") or out.get("error") or "聚焦失败")
                return out
        qt_key = _qt_key_for_name(key_name)
        if qt_key is not None:
            qt_result = self._press_key_via_qt(qt_key, modifiers=modifiers)
            method = "js+qt" if out.get("ok") else "qt"
            if qt_result.get("ok"):
                out["ok"] = True
                out["error"] = ""
            elif not out.get("ok"):
                out["error"] = str(
                    qt_result.get("error") or out.get("error") or "按键失败"
                )
        out["key"] = key_name
        out["method"] = method
        if sel:
            out["selector"] = sel
        if str(ref or "").strip():
            out["ref"] = str(ref).strip()
        if str(frame_selector or "").strip():
            out["frame_selector"] = str(frame_selector).strip()
        return out

    def _press_key_via_qt(self, qt_key: Any, *, modifiers: Any = None) -> dict[str, Any]:
        """经 Qt 向 WebEngine 视图注入真实按键。"""
        if self._view is None:
            return {"ok": False, "error": "浏览器引擎不可用", "method": "qt_keys"}
        try:
            from PyQt6.QtTest import QTest
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"QTest 不可用: {exc}", "method": "qt_keys"}
        try:
            self._view.setFocus(Qt.FocusReason.OtherFocusReason)
            target = self._view.focusProxy() or self._view
            target.setFocus(Qt.FocusReason.OtherFocusReason)
            mods = _parse_qt_modifiers(modifiers)
            QTest.keyClick(target, qt_key, mods)
            return {"ok": True, "method": "qt_keys", "error": ""}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc), "method": "qt_keys"}

    def select_option_target(
        self,
        css: str = "",
        *,
        ref: str = "",
        value: str = "",
        label: str = "",
        index: int | None = None,
        frame_selector: str = "",
    ) -> dict[str, Any]:
        sel = resolve_target_selector(selector=css, ref=ref)
        if not sel:
            return {"ok": False, "error": "缺少 selector 或 ref"}
        val_s = str(value or "").strip()
        lbl_s = str(label or "").strip()
        idx: int | None
        if index is not None and str(index).strip() != "":
            try:
                idx = int(index)
            except (TypeError, ValueError):
                return {"ok": False, "error": "index 须为整数"}
        else:
            idx = None
        if not val_s and not lbl_s and idx is None:
            return {"ok": False, "error": "缺少 value/label/index"}
        if self._view is None:
            return {"ok": False, "error": "浏览器引擎不可用"}
        fr = _frame_resolve_js(frame_selector)
        script = _select_option_js(
            frame_prelude=fr,
            selector_js=_css_escape_for_js_string(sel),
            value_js=_css_escape_for_js_string(val_s) if val_s else None,
            label_js=_css_escape_for_js_string(lbl_s) if lbl_s else None,
            index=idx,
        )
        result = self.run_js(script)
        out = _coerce_js_result(result, default_error="选择失败")
        out["selector"] = sel
        if str(ref or "").strip():
            out["ref"] = str(ref).strip()
        if str(frame_selector or "").strip():
            out["frame_selector"] = str(frame_selector).strip()
        return out

    def hover_target(
        self,
        css: str = "",
        *,
        ref: str = "",
        frame_selector: str = "",
    ) -> dict[str, Any]:
        sel = resolve_target_selector(selector=css, ref=ref)
        if not sel:
            return {"ok": False, "error": "缺少 selector 或 ref"}
        if self._view is None:
            return {"ok": False, "error": "浏览器引擎不可用"}
        fr = _frame_resolve_js(frame_selector)
        script = _hover_js(
            frame_prelude=fr,
            selector_js=_css_escape_for_js_string(sel),
        )
        result = self.run_js(script)
        out = _coerce_js_result(result, default_error="悬停失败")
        out["selector"] = sel
        if str(ref or "").strip():
            out["ref"] = str(ref).strip()
        if str(frame_selector or "").strip():
            out["frame_selector"] = str(frame_selector).strip()
        if out.get("ok") and out.get("hitMatches") is False:
            out["ok"] = False
            out["error"] = "elementFromPoint 未命中目标元素"
        return out

    def fill_selector(
        self,
        css: str = "",
        text: str = "",
        *,
        clear: bool = True,
        ref: str = "",
        frame_selector: str = "",
    ) -> dict[str, Any]:
        sel = resolve_target_selector(selector=css, ref=ref)
        if not sel:
            return {"ok": False, "error": "缺少 selector 或 ref"}
        if self._view is None:
            return {"ok": False, "error": "浏览器引擎不可用"}
        wanted = str(text or "")
        fr = _frame_resolve_js(frame_selector)
        before = ""
        pre = self._read_selector_value(sel, frame_selector=frame_selector)
        if pre.get("ok"):
            before = str(pre.get("value") or "")

        script = _fill_selector_js(
            frame_prelude=fr,
            selector_js=_css_escape_for_js_string(sel),
            text_js=_css_escape_for_js_string(wanted),
            clear=bool(clear),
        )
        result = self.run_js(script)

        def _matches(val: str) -> bool:
            return val == wanted or ((not clear) and val.endswith(wanted))

        after = ""
        if isinstance(result, dict):
            after = str(result.get("valueAfter") or "")
        matches = _matches(after) if isinstance(result, dict) else False

        self._settle_ms(200)
        settled = self._read_selector_value(sel, frame_selector=frame_selector)
        settled_val = str(settled.get("value") or "")
        if bool(settled.get("ok")) and _matches(settled_val):
            after = settled_val
            matches = True
        elif not matches:
            after = settled_val or after

        if not matches:
            focus = self._focus_selector_for_keys(
                sel, clear=bool(clear), frame_selector=frame_selector
            )
            if focus.get("ok"):
                self._type_via_qt_keys(wanted, clear=bool(clear))
                self._settle_ms(200)
                verify = self._read_selector_value(sel, frame_selector=frame_selector)
                after = str(verify.get("value") or "")
                matches = bool(verify.get("ok")) and _matches(after)

        out = _coerce_js_result(
            result if isinstance(result, dict) else {"ok": matches},
            default_error="填充失败",
        )
        out["ok"] = bool(matches)
        out["selector"] = sel
        out["wanted"] = wanted
        out["value_before"] = before
        out["value_after"] = after
        out["value_matches"] = matches
        if not matches:
            out["error"] = (
                f"填充未生效：期望 {wanted!r}，结算后实际 {after!r}"
            )
        else:
            out["error"] = ""
        if str(ref or "").strip():
            out["ref"] = str(ref).strip()
        if str(frame_selector or "").strip():
            out["frame_selector"] = str(frame_selector).strip()
        return out

    def navigate_history(
        self,
        action: str = "back",
        *,
        wait: bool = True,
        timeout_ms: int = DEFAULT_LOAD_TIMEOUT_MS,
    ) -> dict[str, Any]:
        if self._view is None:
            return {"ok": False, "error": "浏览器引擎不可用"}
        act = str(action or "back").strip().lower() or "back"
        if act not in {"back", "forward", "reload"}:
            return {"ok": False, "error": f"未知 action: {action}"}
        if act == "back":
            self._view.back()
        elif act == "forward":
            self._view.forward()
        else:
            self._on_reload()
        loaded = True
        if wait:
            loaded = self.wait_loaded(timeout_ms=timeout_ms)
        ok = bool(loaded and self._load_ok is not False) if wait else True
        return {
            "ok": ok,
            "action": act,
            "url": self.current_url(),
            "error": "" if ok else f"历史导航超时（>{int(timeout_ms)}ms）",
        }

    def wait_selector(
        self,
        css: str = "",
        *,
        ref: str = "",
        state: str = "visible",
        text: str = "",
        timeout_ms: int = 10_000,
        interval_ms: int = 200,
        frame_selector: str = "",
    ) -> dict[str, Any]:
        """等待元素状态或页面文本。

        state:
          - ``visible``（默认）：存在、有布局盒、非 hidden，且中心点可命中
          - ``hidden``：不存在或不可见
          - ``text``：页面正文包含 ``text``（可不传 selector）
        """
        if self._view is None:
            return {"ok": False, "error": "浏览器引擎不可用"}
        st = str(state or "visible").strip().lower() or "visible"
        if st not in {"visible", "hidden", "text"}:
            st = "visible"
        needle = str(text or "").strip()
        sel = resolve_target_selector(selector=css, ref=ref)
        if st == "text":
            if not needle:
                return {"ok": False, "error": "state=text 时需要 text 参数"}
        elif not sel:
            return {"ok": False, "error": "缺少 selector 或 ref"}

        fr = _frame_resolve_js(frame_selector)
        deadline = time.monotonic() + max(0.1, int(timeout_ms) / 1000.0)
        while time.monotonic() < deadline:
            if self._shutting_down:
                return {
                    "ok": False,
                    "error": "浏览器已关闭",
                    "state": st,
                    "selector": sel or "",
                    "url": self.current_url(),
                }
            if st == "text":
                page_text = self.run_js(
                    "(function(){%s try{return (doc.body && doc.body.innerText) || "
                    "doc.documentElement.innerText || '';}catch(e){return '';}})()"
                    % fr,
                    timeout_ms=min(DEFAULT_JS_TIMEOUT_MS, 2000),
                )
                if isinstance(page_text, dict) and page_text.get("ok") is False:
                    return {
                        "ok": False,
                        "error": str(page_text.get("error") or "等待失败"),
                        "state": st,
                        "selector": sel or "",
                        "url": self.current_url(),
                        "frame_selector": str(frame_selector or ""),
                    }
                if needle in str(page_text or ""):
                    out = {
                        "ok": True,
                        "state": st,
                        "text": needle,
                        "selector": sel or "",
                        "url": self.current_url(),
                    }
                    if str(frame_selector or "").strip():
                        out["frame_selector"] = str(frame_selector).strip()
                    return out
            elif st == "hidden":
                script = (
                    "(function(){%s var s=%s;var el=doc.querySelector(s);"
                    "if(!el)return true;"
                    "try{var st=(win.getComputedStyle||window.getComputedStyle)(el);"
                    "return !st||st.display==='none'||st.visibility==='hidden'"
                    "||st.opacity==='0';}catch(e){return false;}})()"
                    % (fr, _css_escape_for_js_string(sel or ""))
                )
                result = self.run_js(
                    script, timeout_ms=min(DEFAULT_JS_TIMEOUT_MS, 2000)
                )
                if isinstance(result, dict) and result.get("ok") is False:
                    return {
                        "ok": False,
                        "error": str(result.get("error") or "等待失败"),
                        "state": st,
                        "selector": sel or "",
                        "url": self.current_url(),
                        "frame_selector": str(frame_selector or ""),
                    }
                if result is True:
                    out = {
                        "ok": True,
                        "state": st,
                        "selector": sel or "",
                        "url": self.current_url(),
                    }
                    if str(frame_selector or "").strip():
                        out["frame_selector"] = str(frame_selector).strip()
                    return out
            else:  # visible
                script = _visible_wait_js(
                    frame_prelude=fr,
                    selector_js=_css_escape_for_js_string(sel or ""),
                )
                result = self.run_js(
                    script, timeout_ms=min(DEFAULT_JS_TIMEOUT_MS, 2000)
                )
                if isinstance(result, dict) and result.get("ok") is False:
                    return {
                        "ok": False,
                        "error": str(result.get("error") or "等待失败"),
                        "state": st,
                        "selector": sel or "",
                        "url": self.current_url(),
                        "frame_selector": str(frame_selector or ""),
                    }
                if result:
                    out = {
                        "ok": True,
                        "state": st,
                        "selector": sel or "",
                        "url": self.current_url(),
                    }
                    if str(frame_selector or "").strip():
                        out["frame_selector"] = str(frame_selector).strip()
                    return out
            if not self._settle_ms(max(50, int(interval_ms))):
                time.sleep(max(0.05, int(interval_ms) / 1000.0))

        label = {
            "visible": f"等待选择器出现超时（>{int(timeout_ms)}ms）",
            "hidden": f"等待元素隐藏超时（>{int(timeout_ms)}ms）",
            "text": f"等待页面文本超时（>{int(timeout_ms)}ms）",
        }.get(st, f"等待超时（>{int(timeout_ms)}ms）")
        out = {
            "ok": False,
            "error": label,
            "state": st,
            "selector": sel or "",
            "text": needle if st == "text" else "",
            "url": self.current_url(),
        }
        if str(frame_selector or "").strip():
            out["frame_selector"] = str(frame_selector).strip()
        return out

    def eval_js(
        self,
        expression: str,
        *,
        timeout_ms: int = DEFAULT_EVAL_TIMEOUT_MS,
        max_chars: int = DEFAULT_EVAL_MAX_CHARS,
    ) -> dict[str, Any]:
        """Evaluate a JS expression; return JSON-serializable value."""
        rejected = eval_expression_rejected(expression)
        if rejected:
            return {"ok": False, "error": rejected, "value": None}
        if self._view is None:
            return {"ok": False, "error": "浏览器引擎不可用", "value": None}
        expr = str(expression).strip()
        # Wrap bare expressions in IIFE returning the value.
        script = (
            "(function(){try{return (function(){return (%s);})();}"
            "catch(e){return {__tm_eval_error:String(e&&e.message||e)};}})()"
            % expr
        )
        raw = self.run_js(script, timeout_ms=max(100, int(timeout_ms)))
        if raw is None:
            return {
                "ok": False,
                "error": f"eval 超时（>{int(timeout_ms)}ms）",
                "value": None,
            }
        if isinstance(raw, dict) and "__tm_eval_error" in raw:
            return {
                "ok": False,
                "error": f"JS 错误：{raw.get('__tm_eval_error')}",
                "value": None,
            }
        try:
            serialized = json.dumps(raw, ensure_ascii=False, default=str)
        except (TypeError, ValueError) as exc:
            return {
                "ok": False,
                "error": f"结果不可 JSON 序列化：{exc}",
                "value": None,
            }
        limit = max(200, min(int(max_chars or DEFAULT_EVAL_MAX_CHARS), 24_000))
        truncated = False
        if len(serialized) > limit:
            truncated = True
            serialized = serialized[:limit] + "…"
            try:
                value: Any = json.loads(serialized.rstrip("…"))
            except Exception:
                value = serialized
        else:
            value = raw
        return {
            "ok": True,
            "value": value,
            "chars": len(serialized),
            "truncated": truncated,
            "error": "",
            "text": serialized if not isinstance(value, str) else str(value),
        }

    def _cookie_store(self):
        if self._view is None:
            return None
        try:
            page = self._view.page()
            if page is None:
                return None
            profile = page.profile()
            if profile is None:
                return None
            return profile.cookieStore()
        except Exception:
            return None

    @staticmethod
    def _cookie_to_dict(cookie: Any) -> dict[str, Any]:
        def _b(val: Any) -> str:
            if val is None:
                return ""
            if isinstance(val, (bytes, bytearray, memoryview)):
                try:
                    return bytes(val).decode("utf-8", errors="replace")
                except Exception:
                    return str(val)
            text = str(val)
            if text.startswith("b'") or text.startswith('b"'):
                return text
            return text

        name = _b(cookie.name() if callable(getattr(cookie, "name", None)) else "")
        value = _b(cookie.value() if callable(getattr(cookie, "value", None)) else "")
        domain = str(cookie.domain() if callable(getattr(cookie, "domain", None)) else "")
        path = str(cookie.path() if callable(getattr(cookie, "path", None)) else "/")
        secure = bool(cookie.isSecure()) if callable(getattr(cookie, "isSecure", None)) else False
        http_only = (
            bool(cookie.isHttpOnly())
            if callable(getattr(cookie, "isHttpOnly", None))
            else False
        )
        exp = ""
        try:
            dt = cookie.expirationDate()
            if dt is not None and hasattr(dt, "isValid") and dt.isValid():
                exp = str(dt.toString(Qt.DateFormat.ISODate))
        except Exception:
            exp = ""
        return {
            "name": name,
            "value": value,
            "domain": domain,
            "path": path or "/",
            "secure": secure,
            "httpOnly": http_only,
            "expirationDate": exp,
        }

    def export_cookies(
        self,
        save_path: str,
        *,
        domain_filter: str = "",
    ) -> dict[str, Any]:
        """Dump cookies from QWebEngineProfile cookie store to JSON."""
        path = str(save_path or "").strip()
        if not path:
            return {"ok": False, "error": "缺少保存路径", "path": "", "cookies": []}
        if self._view is None:
            return {
                "ok": False,
                "error": "浏览器引擎不可用",
                "path": "",
                "cookies": [],
            }
        if QNetworkCookie is None:
            return {
                "ok": False,
                "error": "QNetworkCookie 不可用",
                "path": "",
                "cookies": [],
            }
        store = self._cookie_store()
        if store is None:
            return {
                "ok": False,
                "error": "Cookie Store 不可用",
                "path": "",
                "cookies": [],
            }

        collected: list[Any] = []
        seen: set[tuple[str, str, str]] = set()

        def _on_added(cookie: Any) -> None:
            try:
                copy = QNetworkCookie(cookie)
            except Exception:
                copy = cookie
            key = (
                str(bytes(copy.name()).decode("utf-8", errors="replace")),
                str(copy.domain()),
                str(copy.path()),
            )
            if key in seen:
                return
            seen.add(key)
            collected.append(copy)

        try:
            store.cookieAdded.connect(_on_added)
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "error": f"无法监听 cookieAdded：{exc}",
                "path": "",
                "cookies": [],
            }
        try:
            store.loadAllCookies()
        except Exception as exc:  # noqa: BLE001
            try:
                store.cookieAdded.disconnect(_on_added)
            except (TypeError, RuntimeError):
                pass
            return {
                "ok": False,
                "error": f"loadAllCookies 失败：{exc}",
                "path": "",
                "cookies": [],
            }
        # 早退：cookie 计数稳定若干 tick 即结束，避免固定长 settle
        deadline = time.monotonic() + max(0.1, DEFAULT_COOKIE_COLLECT_MS / 1000.0)
        last_n = -1
        stable = 0
        while time.monotonic() < deadline:
            n = len(collected)
            if n == last_n:
                stable += 1
                if stable >= DEFAULT_COOKIE_STABLE_TICKS and n > 0:
                    break
            else:
                stable = 0
                last_n = n
            if not self._settle_ms(DEFAULT_COOKIE_POLL_MS):
                time.sleep(DEFAULT_COOKIE_POLL_MS / 1000.0)
        try:
            store.cookieAdded.disconnect(_on_added)
        except (TypeError, RuntimeError):
            pass

        filt = str(domain_filter or "").strip().lower()
        if not filt:
            try:
                host = (urlparse(self.current_url()).hostname or "").lower()
                filt = host
            except Exception:
                filt = ""

        cookie_dicts: list[dict[str, Any]] = []
        for c in collected:
            item = self._cookie_to_dict(c)
            dom = str(item.get("domain") or "").lower().lstrip(".")
            if filt:
                f = filt.lstrip(".")
                if not (dom == f or dom.endswith("." + f) or f.endswith("." + dom) or f in dom or dom in f):
                    continue
            cookie_dicts.append(item)

        payload = {
            "url": self.current_url(),
            "exported_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "domain_filter": filt,
            "cookies": cookie_dicts,
        }
        try:
            from pathlib import Path as _Path

            _Path(path).parent.mkdir(parents=True, exist_ok=True)
            _Path(path).write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError as exc:
            return {
                "ok": False,
                "error": f"写入 Cookie JSON 失败：{exc}",
                "path": "",
                "cookies": cookie_dicts,
            }
        return {
            "ok": True,
            "path": path,
            "url": self.current_url(),
            "count": len(cookie_dicts),
            "cookies": cookie_dicts,
            "error": "",
            "text": f"已导出 {len(cookie_dicts)} 条 Cookie → `{path}`",
        }

    def import_cookies(
        self,
        source: str | list | dict,
        *,
        reload: bool = True,
    ) -> dict[str, Any]:
        """Load cookies from JSON path/list/dict into the profile store."""
        if self._view is None:
            return {"ok": False, "error": "浏览器引擎不可用", "count": 0}
        if QNetworkCookie is None:
            return {"ok": False, "error": "QNetworkCookie 不可用", "count": 0}
        store = self._cookie_store()
        if store is None:
            return {"ok": False, "error": "Cookie Store 不可用", "count": 0}

        items: list[dict[str, Any]] = []
        if isinstance(source, list):
            items = [x for x in source if isinstance(x, dict)]
        elif isinstance(source, dict):
            raw = source.get("cookies")
            if isinstance(raw, list):
                items = [x for x in raw if isinstance(x, dict)]
            elif source.get("name"):
                items = [source]
        else:
            path = str(source or "").strip()
            if not path:
                return {"ok": False, "error": "缺少 Cookie JSON 路径", "count": 0}
            try:
                from pathlib import Path as _Path

                data = json.loads(_Path(path).read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                return {"ok": False, "error": f"读取 Cookie JSON 失败：{exc}", "count": 0}
            if isinstance(data, list):
                items = [x for x in data if isinstance(x, dict)]
            elif isinstance(data, dict):
                raw = data.get("cookies")
                if isinstance(raw, list):
                    items = [x for x in raw if isinstance(x, dict)]
                else:
                    return {"ok": False, "error": "JSON 中无 cookies 数组", "count": 0}
            else:
                return {"ok": False, "error": "Cookie JSON 格式无效", "count": 0}

        set_count = 0
        for item in items:
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            try:
                cookie = QNetworkCookie(
                    name.encode("utf-8"),
                    str(item.get("value") or "").encode("utf-8"),
                )
                domain = str(item.get("domain") or "").strip()
                if domain:
                    cookie.setDomain(domain)
                path_v = str(item.get("path") or "/").strip() or "/"
                cookie.setPath(path_v)
                if item.get("secure"):
                    cookie.setSecure(True)
                if item.get("httpOnly") or item.get("httponly"):
                    cookie.setHttpOnly(True)
                exp = str(item.get("expirationDate") or item.get("expires") or "").strip()
                if exp:
                    dt = QDateTime.fromString(exp, Qt.DateFormat.ISODate)
                    if not dt.isValid():
                        dt = QDateTime.fromString(exp, Qt.DateFormat.ISODateWithMs)
                    if dt.isValid():
                        cookie.setExpirationDate(dt)
                origin = QUrl(self.current_url() or "")
                if domain and not origin.host():
                    origin = QUrl(f"https://{domain.lstrip('.')}/")
                store.setCookie(cookie, origin)
                set_count += 1
            except Exception:
                continue

        self._settle_ms(300)
        if reload and self.current_url() and not self.current_url().startswith("about:"):
            try:
                self._view.reload()
                self.wait_loaded(timeout_ms=15_000)
            except Exception:
                pass
        return {
            "ok": True,
            "count": set_count,
            "url": self.current_url(),
            "error": "",
            "text": f"已导入 {set_count} 条 Cookie",
        }

    def _open_start(self, start_url: str) -> None:
        if self._view is None:
            return
        url = str(start_url or "").strip() or _DEFAULT_START_URL
        if url in {"about:blank", "about:home", ""}:
            self._show_home()
            return
        normalized = normalize_http_url(url)
        if normalized:
            self._view.load(QUrl(normalized))
        else:
            self._show_home()

    def _show_home(self) -> None:
        if self._view is None:
            return
        self._view.setHtml(_home_html(), QUrl("about:blank"))
        if self._url is not None:
            self._url.clear()

    def _on_reload(self) -> None:
        if self._view is None:
            return
        current = self._view.url().toString()
        if not current or current in {"about:blank", "about:blank/"}:
            self._show_home()
            return
        self._view.reload()

    def _navigate(self) -> None:
        if self._view is None or self._url is None:
            return
        text = str(self._url.text() or "").strip()
        if not text:
            self._show_home()
            return
        result = self.navigate(text, wait=False)
        if not result.get("ok"):
            self._show_home()

    def _on_url_changed(self, url: QUrl) -> None:
        if self._url is None:
            return
        text = url.toString()
        if text in {"about:blank", "about:blank/"}:
            if not self._url.hasFocus():
                self._url.clear()
            return
        self._url.setText(text)

    def shutdown(self) -> None:
        """关闭页签 / 退出前安全拆卸 WebEngine。"""
        self._shutting_down = True
        self._wait_gen += 1
        self._busy = False
        try:
            if self._wait_loop.isRunning():
                self._wait_loop.quit()
        except RuntimeError:
            pass
        try:
            self._wait_timer.stop()
        except RuntimeError:
            pass

        for btn in (self._btn_back, self._btn_fwd, self._btn_reload):
            if btn is None:
                continue
            try:
                btn.setEnabled(False)
            except RuntimeError:
                pass
            try:
                btn.clicked.disconnect()
            except (TypeError, RuntimeError):
                pass
        if self._url is not None:
            try:
                self._url.setEnabled(False)
                self._url.returnPressed.disconnect(self._navigate)
            except (TypeError, RuntimeError):
                pass

        view = self._view
        self._view = None
        profile = self._profile
        self._profile = None
        if view is None:
            return
        for sig, slot in (
            (view.urlChanged, self._on_url_changed),
            (view.loadStarted, self._on_load_started),
            (view.loadFinished, self._on_load_finished),
        ):
            try:
                sig.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
        try:
            view.stop()
        except Exception:
            pass
        try:
            view.setUrl(QUrl("about:blank"))
        except Exception:
            pass
        try:
            page = view.page()
            if page is not None:
                view.setPage(None)
                page.deleteLater()
        except Exception:
            pass
        if profile is not None:
            try:
                profile.clearHttpCache()
            except Exception:
                pass
            try:
                store = profile.cookieStore()
                if store is not None:
                    store.deleteAllCookies()
            except Exception:
                pass
            try:
                profile.clearAllVisitedLinks()
            except Exception:
                pass
            try:
                profile.deleteLater()
            except Exception:
                pass
        view.deleteLater()

    def apply_theme(self) -> None:
        fg = text_primary()
        muted = text_muted()
        self.setStyleSheet(
            f"""
            QLabel#TestMgmtWebBrowserMissing {{
                color: {muted};
                font-size: 13px;
            }}
            QLineEdit#TestMgmtBrowserUrl {{
                color: {fg};
                background: rgba(127,127,127,0.12);
                border: none;
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 12px;
            }}
            QPushButton {{
                color: {fg};
                background: rgba(127,127,127,0.12);
                border: none;
                border-radius: 6px;
            }}
            QPushButton:hover {{
                background: rgba(127,127,127,0.22);
            }}
            """
        )

"""
member_home_post.py — post to the whole church, right from Home.

Kevin, 2026-12-08: "develop the look for people that have permission to post
to the entire church ... where they can create a post right from home tab
along with how the stories are made currently so that it's easier for them
... make sure it look good".

Before this, someone who may post to the whole church had two things on
Home: a card that only made a moment, and, under This week, the box every
member has ("Share a praise or a prayer"), which opens the members' form and
sends a whole-church post to a pastor to approve. Their own form
(/my/news/write) was on News.

THE BOX (box), under the greeting, for someone church_news.can_post lets post
to the whole church (the pastors and the people the office picked): their
face and "Post to your church…", then Photo, Event and Moment (the
moments' composer, member_moments). It takes the place of the moment's card
and of the members' box; the sheet keeps a way to the members' form (a group,
a prayer request). Everyone else's Home is as it was, a group's leader
included: they post to their groups.

THE SHEET (sheet) opens over Home, so nobody leaves it: the words, up to
four photos with their pictures, one event from the church's calendar with a
Sign me up button, and Options (pin it for a week, comments, now or Sunday at
7 AM). Headline, sermon, link and a phone alert stay on the full form, which
takes the words along (a file can't come). Back closes it; the words stay until they're posted.

It posts by fetch to the full form's own route (POST /my/news/write, with
Accept: application/json: member_portal_write), so who may post is asked again
there, photos are checked first, and nothing here saves anything. Refused, the
sheet says why with the words and photos still in it. Posted, Home reloads
with "It's up" (flash). Without script the box and its buttons are links to
/my/news/write and /my/moment/new.

THE SWITCH: CHURCH_HOME_POST off | owner | on, on when unset or blank (every
church since 2026-12-08, Kevin: "push for everyone"; owner, the platform
owner's church, earlier that evening). owner or off rolls it back.

CSS joins the Lumen sheet (member_lumen_ui.templates), every rule under .lm
or one of this file's own lm-hp / lm-hs classes; the look's tokens only, so
Light and Dark both draw it. No I/O but the switch's kept answer.
"""
from __future__ import annotations

import os
import re
from datetime import datetime
from html import escape
from typing import Any, Dict, List, Optional

from fastapi import Request

EVENTS_MOST = 8
UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def mode() -> str:
    m = (os.environ.get("CHURCH_HOME_POST") or "on").strip().lower() or "on"
    return m if m in ("off", "owner", "on") else "off"


def church_open(biz: Optional[Dict[str, Any]]) -> bool:
    m = mode()
    if m == "on":
        return True
    if m == "owner":
        import member_asks
        return member_asks.platform_church((biz or {}).get("id"))
    return False


def shows(biz: Dict[str, Any], rights: str) -> bool:
    """`rights` is member_moments.home_rights: only 'church' gets the box,
    and only then is the switch asked."""
    return rights == "church" and church_open(biz)


def _e(v: Any) -> str:
    return escape(str(v if v is not None else ""), quote=True)


def _ic(name: str, size: int = 22) -> str:
    import member_lumen_ui as lm
    return lm.ic(name, size)


SLIDERS = ('<svg class="lm-ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" '
           'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">'
           '<path d="M4 8h9M19 8h1M4 16h1M11 16h9"/><circle cx="16" cy="8" r="2.6"/><circle cx="8" cy="16" r="2.6"/></svg>')


def flash(request: Request, church: str) -> str:
    """Home's line after a post from the sheet; See it opens the post."""
    done = str(request.query_params.get("done") or "")
    if done == "church_post_later":
        return ('<p class="mp-ok mp-flash" role="status">Scheduled. It goes up Sunday at 7:00 AM. '
                '<a class="lm-hpsee" href="/my/news">News</a></p>')
    if done != "church_post":
        return ""
    pid = str(request.query_params.get("p") or "")
    see = f' <a class="lm-hpsee" href="/my/news/{pid}">See it</a>' if UUID.match(pid) else ""
    return f'<p class="mp-ok mp-flash" role="status">It\'s up. Everyone at {_e(church)} can see it.{see}</p>'


def box(face: str, *, events: bool) -> str:
    """Under the greeting. `face` is trusted markup; Event only with one to add."""
    acts = [f'<a href="/my/news/write" data-hs="photo">{_ic("image", 20)}<span>Photo</span></a>']
    if events:
        acts.append(f'<a href="/my/news/write" data-hs="event">{_ic("calendar", 20)}<span>Event</span></a>')
    acts.append(f'<a href="/my/moment/new">{_ic("camera", 20)}<span>Moment</span></a>')
    return (f'<section class="lm-hp" aria-label="Post to your church">'
            f'<a class="lm-hpgo" href="/my/news/write" data-hs="words"><span class="lm-hpav" aria-hidden="true">{face}</span>'
            f'<span class="lm-hpin" id="lm-hpin">Post to your church…</span></a>'
            f'<div class="lm-hpas">{"".join(acts)}</div></section>')


def events_for(occasions: Optional[List[Dict[str, Any]]], now: datetime) -> List[Dict[str, Any]]:
    """The events a post can carry: one a title, its next date, soonest first
    (Connect's own list); never a sample."""
    import member_app_samples as samples
    import member_lumen_connect as lc
    real = [o for o in occasions or [] if o.get("entry_id") and not samples.is_sample(o)]
    return [{"id": str(o["entry_id"]), "title": o.get("title") or "Event", "day": d, "when": lc._event_when(d, t, now),
             "own": bool(o.get("signup"))} for d, t, o in lc.next_events(real, now, EVENTS_MOST)]


def _toggle(name: str, title: str, sub: str, on: bool = False) -> str:
    return (f'<label class="lm-hsopt"><span><b>{_e(title)}</b><small>{_e(sub)}</small></span>'
            f'<input type="checkbox" name="{name}" value="1" role="switch"{" checked" if on else ""}>'
            f'<i class="lm-hstg" aria-hidden="true"></i></label>')


def _seg(name: str, title: str, choices) -> str:
    opts = "".join(f'<label><input type="radio" name="{name}" value="{v}"{" checked" if i == 0 else ""}><span>{_e(label)}</span></label>'
                   for i, (v, label) in enumerate(choices))
    return (f'<div class="lm-hssegr"><b id="lm-hs-{name}">{_e(title)}</b>'
            f'<div class="lm-hsseg" role="radiogroup" aria-labelledby="lm-hs-{name}">{opts}</div></div>')


def sheet(me: Dict[str, Any], face: str, *, church: str, events: List[Dict[str, Any]]) -> str:
    """The writing sheet and its script, hidden until the box opens it."""
    import church_news as cn
    import member_portal_write as mpw
    rows = "".join(
        f'<button class="lm-hsevr" type="button" data-id="{_e(e["id"])}" data-t="{_e(e["title"])}" data-w="{_e(e["when"])}"'
        f'{" data-own" if e["own"] else ""}><span class="lm-hslf" aria-hidden="true"><small>{e["day"]:%b}</small><b>{e["day"].day}</b></span>'
        f'<span class="lm-hsevt"><b>{_e(e["title"])}</b><small>{_e(e["when"])}</small></span></button>' for e in events)
    ev_btn = (f'<button type="button" data-p="event" aria-expanded="false" aria-controls="lm-hs-event">{_ic("calendar", 20)}'
              f'<span>Event</span></button>') if events else ""
    ev = (f'<div class="lm-hspan" id="lm-hs-event" hidden><p class="lm-hsl">Choose an event</p>{rows}</div>') if events else ""
    picked = (f'<div class="lm-hsev" id="lm-hs-ev" hidden><div class="lm-hsevp"><span class="lm-hslf" aria-hidden="true"></span>'
              f'<span class="lm-hsevt"><b></b><small></small></span><button class="lm-hsrm" type="button" aria-label="Take the event off">'
              f'{_ic("x", 18)}</button></div><input type="hidden" name="event" value="">'
              f'{_toggle("signup", "Sign me up button", "People say yes right from the post", True)}</div>') if events else ""
    options = (_toggle("pin", "Pin it to the top", "Stays first on News and Home for a week")
               + _seg("comments", "Comments", (("on", "On"), ("prayers", "Prayers only"), ("off", "Off")))
               + _seg("when", "When", (("now", "Now"), ("sunday", "Sunday, 7 AM"))))
    return (f'<div class="lm-hs" id="lm-hs" role="dialog" aria-modal="true" aria-labelledby="lm-hs-h" hidden>'
            f'<form class="lm-hsf" id="lm-hsf" method="post" action="/my/news/write" enctype="multipart/form-data" novalidate>'
            f'<input type="hidden" name="to" value="all">'
            f'<header class="lm-hshd"><button class="lm-hsx" type="button">Cancel</button><h2 id="lm-hs-h">New post</h2>'
            f'<button class="lm-hsgo" type="submit" disabled>Post</button></header><div class="lm-hsb">'
            f'<div class="lm-hsme"><span class="lm-hpav" aria-hidden="true">{face}</span><span><b>{_e(me.get("name") or "You")}</b>'
            f'<small>{_ic("users", 14)}Everyone at {_e(church)}</small></span></div>'
            f'<p class="mp-err lm-hserr" id="lm-hserr" role="alert" hidden></p>'
            f'<textarea name="body" rows="4" maxlength="{cn.BODY_MAX}" aria-label="Your post" '
            f'placeholder="What would you like to tell your church?"></textarea>'
            f'<div class="lm-hsph" id="lm-hs-ph" hidden></div>{picked}'
            f'<div class="lm-hsbar"><label class="lm-hsadd"><input type="file" id="lm-hs-file" accept="image/jpeg,image/png,image/webp" '
            f'multiple>{_ic("image", 20)}<span>Photo</span></label>{ev_btn}'
            f'<button type="button" data-p="options" aria-expanded="false" aria-controls="lm-hs-options">{SLIDERS}<span>Options</span></button></div>'
            f'<p class="lm-hsnote" id="lm-hsnote" hidden>{_ic("shield", 15)}<span>Photos are checked before anyone sees them.</span></p>'
            f'{ev}<div class="lm-hspan" id="lm-hs-options" hidden>{options}</div>'
            f'<nav class="lm-hslinks" aria-label="Other ways to post"><a href="/my/news/write" data-carry><span><b>Add a headline, sermon, link or phone alert</b>'
            f'<small>Opens the full form with your words. Add photos there.</small></span>{_ic("chevron", 18)}</a>'
            f'<a href="/my/post"><span><b>Post in a group, or ask for prayer</b><small>Not to the whole church</small></span>'
            f'{_ic("chevron", 18)}</a></nav></div></form></div>'
            + JS.replace("%MOST%", str(mpw.PHOTOS_MAX)))


JS = r"""<script>(function(){
var d=document,v=d.getElementById('lm-hs'),f=d.getElementById('lm-hsf'),box=d.querySelector('.lm-hp');
if(!v||!f||!box||!window.fetch||!window.FormData||!window.URL)return;
d.body.appendChild(v);
var t=f.querySelector('textarea'),go=f.querySelector('.lm-hsgo'),err=d.getElementById('lm-hserr'),file=d.getElementById('lm-hs-file'),
 ph=d.getElementById('lm-hs-ph'),note=d.getElementById('lm-hsnote'),ev=d.getElementById('lm-hs-ev'),say=d.getElementById('lm-hpin'),
 hint=say.textContent,pics=[],busy=false,lost=false,pushed=false,from=null,then=null,MOST=%MOST%;
function words(){return (t.value||'').trim();}
function when(){var w=f.querySelector('input[name=when]:checked');return w?w.value:'now';}
function label(){go.textContent=busy?'Posting…':when()==='sunday'?'Schedule':'Post';go.disabled=busy||!words();}
function grow(){var m=pics.length||(ev&&!ev.hidden)?0:104;t.style.minHeight=m+'px';t.style.height='0';t.style.height=Math.max(t.scrollHeight,m)+'px';}
function tell(m){err.textContent=m||'';err.hidden=!m;if(m)err.scrollIntoView({block:'nearest'});}
function panel(k,on){[].forEach.call(f.querySelectorAll('.lm-hsbar button[data-p]'),function(b){
 var p=d.getElementById('lm-hs-'+b.getAttribute('data-p')),o=b.getAttribute('data-p')===k&&on;
 b.setAttribute('aria-expanded',o?'true':'false');if(p)p.hidden=!o;});}
function open(kind,el){from=el;v.hidden=false;d.body.classList.add('lm-hson');
 try{history.pushState({lmhs:1},'');pushed=true;}catch(e){pushed=false;}
 panel('event',kind==='event'&&!(ev&&!ev.hidden));label();grow();
 if(kind==='photo'){file.click();}
 if(kind==='event'){f.querySelector('.lm-hsx').focus();}else{t.focus();}}
function shut(){v.hidden=true;d.body.classList.remove('lm-hson');var w=words().replace(/\s+/g,' ');
 say.textContent=w||hint;say.classList.toggle('has',!!w);if(from){try{from.focus({preventScroll:true});}catch(e){}}}
function close(){if(busy)return;if(pushed){pushed=false;history.back();return;}shut();}
window.addEventListener('popstate',function(){if(v.hidden)return;pushed=false;shut();if(then){var g=then;then=null;g();}});
window.addEventListener('pageshow',function(e){if(e.persisted&&!v.hidden){pushed=false;busy=false;label();shut();}});
function away(u){if(pushed){pushed=false;location.replace(u);}else{location.href=u;}}
box.addEventListener('click',function(e){var a=e.target.closest('a[data-hs]');
 if(!a||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||e.button)return;e.preventDefault();open(a.getAttribute('data-hs'),a);});
f.querySelector('.lm-hsx').addEventListener('click',close);
v.addEventListener('mousedown',function(e){if(e.target===v)close();});
t.addEventListener('input',function(){grow();label();if(!lost)tell('');});
f.addEventListener('change',label);
f.querySelector('.lm-hsbar').addEventListener('click',function(e){var b=e.target.closest('button[data-p]');
 if(b)panel(b.getAttribute('data-p'),b.getAttribute('aria-expanded')!=='true');});
function draw(){ph.textContent='';pics.forEach(function(p,i){var s=d.createElement('span'),im=d.createElement('img'),b=d.createElement('button');
  im.src=p.url;im.alt='Photo '+(i+1);b.type='button';b.setAttribute('aria-label','Take photo '+(i+1)+' off');
  b.innerHTML='<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>';
  b.addEventListener('click',function(){URL.revokeObjectURL(p.url);pics.splice(pics.indexOf(p),1);tell('');draw();t.focus();});
  s.appendChild(im);s.appendChild(b);ph.appendChild(s);});
 ph.hidden=!pics.length;note.hidden=!pics.length;ph.className='lm-hsph n'+pics.length;grow();label();}
file.addEventListener('change',function(){var m='';[].forEach.call(file.files||[],function(x){
  if(!/^image\/(jpeg|png|webp)$/.test(x.type||'')||x.size>12582912){m='One of those files isn’t a photo we can use. Choose JPG, PNG or WebP photos under 12 MB.';return;}
  if(pics.length>=MOST){m='You can add up to '+MOST+' photos.';return;}
  pics.push({file:x,url:URL.createObjectURL(x)});});
 file.value='';tell(m);draw();});
if(ev){var id=ev.querySelector('input[name=event]'),su=ev.querySelector('.lm-hsopt');
 d.getElementById('lm-hs-event').addEventListener('click',function(e){var r=e.target.closest('.lm-hsevr');if(!r)return;
  id.value=r.getAttribute('data-id');ev.querySelector('.lm-hslf').innerHTML=r.querySelector('.lm-hslf').innerHTML;
  ev.querySelector('.lm-hsevt b').textContent=r.getAttribute('data-t');ev.querySelector('.lm-hsevt small').textContent=r.getAttribute('data-w');
  su.hidden=r.hasAttribute('data-own');ev.hidden=false;panel('event',false);grow();t.focus();});
 ev.querySelector('.lm-hsrm').addEventListener('click',function(){id.value='';ev.hidden=true;grow();t.focus();});}
v.addEventListener('click',function(e){var a=e.target.closest('a[href]');if(!a||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
 e.preventDefault();if(busy)return;
 if(a.hasAttribute('data-carry')){try{sessionStorage.setItem('lm-post-carry',t.value||'');}catch(x){}}away(a.href);});
d.addEventListener('keydown',function(e){if(v.hidden)return;
 if(e.key==='Escape'){e.preventDefault();close();return;}
 if(e.key!=='Tab')return;
 var x=[].filter.call(v.querySelectorAll('a[href],button,input,textarea'),function(n){return !n.disabled&&n.offsetParent!==null;});
 if(!x.length)return;var a=x[0],z=x[x.length-1];
 if(!v.contains(d.activeElement)){e.preventDefault();a.focus();}
 else if(e.shiftKey&&d.activeElement===a){e.preventDefault();z.focus();}
 else if(!e.shiftKey&&d.activeElement===z){e.preventDefault();a.focus();}});
f.addEventListener('submit',function(e){e.preventDefault();if(busy||!words())return;
 var b=new FormData(f);pics.forEach(function(p){b.append('photos',p.file,p.file.name||'photo.jpg');});
 if(ev&&(ev.hidden||ev.querySelector('.lm-hsopt').hidden))b.delete('signup');
 if(lost)b.append('retry','1');
 busy=true;tell('');label();v.classList.add('busy');
 function back(m){busy=false;v.classList.remove('busy');label();tell(m);}
 fetch('/my/news/write',{method:'POST',body:b,credentials:'same-origin',headers:{Accept:'application/json'}}).then(function(r){
  return r.json().then(function(j){if(r.ok&&j&&j.ok){lost=false;
    away('/my?done='+(j.later?'church_post_later':'church_post&p='+encodeURIComponent(j.id)));return;}
   lost=false;back((j&&j.error)||'That didn’t post. Please try again.');});
 }).catch(function(){lost=true;back('That didn’t go through. Check your connection, then tap Post again. Your words are still here, and it won’t post twice.');});});
})();</script>"""


CSS = """
/* Post to the whole church, from Home (member_home_post): the box */
.lm-hp{margin:18px 0 0;border:1px solid var(--lm-line);border-radius:20px;background:var(--bg);overflow:hidden;}
.lm-hpgo{display:flex;align-items:center;gap:12px;padding:14px 14px 12px;color:var(--fg);text-decoration:none;-webkit-tap-highlight-color:transparent;}
.lm-hpav{position:relative;width:40px;height:40px;flex:none;border-radius:50%;overflow:hidden;display:grid;place-items:center;
  background:var(--s2);color:var(--fg2);font:700 13px/1 var(--mb-ui);}
.lm-hpav img{display:block;width:100%;height:100%;object-fit:cover;}
.lm-hpin{flex:1;min-width:0;height:44px;padding:0 16px;border-radius:22px;background:var(--s1);color:var(--fg2);font:400 15.5px/44px var(--mb-ui);
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.lm-hpin.has{color:var(--fg);}
.lm-hpas{display:flex;margin:0 14px;border-top:1px solid var(--lm-line);}
.lm-hpas a{flex:1;min-width:0;height:48px;display:flex;align-items:center;justify-content:center;gap:8px;color:var(--fg);
  font:650 14px/1 var(--mb-ui);text-decoration:none;-webkit-tap-highlight-color:transparent;}
.lm-hpas svg{flex:none;color:var(--acc);}
.lm-hpgo:focus-visible,.lm-hpas a:focus-visible{outline:2px solid var(--acc);outline-offset:-3px;border-radius:16px;}
.lm .lm-hpsee{margin-left:4px;color:var(--acc);font-weight:700;text-decoration:none;white-space:nowrap;}

/* the sheet: the whole screen on a phone, a card over Home on a wide one */
body.lm.lm-hson{overflow:hidden;}
.lm-hs{position:fixed;inset:0;z-index:300;background:var(--bg);color:var(--fg);}
.lm-hs[hidden],.lm-hs [hidden]{display:none !important;}
.lm-hsf{height:100%;margin:0;display:flex;flex-direction:column;}
.lm-hshd{flex:none;display:grid;grid-template-columns:1fr auto 1fr;align-items:center;height:56px;padding:env(safe-area-inset-top,0px) 20px 0;
  box-sizing:content-box;border-bottom:1px solid var(--lm-line);}
.lm-hshd h2{margin:0;font:750 17px/1 var(--mb-ui);color:var(--fg);}
.lm-hsx{justify-self:start;min-height:44px;padding:0 8px 0 0;border:0;background:none;color:var(--fg2);font:550 15.5px/1 var(--mb-ui);cursor:pointer;}
.lm-hsgo{justify-self:end;height:36px;padding:0 18px;border:0;border-radius:18px;background:var(--acc-fill);color:var(--on-acc);
  font:700 14.5px/1 var(--mb-ui);cursor:pointer;}
.lm-hsgo:disabled{background:var(--s2);color:var(--fg3);cursor:default;}
.lm-hsb{flex:1;min-height:0;overflow-y:auto;-webkit-overflow-scrolling:touch;overscroll-behavior:contain;
  padding:18px 20px calc(28px + env(safe-area-inset-bottom,0px));}
.lm-hs.busy .lm-hsb{opacity:.55;pointer-events:none;}
.lm-hsme{display:flex;align-items:center;gap:12px;}
.lm-hsme>span:last-child{min-width:0;}
.lm-hsme b{display:block;font:700 15.5px/1.25 var(--mb-ui);}
.lm-hsme small{display:flex;align-items:center;gap:5px;margin-top:3px;font:500 13px/1.25 var(--mb-ui);color:var(--fg2);}
.lm-hsme small svg{flex:none;}
.lm-hs .lm-hserr{margin:14px 0 0;scroll-margin:18px;}
.lm-hsf textarea{display:block;width:100%;min-height:104px;box-sizing:border-box;margin:16px 0 0;padding:0;border:0;outline:none;resize:none;overflow:hidden;
  background:none;color:var(--fg);font:400 18px/1.45 var(--mb-ui);}
.lm-hsf textarea::placeholder{color:var(--fg3);opacity:1;}
.lm-hsph{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin:12px 0 0;}
.lm-hsph.n1{grid-template-columns:minmax(0,1fr);}
.lm-hsph.n2{grid-template-columns:repeat(2,minmax(0,1fr));}
.lm-hsph.n3{grid-template-columns:repeat(3,minmax(0,1fr));}
.lm-hsph span{position:relative;aspect-ratio:1;border-radius:14px;overflow:hidden;background:var(--s2);}
.lm-hsph.n1 span{aspect-ratio:3/2;}
.lm-hsph img{display:block;width:100%;height:100%;object-fit:cover;}
.lm-hsph button{position:absolute;right:0;top:0;width:40px;height:40px;padding:0;border:0;background:none;color:#fff;display:grid;place-items:center;cursor:pointer;}
.lm-hsph button svg{box-sizing:content-box;padding:5px;border-radius:50%;background:rgba(0,0,0,.6);}
.lm-hsev{margin:14px 0 0;border:1px solid var(--lm-line);border-radius:18px;}
.lm-hsevp{display:flex;align-items:center;gap:12px;padding:12px 4px 12px 12px;}
.lm-hslf{width:44px;flex:none;padding:6px 0 7px;border-radius:12px;background:var(--lm-tint-12);text-align:center;}
.lm-hslf small{display:block;font:750 10px/1 var(--mb-ui);letter-spacing:.1em;text-transform:uppercase;color:var(--acc);}
.lm-hslf b{display:block;margin-top:3px;font:500 19px/1.05 var(--mb-serif);color:var(--fg);}
.lm-hsevt{flex:1;min-width:0;}
.lm-hsevt b{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font:650 15px/1.3 var(--mb-ui);color:var(--fg);}
.lm-hsevt small{display:block;margin-top:2px;font:400 13px/1.3 var(--mb-ui);color:var(--fg2);}
.lm-hsrm{width:44px;height:44px;flex:none;padding:0;border:0;background:none;color:var(--fg2);display:grid;place-items:center;cursor:pointer;}
.lm-hsev .lm-hsopt{border-top:1px solid var(--lm-line);}
.lm-hsbar{display:flex;gap:8px;margin:16px 0 0;}
.lm-hsbar button,.lm-hsadd{position:relative;flex:1;min-width:0;height:44px;padding:0 8px;box-sizing:border-box;border:1px solid var(--lm-line);border-radius:22px;
  background:var(--bg);color:var(--fg);display:flex;align-items:center;justify-content:center;gap:7px;font:650 14px/1 var(--mb-ui);cursor:pointer;}
.lm-hsbar svg{flex:none;color:var(--acc);}
.lm-hsbar button[aria-expanded=true]{border-color:transparent;background:var(--lm-tint-12);color:var(--acc);}
.lm-hsadd input{position:absolute;opacity:0;width:1px;height:1px;}
.lm-hsnote{display:flex;align-items:center;gap:7px;margin:12px 0 0;font:400 13px/1.4 var(--mb-ui);color:var(--fg2);}
.lm-hsnote svg{flex:none;}
.lm-hspan{margin:14px 0 0;border:1px solid var(--lm-line);border-radius:18px;overflow:hidden;}
.lm-hsl{margin:0;padding:14px 16px 6px;font:700 13px/1.2 var(--mb-ui);color:var(--fg2);}
.lm-hsevr{width:100%;display:flex;align-items:center;gap:12px;padding:10px 14px 10px 12px;border:0;background:none;color:var(--fg);text-align:left;cursor:pointer;}
.lm-hsopt,.lm-hssegr{position:relative;padding:13px 16px;}
.lm-hsopt{display:flex;align-items:center;gap:14px;cursor:pointer;}
.lm-hsopt>span{flex:1;min-width:0;}
.lm-hsopt b,.lm-hssegr>b{display:block;font:650 15px/1.3 var(--mb-ui);color:var(--fg);}
.lm-hsopt small{display:block;margin-top:2px;font:400 13px/1.35 var(--mb-ui);color:var(--fg2);}
.lm-hspan>*+.lm-hssegr{border-top:1px solid var(--lm-line);}
.lm-hsopt input,.lm-hsseg input{position:absolute;opacity:0;width:1px;height:1px;}
.lm-hstg{position:relative;width:50px;height:30px;flex:none;border-radius:15px;background:var(--s3);}
.lm-hstg::after{content:"";position:absolute;left:2px;top:2px;width:26px;height:26px;border-radius:50%;background:#fff;box-shadow:0 1px 3px rgba(0,0,0,.25);}
.lm-hsopt input:checked~.lm-hstg{background:var(--acc-fill);}
.lm-hsopt input:checked~.lm-hstg::after{transform:translateX(20px);}
.lm-hsseg{display:flex;margin:10px 0 0;padding:3px;border-radius:14px;background:var(--s1);}
.lm-hsseg label{position:relative;flex:1;min-width:0;cursor:pointer;}
.lm-hsseg span{display:flex;align-items:center;justify-content:center;min-height:38px;border-radius:11px;color:var(--fg2);font:650 13.5px/1.2 var(--mb-ui);text-align:center;}
.lm-hsseg input:checked+span{background:var(--bg);color:var(--fg);box-shadow:0 1px 3px rgba(0,0,0,.12),0 0 0 .5px var(--lm-line);}
.lm-hslinks{margin:26px 0 0;border-top:1px solid var(--lm-line);}
.lm-hslinks a{display:flex;align-items:center;gap:12px;padding:14px 0;border-bottom:1px solid var(--lm-line);color:var(--fg);text-decoration:none;}
.lm-hslinks a>span{flex:1;min-width:0;}
.lm-hslinks b{display:block;font:650 14.5px/1.3 var(--mb-ui);}
.lm-hslinks small{display:block;margin-top:2px;font:400 13px/1.35 var(--mb-ui);color:var(--fg2);}
.lm-hslinks svg{flex:none;color:var(--fg3);}
.lm-hs button:focus-visible,.lm-hs a:focus-visible,.lm-hsadd:focus-within,.lm-hsopt input:focus-visible~.lm-hstg,.lm-hsseg input:focus-visible+span
{outline:2px solid var(--acc);outline-offset:2px;}
@media (max-width:350px){.lm-hpas a{gap:6px;font-size:13.5px;}.lm-hsbar button,.lm-hsadd{gap:5px;font-size:13.5px;}}
@media (min-width:700px){
  .lm-hs{display:grid;place-items:center;padding:24px;background:rgba(10,10,16,.5);}
  .lm-hsf{width:100%;max-width:560px;height:auto;max-height:calc(100vh - 48px);border-radius:24px;overflow:hidden;background:var(--bg);
    box-shadow:0 24px 80px rgba(0,0,0,.35);}
}
@media (prefers-reduced-motion:no-preference){
  .lm-hpgo,.lm-hpas a{transition:opacity .15s ease-out;}
  .lm-hpgo:active,.lm-hpas a:active{opacity:.6;}
  .lm-hstg,.lm-hstg::after{transition:background .15s,transform .15s;}
  .lm-hs:not([hidden]) .lm-hsf{animation:lmHsIn .24s cubic-bezier(.2,.8,.3,1) both;}
}
@keyframes lmHsIn{from{opacity:0;transform:translateY(28px)}}
"""

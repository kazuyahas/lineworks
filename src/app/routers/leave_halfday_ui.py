"""休暇申請（新規）の半休表示を補正する独立ルーター。
main.py で apply.router より先に include_router してください。
"""
import secrets
from html import escape
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter()

@router.get('/apply/leave', response_class=HTMLResponse)
async def apply_leave(request: Request):
    if not request.session.get('user_id'):
        return RedirectResponse('/auth/login', status_code=303)
    csrf = secrets.token_urlsafe(32)
    request.session['leave_csrf'] = csrf
    page = '''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>休暇申請</title><link rel="stylesheet" href="/static/style.css"></head>
<body><main class="page"><header class="header"><div class="eyebrow">LEAVE REQUEST</div><h1>休暇申請</h1><p class="sub">必要事項を入力して承認者に申請します。</p></header><section class="card">
<form action="/apply/leave/submit" method="post"><input type="hidden" name="csrf_token" value="__CSRF__">
<div class="field"><label for="approver_id">承認者</label><select id="approver_id" name="approver_id" required disabled><option value="">承認者を読み込み中...</option></select><p class="note" id="approver_message" role="status"></p></div>
<div class="field"><label for="approval_deadline">承認期限</label><input type="date" id="approval_deadline" name="approval_deadline" required></div>
<div class="field" role="group" aria-label="休暇種類"><span>休暇種類</span><div class="choices"><label class="choice"><input type="radio" name="leave_type" value="paid" required>有給休暇</label><label class="choice"><input type="radio" name="leave_type" value="summer">夏季休暇</label><label class="choice"><input type="radio" name="leave_type" value="special">特別休暇</label><label class="choice"><input type="radio" name="leave_type" value="absence">欠勤</label></div></div>
<div class="field"><label for="leave_date">休暇日</label><input type="date" id="leave_date" name="leave_date" required></div>
<div class="field" role="group" aria-label="休暇単位"><span>休暇単位</span><div class="choices"><label class="choice"><input type="radio" name="leave_unit" value="full" checked>終日</label><label class="choice"><input type="radio" name="leave_unit" value="half">半休</label></div></div>
<div class="field" id="half_period_field" hidden style="display:none" role="group" aria-label="半休区分"><span>半休区分</span><div class="choices"><label class="choice"><input type="radio" name="half_period" value="morning" checked>午前半休</label><label class="choice"><input type="radio" name="half_period" value="afternoon">午後半休</label></div></div>
<div class="field" id="leave_days_field"><label for="leave_days">休暇日数</label><input type="number" id="leave_days" name="leave_days" value="1" min="0.5" max="365" step="0.5" required></div>
<div class="field"><label for="reason">理由</label><textarea id="reason" name="reason" rows="4" maxlength="2000"></textarea></div>
<div class="actions"><button class="btn primary" type="submit" id="submit_button" disabled>申請する</button><a class="btn secondary" href="/apply/my">自分の申請一覧</a><a class="btn secondary" href="/apply">申請メニューに戻る</a></div></form></section></main>
<script>
(function(){
 const daysField=document.getElementById('leave_days_field');
 const halfField=document.getElementById('half_period_field');
 const days=document.getElementById('leave_days');
 let fullDays=days.value||'1';
 function sync(){
  const half=document.querySelector('input[name="leave_unit"]:checked').value==='half';
  if(half){days.value='0.5';daysField.hidden=true;daysField.style.display='none';halfField.hidden=false;halfField.style.display='block';}
  else{days.value=fullDays;daysField.hidden=false;daysField.style.display='';halfField.hidden=true;halfField.style.display='none';}
 }
 document.querySelectorAll('input[name="leave_unit"]').forEach(el=>el.addEventListener('change',()=>{if(el.checked&&el.value==='half')fullDays=days.value||'1';sync();}));
 sync();
 const now=new Date(),pad=n=>String(n).padStart(2,'0'),fmt=d=>`${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}`;
 document.getElementById('leave_date').value=fmt(now);
 const deadline=new Date(now.getFullYear(),now.getMonth()+3,Math.min(now.getDate(),new Date(now.getFullYear(),now.getMonth()+4,0).getDate()));
 document.getElementById('approval_deadline').value=fmt(deadline);
 document.querySelector('form').addEventListener('submit',()=>{
  if(document.querySelector('input[name="leave_unit"]:checked').value==='half'){
   days.value='0.5';
   const prefix=document.querySelector('input[name="half_period"]:checked').value==='afternoon'?'午後半休':'午前半休';
   const reason=document.getElementById('reason');
   reason.value=prefix+'\\n'+reason.value.replace(/^(午前半休|午後半休)\\r?\\n/,'');
  }
 });
})();
(async function(){
 const select=document.getElementById('approver_id'),button=document.getElementById('submit_button'),msg=document.getElementById('approver_message');
 try{
  const response=await fetch('/api/approvers',{credentials:'same-origin'});
  if(!response.ok)throw Error('HTTP '+response.status);
  const people=await response.json();if(!Array.isArray(people))throw Error('Invalid response');
  select.replaceChildren(new Option('承認者を選択してください',''));
  people.forEach(p=>{if(typeof p.user_id==='string'&&typeof p.display_name==='string')select.add(new Option(p.display_name,p.user_id));});
  if(select.options.length<2)throw Error('No approvers');
  select.disabled=false;button.disabled=false;msg.textContent='承認者を選択してください。';
 }catch(e){select.replaceChildren(new Option('承認者を取得できません',''));msg.textContent='承認者一覧を取得できませんでした。';}
})();
</script></body></html>'''
    return HTMLResponse(page.replace('__CSRF__', escape(csrf, quote=True)), headers={'Cache-Control':'no-store'})

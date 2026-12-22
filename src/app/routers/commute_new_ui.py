"""通勤定期代変更届・新規申請画面。apply.py の GET /apply/commute より先に登録する。"""
import os
import secrets
from datetime import date, timedelta
from html import escape
import psycopg
from fastapi import APIRouter, Request, HTTPException, Query
from fastapi.responses import HTMLResponse, RedirectResponse

router=APIRouter()
KINDS=['新区間（電車１）','新区間（電車２）','新区間（電車３）','新区間（バス１）','交通用具利用の場合']
PREFIX=['train1','train2','train3','bus1','vehicle']
def h(x): return escape(str(x if x is not None else ''),quote=True)

@router.get('/apply/commute',response_class=HTMLResponse)
def commute_new(req:Request,address_request_id:int|None=Query(None,ge=1)):
    user=req.session.get('user_id')
    if not user:return RedirectResponse('/auth/login',status_code=303)
    if not req.session.get('commute_csrf'):req.session['commute_csrf']=secrets.token_urlsafe(32)
    residence='';change_date=date.today().isoformat();change_reason=''
    if address_request_id is not None:
        with psycopg.connect(os.environ['DATABASE_URL']) as c:
            r=c.execute('SELECT new_address,change_date FROM address_requests WHERE request_id=%s AND applicant_user_id=%s AND commute_change=TRUE',(address_request_id,str(user))).fetchone()
        if not r:raise HTTPException(404,'対象の住所変更申請が見つかりません')
        residence=r[0] or '';change_date=str(r[1] or change_date);change_reason='move'
    deadline=(date.today()+timedelta(days=90)).isoformat()
    blocks=[]
    for i,(name,p) in enumerate(zip(KINDS,PREFIX)):
        if p=='vehicle':
            line='''<label>交通用具<select name="vehicle_type"><option value="">選択してください</option><option value="bicycle">自転車</option><option value="bike">バイク</option><option value="car">乗用車</option></select></label>'''
        else:line=f'<label>路線・交通機関<input name="{p}_line" maxlength="200"></label>'
        blocks.append(f'''<details class="segment"><summary>{h(name)}</summary><div class="segment-body"><div class="grid">{line}<label>出発地<input name="{p}_start" maxlength="200"></label><label>到着地<input name="{p}_end" maxlength="200"></label><label>金額（円）<input class="amount" name="{p}_price" type="number" min="0" max="9999999999" step="0.01"></label></div><button type="button" class="clear" data-clear>この交通機関をクリア</button></div></details>''')
    reasons=[('move','転居'),('transfer','転勤・異動'),('office_move','事務所移転'),('price_change','料金改定'),('route_change','経路変更'),('other','その他')]
    choices=''.join(f'<label class="radio"><input type="radio" name="change_reason" value="{key}" {"checked" if key==change_reason else ""}>{h(label)}</label>' for key,label in reasons)
    html=f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>通勤定期代変更届</title>
<style>*{{box-sizing:border-box}}body{{margin:0;background:#f2f5fa;color:#203047;font-family:system-ui,sans-serif;line-height:1.6}}main{{max-width:820px;margin:auto;padding:16px}}.card{{background:white;padding:clamp(16px,4vw,30px);border-radius:16px;box-shadow:0 3px 18px #20304713}}h1{{font-size:1.5rem}}h2{{font-size:1.1rem;margin-top:24px}}label{{display:block;font-weight:650;margin:0 0 14px}}input,select{{display:block;width:100%;min-width:0;margin-top:5px;padding:11px;border:1px solid #aab9cb;border-radius:9px;font:inherit}}.grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 16px}}.segment{{border:1px solid #c9d6e6;border-radius:12px;margin:12px 0;overflow:hidden}}summary{{padding:15px;background:#edf4fc;font-weight:bold;cursor:pointer}}.segment-body{{padding:16px}}button,.btn{{display:inline-block;padding:11px 16px;border:0;border-radius:9px;background:#1766ae;color:white;text-decoration:none;font:inherit;cursor:pointer}}.clear{{background:white;color:#a52d39;border:1px solid #d7a5ad}}.radio{{display:inline-flex;align-items:center;gap:6px;margin:5px 14px 5px 0}}.radio input{{width:auto;margin:0}}.total{{padding:16px;background:#e9f4ff;border-radius:10px;font-weight:bold;margin:20px 0}}.actions{{display:flex;flex-wrap:wrap;gap:10px}}.secondary{{background:#e7edf5;color:#23476a}}:focus-visible{{outline:3px solid #7cb9ff;outline-offset:2px}}@media(max-width:600px){{main{{padding:10px}}.grid{{grid-template-columns:1fr}}.actions>*{{flex:1 1 100%;text-align:center}}}}</style></head>
<body><main><section class="card"><h1>通勤定期代変更届</h1><form id="commute-form" action="/apply/commute/submit" method="post"><input type="hidden" name="csrf" value="{h(req.session['commute_csrf'])}"><input type="hidden" name="address_request_id" value="{h(address_request_id or '')}">
<h2>申請情報</h2><label>承認者<select id="approver" name="approver_id" required disabled><option value="">読み込み中...</option></select></label><p id="approver-message" role="status"></p>
<div class="grid"><label>承認期限<input name="approval_deadline" type="date" value="{h(deadline)}"></label><label>変更日<input name="change_date" type="date" required value="{h(change_date)}"></label></div><label>居住地<input name="residence" maxlength="500" required value="{h(residence)}"></label>
<fieldset><legend>変更理由</legend>{choices}<label>その他（理由詳細）<input name="reason_other" maxlength="100"></label></fieldset><h2>交通機関・新区間</h2><p>使用する交通機関を開いて入力してください。</p>{''.join(blocks)}
<div class="total">合計金額：<output id="total" aria-live="polite">0 円</output></div><p id="total-error" role="alert"></p><div class="actions"><button id="submit" type="submit" disabled>申請する</button><a class="btn secondary" href="/apply">申請メニューに戻る</a></div></form></section></main>
<script>
(()=>{{
const form=document.getElementById('commute-form'),total=document.getElementById('total'),err=document.getElementById('total-error');
function calc(){{let sum=0,valid=true;form.querySelectorAll('.amount').forEach(el=>{{const raw=el.value.trim(),n=raw===''?0:Number(raw);if(!Number.isFinite(n)||n<0||n>9999999999||Math.round(n*100)!==n*100){{valid=false;el.setCustomValidity('0以上、小数第2位までの金額を入力してください');}}else{{el.setCustomValidity('');sum+=n;}}}});if(sum>9999999999)valid=false;total.textContent=valid?sum.toLocaleString('ja-JP',{{maximumFractionDigits:2}})+' 円':'金額を確認してください';err.textContent=valid?'':'金額が不正か、合計金額が上限を超えています。';return valid;}}
form.addEventListener('input',e=>{{if(e.target.matches('.amount'))calc();}});
form.querySelectorAll('[data-clear]').forEach(b=>b.addEventListener('click',()=>{{b.closest('.segment').querySelectorAll('input').forEach(e=>{{if(e.type==='radio'||e.type==='checkbox')e.checked=false;else e.value='';}});b.closest('.segment').querySelectorAll('select').forEach(e=>e.selectedIndex=0);calc();}}));
form.addEventListener('submit',e=>{{if(!calc())e.preventDefault();}});calc();
(async()=>{{const select=document.getElementById('approver'),button=document.getElementById('submit'),msg=document.getElementById('approver-message');try{{const res=await fetch('/api/approvers',{{credentials:'same-origin'}});if(!res.ok)throw Error();const data=await res.json();select.replaceChildren(new Option('承認者を選択してください',''));for(const p of data){{if(typeof p.user_id==='string'&&typeof p.display_name==='string')select.add(new Option(p.display_name,p.user_id));}}if(select.options.length<2)throw Error();select.disabled=false;button.disabled=false;}}catch(e){{msg.textContent='承認者一覧を取得できません。画面を開き直してください。';}}}})();
}})();
</script></body></html>'''
    return HTMLResponse(html,headers={'Cache-Control':'no-store'})

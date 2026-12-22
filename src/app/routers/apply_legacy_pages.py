"""Legacy application pages retained for route compatibility."""
import secrets
from html import escape
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter()

# /apply/address
@router.get("/apply/address", response_class=HTMLResponse)
async def apply_address(request: Request):
    if not request.session.get("user_id"):
        return RedirectResponse("/auth/login", status_code=303)
    csrf_token = secrets.token_urlsafe(32)
    request.session["address_csrf"] = csrf_token
    html = """
<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>住所変更申請</title><link rel="stylesheet" href="/static/style.css"></head><body><main class="page"><header class="header"><div class="eyebrow">ADDRESS CHANGE REQUEST</div><h1>住所変更申請</h1><p class="sub">必要事項を入力してください。</p></header><section class="card"><form class="legacy-form" action="/apply/address/submit" method="post"><div class="field"><input name="csrf_token" type="hidden" value="__ADDRESS_CSRF__"/>
<div class="field"><label for="address_approver">承認者</label>
<select id="address_approver" name="approver_id" required disabled>
<option value="">承認者を読み込み中...</option></select>
<p id="address_approver_message" class="note"></p></div>
<label>承認期限：</label>
<input name="approval_deadline" type="date" required/></div>
<div class="field"><label>住所変更日：</label>
<input name="change_date" type="date" required/></div>
<div class="field"><label class="radio-title">住所形態：</label>
<div class="radio-vertical">
<label><input name="address_type" type="radio" required value="own"/> 持ち家</label>
<label><input name="address_type" type="radio" required value="rent"/> 賃貸</label>
<label><input name="address_type" type="radio" required value="parent"/> 親元</label>
<label><input name="address_type" type="radio" required value="company_house"/> 社宅</label>
<label><input name="address_type" type="radio" required value="company_contract"/> 会社契約</label>
</div>
<label>通勤経路の変更：</label>
<input name="commute_change" type="checkbox"/></div>
<div class="field"><label>最寄り駅：</label>
<input name="nearest_station" type="text" maxlength="200"/></div>
<div class="field"><label>新住所：</label>
<textarea name="new_address" rows="3" maxlength="2000" required></textarea></div>
<div class="field"><label>旧住所：</label>
<textarea name="old_address" rows="3" maxlength="2000"></textarea></div>
<div class="actions"><button class="btn primary" id="address_submit" type="submit" disabled>申請する</button></div></form><div class="actions"><a class="btn secondary" href="/apply">申請メニューに戻る</a></div></section></main><script>
(function () {
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const pad = n => String(n).padStart(2, '0');
  const fmt = d => `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}`;
  const deadline = new Date(today.getFullYear(), today.getMonth()+3, 1);
  const lastDay = new Date(deadline.getFullYear(), deadline.getMonth()+1, 0).getDate();
  deadline.setDate(Math.min(today.getDate(), lastDay));
  const todayStr = fmt(today);
  document.querySelectorAll('input[name="approval_deadline"]').forEach(e => { if (!e.value) e.value = fmt(deadline); });
  document.querySelectorAll('input[type="date"]:not([name="approval_deadline"])').forEach(e => { if (!e.value) e.value = todayStr; });
  document.querySelectorAll('input[name="apply_date"]').forEach(e => { if (!e.value || e.value === '{NOW}') e.value = todayStr; });
  document.querySelectorAll('input[type="datetime-local"]').forEach(e => { if (!e.value) e.value = `${todayStr}T${pad(now.getHours())}:${pad(now.getMinutes())}`; });
})();
</script>
<script>
(async function () {
  const select = document.getElementById('address_approver');
  const button = document.getElementById('address_submit');
  const message = document.getElementById('address_approver_message');
  try {
    const response = await fetch('/api/approvers', {credentials: 'same-origin'});
    if (!response.ok) throw new Error('HTTP ' + response.status);
    const data = await response.json();
    if (!Array.isArray(data)) throw new Error('Invalid approvers');
    select.replaceChildren(new Option('承認者を選択してください', ''));
    for (const person of data) {
      if (typeof person.user_id === 'string' && typeof person.display_name === 'string') {
        select.add(new Option(person.display_name, person.user_id));
      }
    }
    if (select.options.length < 2) throw new Error('No approvers');
    select.disabled = false;
    button.disabled = false;
  } catch (error) {
    select.replaceChildren(new Option('承認者を取得できません', ''));
    message.textContent = '承認者一覧を取得できませんでした。画面を開き直してください。';
  }
})();
</script></body></html>
"""
    return HTMLResponse(html.replace("__ADDRESS_CSRF__", escape(csrf_token, quote=True)),
                        headers={"Cache-Control": "no-store"})


# /apply/name
@router.get("/apply/name", response_class=HTMLResponse)
async def apply_name():
    return """
<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>氏名変更申請</title><link rel="stylesheet" href="/static/style.css"></head><body><main class="page"><header class="header"><div class="eyebrow">NAME CHANGE REQUEST</div><h1>氏名変更申請</h1><p class="sub">必要事項を入力してください。</p></header><section class="card"><form class="legacy-form" action="/apply/name/submit" method="post"><div class="field"><input name="applicant_id" type="hidden" value="USER_ID_PLACEHOLDER"/>
<input name="apply_date" type="hidden" value="{NOW}"/>
<label>承認期限：</label>
<input name="approval_deadline" type="date"/></div>
<div class="field"><label>旧姓：</label>
<input name="old_name" type="text"/></div>
<div class="field"><label>新姓：</label>
<input name="new_name" type="text"/></div>
<div class="field"><label>変更理由：</label>
<textarea name="reason" rows="4"></textarea></div>
<div class="field"><label>変更日：</label>
<input name="change_date" type="date"/></div>
<div class="actions"><button class="btn primary" type="submit">申請する</button></div></form><div class="actions"><a class="btn secondary" href="/apply">申請メニューに戻る</a></div></section></main><script>
(function () {
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const pad = n => String(n).padStart(2, '0');
  const fmt = d => `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}`;
  const deadline = new Date(today.getFullYear(), today.getMonth()+3, 1);
  const lastDay = new Date(deadline.getFullYear(), deadline.getMonth()+1, 0).getDate();
  deadline.setDate(Math.min(today.getDate(), lastDay));
  const todayStr = fmt(today);
  document.querySelectorAll('input[name="approval_deadline"]').forEach(e => { if (!e.value) e.value = fmt(deadline); });
  document.querySelectorAll('input[type="date"]:not([name="approval_deadline"])').forEach(e => { if (!e.value) e.value = todayStr; });
  document.querySelectorAll('input[name="apply_date"]').forEach(e => { if (!e.value || e.value === '{NOW}') e.value = todayStr; });
  document.querySelectorAll('input[type="datetime-local"]').forEach(e => { if (!e.value) e.value = `${todayStr}T${pad(now.getHours())}:${pad(now.getMinutes())}`; });
})();
</script>
</body></html>
"""


# /apply/bank : 新しい登録画面へ転送
@router.get("/apply/bank")
async def apply_bank(request: Request):
    if not request.session.get("user_id"):
        return RedirectResponse("/auth/login", status_code=303)
    return RedirectResponse("/apply/bank/new", status_code=303)


@router.get("/apply/late")
async def apply_late(request: Request):
    if not request.session.get("user_id"):
        return RedirectResponse("/auth/login", status_code=303)
    return RedirectResponse("/apply/late-early/new", status_code=303)

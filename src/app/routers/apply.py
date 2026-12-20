import secrets
from html import escape
import os
import psycopg
from fastapi import Request, HTTPException, Query
from fastapi.responses import RedirectResponse
from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter()

# 全申請画面のレスポンシブ表示を統一

# /apply
@router.get("/apply", response_class=HTMLResponse)
async def apply_top():
    return """
<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>申請メニュー</title><link rel="stylesheet" href="/static/style.css"></head><body><main class="page"><header class="header"><div class="eyebrow">APPLICATION MENU</div><h1>申請メニュー</h1><p class="sub">申請する項目を選択してください。</p></header><section class="card"><nav class="menu" aria-label="申請メニュー"><a class="menu-link" href="/apply/leave"><span>休暇申請</span><span class="arrow" aria-hidden="true">›</span></a>
<a class="menu-link" href="/apply/address"><span>住所変更申請</span><span class="arrow" aria-hidden="true">›</span></a>
<a class="menu-link" href="/apply/name-change"><span>氏名変更申請</span><span class="arrow" aria-hidden="true">›</span></a>
<a class="menu-link" href="/apply/commute"><span>通勤定期代変更届</span><span class="arrow" aria-hidden="true">›</span></a>
<a class="menu-link" href="/apply/bank"><span>給与・賞与振込口座届</span><span class="arrow" aria-hidden="true">›</span></a>
<a class="menu-link" href="/apply/late"><span>遅刻早退届</span><span class="arrow" aria-hidden="true">›</span></a>
<a class="menu-link" href="/apply/holidaywork"><span>休日出勤申請</span><span class="arrow" aria-hidden="true">›</span></a>
<a class="menu-link" href="/apply/my"><span>自分の申請一覧</span><span class="arrow" aria-hidden="true">›</span></a>
<a class="menu-link" href="/apply/approvals"><span>承認待ち一覧</span><span class="arrow" aria-hidden="true">›</span></a></nav><div class="actions"><button class="btn secondary" type="button" onclick="window.close()">閉じる</button></div></section></main></body></html>
    """


# /apply/leave
@router.get("/apply/leave", response_class=HTMLResponse)
async def apply_leave(request: Request):
    if not request.session.get("user_id"):
        return RedirectResponse("/auth/login", status_code=303)
    csrf_token = secrets.token_urlsafe(32)
    request.session["leave_csrf"] = csrf_token
    html = """
    <!doctype html>
    <html lang="ja">
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>休暇申請</title>
        <link rel="stylesheet" href="/static/style.css">
    </head>
    <body>
    <main class="page">
        <header class="header">
            <div class="eyebrow">LEAVE REQUEST</div>
            <h1>休暇申請</h1>
            <p class="sub">必要事項を入力して承認者に申請します。</p>
        </header>
        <section class="card">
            <!-- API連携前: POST先は今後作成する /apply/leave/submit -->
            <form action="/apply/leave/submit" method="post">
                <input type="hidden" name="csrf_token" value="__CSRF_TOKEN__">
                <!-- 申請者IDはフォームに入れず、サーバー側でOAuthセッションから取得する -->
                <!-- POSTのCSRFトークンはAPI実装時に追加する -->
                <div class="field">
                    <label for="approver_id">承認者</label>
                    <select id="approver_id" name="approver_id" required disabled>
                        <option value="">承認者を読み込み中...</option>
                    </select>
                    <p class="note" id="approver_message" role="status" aria-live="polite"></p>
                </div>
                <div class="field">
                    <label for="approval_deadline">承認期限</label>
                    <input type="date" id="approval_deadline" name="approval_deadline" required>
                </div>
                <div class="field" role="group" aria-label="休暇種類">
                    <span>休暇種類</span>
                    <div class="choices">
                        <label class="choice"><input type="radio" name="leave_type" value="paid" required>有給休暇</label>
                        <label class="choice"><input type="radio" name="leave_type" value="summer">夏季休暇</label>
                        <label class="choice"><input type="radio" name="leave_type" value="special">特別休暇</label>
                        <label class="choice"><input type="radio" name="leave_type" value="absence">欠勤</label>
                    </div>
                </div>
                <div class="field">
                    <label for="leave_date">休暇日</label>
                    <input type="date" id="leave_date" name="leave_date" required>
                </div>
                <div class="field" role="group" aria-label="休暇単位">
                    <span>休暇単位</span>
                    <div class="choices">
                        <label class="choice"><input type="radio" name="leave_unit" value="full" checked>終日</label>
                        <label class="choice"><input type="radio" name="leave_unit" value="half">半休</label>
                    </div>
                </div>
                <div class="field" id="half_period_field" hidden style="display:none" role="group" aria-label="半休区分">
                    <span>半休区分</span>
                    <div class="choices">
                        <label class="choice"><input type="radio" name="half_period" value="morning" checked>午前半休</label>
                        <label class="choice"><input type="radio" name="half_period" value="afternoon">午後半休</label>
                    </div>
                </div>
                <div class="field" id="leave_days_field">
                    <label for="leave_days">休暇日数</label>
                    <input type="number" id="leave_days" name="leave_days" value="1" min="0.5" max="365" step="0.5" required>
                </div>
                <div class="field">
                    <label for="reason">理由</label>
                    <textarea id="reason" name="reason" rows="4" maxlength="2000"></textarea>
                </div>
                <div class="actions">
                    <button class="btn primary" type="submit" id="submit_button" disabled>申請する</button>
                    <a class="btn secondary" href="/apply/my">自分の申請一覧</a>
                    <a class="btn secondary" href="/apply">申請メニューに戻る</a>
                </div>
            </form>
        </section>
    </main>
    <script>
    // API作成後、DBの有効な承認者だけを選択肢に表示する。
    (async () => {
        const select = document.getElementById('approver_id');
        const button = document.getElementById('submit_button');
        const message = document.getElementById('approver_message');
        try {
            const response = await fetch('/api/approvers', {credentials: 'same-origin'});
            if (!response.ok) throw new Error('HTTP ' + response.status);
            const approvers = await response.json();
            if (!Array.isArray(approvers)) throw new Error('Invalid response');
            select.replaceChildren(new Option('承認者を選択してください', ''));
            for (const person of approvers) {
                if (typeof person.user_id !== 'string' || typeof person.display_name !== 'string') continue;
                select.add(new Option(person.display_name, person.user_id));
            }
            if (select.options.length <= 1) throw new Error('No approvers');
            select.disabled = false;
            button.disabled = false;
            message.textContent = '承認者を選択してください。';
        } catch (error) {
            select.replaceChildren(new Option('承認者一覧を取得できません', ''));
            message.textContent = '承認者取得APIの実装後に申請できるようになります。';
        }
    })();
    </script>
    <script>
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
(function () {
  const halfPeriodField = document.getElementById('half_period_field');
  const daysField = document.getElementById('leave_days_field');
  const daysInput = document.getElementById('leave_days');
  const units = document.querySelectorAll('input[name="leave_unit"]');
  let fullDays = '1';
  function syncUnit() {
    const half = document.querySelector('input[name="leave_unit"]:checked')?.value === 'half';
    if (half) {
      if (!daysField.hidden) fullDays = daysInput.value || '1';
      daysInput.value = '0.5';
      daysField.hidden = true;
      daysField.style.display = 'none';
      halfPeriodField.hidden = false;
      halfPeriodField.style.display = '';
    } else {
      daysField.hidden = false;
      daysField.style.display = '';
      halfPeriodField.hidden = true;
      halfPeriodField.style.display = 'none';
      daysInput.value = fullDays;
    }
  }
  units.forEach(unit => unit.addEventListener('change', syncUnit));
  syncUnit();
  const form = daysInput.closest('form');
  form.addEventListener('submit', function () {
    if (document.querySelector('input[name="leave_unit"]:checked')?.value === 'half') {
      daysInput.value = '0.5';
      const period = document.querySelector('input[name="half_period"]:checked')?.value;
      const prefix = period === 'afternoon' ? '午後半休' : '午前半休';
      const reason = document.getElementById('reason');
      const cleaned = reason.value.replace(/^(午前半休|午後半休)\r?\n/, '');
      reason.value = prefix + '\n' + cleaned;
    }
  });
})();
</script>
</body>
    </html>
    """
    return HTMLResponse(html.replace("__CSRF_TOKEN__", escape(csrf_token, quote=True)), headers={"Cache-Control": "no-store"})
# /apply/address
@router.get("/apply/address", response_class=HTMLResponse)
async def apply_address(request: Request):
    if not request.session.get("user_id"):
        return RedirectResponse("/auth/login", status_code=303)
    csrf_token = secrets.token_urlsafe(32)
    request.session["address_csrf"] = csrf_token
    html = """
<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>住所変更申請</title><link rel="stylesheet" href="/static/style.css"></head><body><main class="page"><header class="header"><div class="eyebrow">APPLICATION FORM</div><h1>住所変更申請</h1><p class="sub">必要事項を入力してください。</p></header><section class="card"><form class="legacy-form" action="/apply/address/submit" method="post"><div class="field"><input name="csrf_token" type="hidden" value="__ADDRESS_CSRF__"/>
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
<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>氏名変更申請</title><link rel="stylesheet" href="/static/style.css"></head><body><main class="page"><header class="header"><div class="eyebrow">APPLICATION FORM</div><h1>氏名変更申請</h1><p class="sub">必要事項を入力してください。</p></header><section class="card"><form class="legacy-form" action="/apply/name/submit" method="post"><div class="field"><input name="applicant_id" type="hidden" value="USER_ID_PLACEHOLDER"/>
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


# /apply/commute
@router.get("/apply/commute", response_class=HTMLResponse)
async def apply_commute(request: Request, address_request_id: int | None = Query(None, ge=1)):
    if not request.session.get("user_id"):
        return RedirectResponse("/auth/login", status_code=303)
    csrf_token = secrets.token_urlsafe(32)
    request.session['commute_csrf'] = csrf_token
    residence = ''
    inherited_date = ''
    if address_request_id is not None:
        url = os.getenv('DATABASE_URL')
        if not url:
            raise HTTPException(503, 'DATABASE_URLが未設定です')
        try:
            with psycopg.connect(url, connect_timeout=10) as conn:
                row = conn.execute("""SELECT new_address, change_date FROM address_requests
                    WHERE request_id=%s AND applicant_user_id=%s AND commute_change=TRUE""",
                    (address_request_id, request.session['user_id'])).fetchone()
        except psycopg.Error as exc:
            raise HTTPException(503, '住所変更申請の取得に失敗しました') from exc
        if row is None:
            raise HTTPException(404, '対象の住所変更申請が見つかりません')
        residence = row[0] or ''
        inherited_date = row[1].isoformat() if row[1] else ''
    html = """
<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>通勤定期代変更届</title><link rel="stylesheet" href="/static/style.css"><style>
  .commute-section{border:1px solid #d5dfec;border-radius:12px;margin:14px 0;background:#fff;overflow:hidden}
  .commute-section summary{cursor:pointer;list-style:none;padding:16px;background:#f2f6fc;color:#163e70;font-weight:700;display:flex;justify-content:space-between;gap:10px;align-items:center}
  .commute-section summary::-webkit-details-marker{display:none}
  .commute-section summary:after{content:"＋";font-size:22px}
  .commute-section[open] summary:after{content:"－"}
  .commute-section .open-hint{font-size:12px;color:#56687b;font-weight:400}
  .commute-section-body{padding:12px 16px}
  .commute-section input{max-width:100%;box-sizing:border-box}
  </style></head><body><main class="page"><header class="header"><div class="eyebrow">APPLICATION FORM</div><h1>通勤定期代変更届</h1><p class="sub">必要事項を入力してください。</p></header><section class="card"><form class="legacy-form" action="/apply/commute/submit" method="post"><input type="hidden" name="csrf" value="__COMMUTE_CSRF__"><input type="hidden" name="address_request_id" value="__ADDRESS_REQUEST_ID__"><div class="field"><input name="applicant_id" type="hidden" value="USER_ID_PLACEHOLDER"/>
<input name="apply_date" type="hidden" value="{NOW}"/>
<div class="field"><label for="commute_approver">承認者：</label>
<select id="commute_approver" name="approver_id" required disabled>
<option value="">承認者を読み込み中...</option></select>
<p class="note" id="commute_approver_message" role="status" aria-live="polite"></p></div>
<label>承認期限：</label>
<input name="approval_deadline" type="date"/></div>
<div class="field"><label>居住地：</label>
<input name="residence" type="text"/></div>
<div class="field"><label>変更日：</label>
<input name="change_date" type="date"/></div>
<div class="field"><label class="radio-title">変更理由：</label>
<div class="radio-vertical">
<label><input name="change_reason" type="radio" value="move"/> 転居</label>
<label><input name="change_reason" type="radio" value="transfer"/> 転勤・異動</label>
<label><input name="change_reason" type="radio" value="office_move"/> 事務所移転</label>
<label><input name="change_reason" type="radio" value="price_change"/> 料金改定</label>
<label><input name="change_reason" type="radio" value="route_change"/> 経路変更</label>
<label><input name="change_reason" type="radio" value="other"/> その他</label>
</div>
<label>その他（理由詳細）：</label>
<input name="reason_other" type="text"/></div>
<details class="commute-section"><summary role="button">新区間（電車１） <span class="open-hint">タップして入力</span></summary><div class="commute-section-body"><div class="field">
<label>路線名：</label>
<input name="train1_line" type="text"/></div>
<div class="field"><label>区間 開始：</label>
<input name="train1_start" type="text"/></div>
<div class="field"><label>区間 終了：</label>
<input name="train1_end" type="text"/></div>
<div class="field"><label>定期代：</label>
<input name="train1_price" type="number"/></div>
</div></details>
  <details class="commute-section"><summary role="button">新区間（電車２） <span class="open-hint">タップして入力</span></summary><div class="commute-section-body"><div class="field">
<label>路線名：</label>
<input name="train2_line" type="text"/></div>
<div class="field"><label>区間 開始：</label>
<input name="train2_start" type="text"/></div>
<div class="field"><label>区間 終了：</label>
<input name="train2_end" type="text"/></div>
<div class="field"><label>定期代：</label>
<input name="train2_price" type="number"/></div>
</div></details>
  <details class="commute-section"><summary role="button">新区間（電車３） <span class="open-hint">タップして入力</span></summary><div class="commute-section-body"><div class="field">
<label>路線名：</label>
<input name="train3_line" type="text"/></div>
<div class="field"><label>区間 開始：</label>
<input name="train3_start" type="text"/></div>
<div class="field"><label>区間 終了：</label>
<input name="train3_end" type="text"/></div>
<div class="field"><label>定期代：</label>
<input name="train3_price" type="number"/></div>
</div></details>
  <details class="commute-section"><summary role="button">新区間（バス１） <span class="open-hint">タップして入力</span></summary><div class="commute-section-body"><div class="field">
<label>路線名：</label>
<input name="bus1_line" type="text"/></div>
<div class="field"><label>利用区間 開始：</label>
<input name="bus1_start" type="text"/></div>
<div class="field"><label>利用区間 終了：</label>
<input name="bus1_end" type="text"/></div>
<div class="field"><label>定期代：</label>
<input name="bus1_price" type="number"/></div>
</div></details>
  <details class="commute-section"><summary role="button">交通用具利用の場合 <span class="open-hint">タップして入力</span></summary><div class="commute-section-body"><div class="field">
<label class="radio-title">交通用具：</label>
<div class="radio-vertical">
<label><input name="vehicle_type" type="radio" value="bicycle"/> 自転車</label>
<label><input name="vehicle_type" type="radio" value="bike"/> バイク</label>
<label><input name="vehicle_type" type="radio" value="car"/> 乗用車</label>
</div>
<label>利用区間 開始：</label>
<input name="vehicle_start" type="text"/></div>
<div class="field"><label>利用区間 終了：</label>
<input name="vehicle_end" type="text"/></div>
<div class="field"><label>利用料金：</label>
<input name="vehicle_price" type="number"/></div>
</div></details>
  <h2 class="section-title">通勤定期代合計</h2><div class="field">
<label>合計金額：</label>
<input name="total_price" type="number" min="0" step="1" value="0" readonly aria-live="polite"/>
  <button type="button" class="btn secondary" id="calculate_commute_total">合計計算</button>
  <p class="note" id="commute_total_breakdown" aria-live="polite">各区間の金額を入力して「合計計算」を押してください。</p></div>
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
<script>
  (function(){
    const keys=['train1','train2','train3','bus1','vehicle'];
    const total=document.querySelector('input[name="total_price"]');
    const breakdown=document.getElementById('commute_total_breakdown');
    const button=document.getElementById('calculate_commute_total');
    function calculate(){
      let sum=0;
      const entries=[];
      for(const key of keys){
        const el=document.querySelector('input[name="'+key+'_price"]');
        if(!el) continue;
        const raw=el.value.trim();
        const n=raw===''?0:Number(raw);
        if(!Number.isSafeInteger(n)||n<0){
          el.setCustomValidity('0以上の整数を入力してください');el.reportValidity();
          total.value='';breakdown.textContent='金額を確認してください。';return false;
        }
        el.setCustomValidity('');sum+=n;
        if(raw!=='') entries.push(key.replace('train','電車').replace('bus','バス').replace('vehicle','交通用具')+'：'+n.toLocaleString('ja-JP')+'円');
      }
      if(!Number.isSafeInteger(sum)){total.value='';breakdown.textContent='合計金額が大きすぎます。';return false;}
      total.value=String(sum);
      breakdown.textContent=(entries.join(' ＋ ')||'入力金額なし')+' ＝ '+sum.toLocaleString('ja-JP')+'円';
      return true;
    }
    button.addEventListener('click',calculate);
    document.querySelectorAll('input[name$="_price"]').forEach(el=>{
      if(el.name==='total_price')return;
      el.min='0';el.step='1';el.addEventListener('input',()=>{total.value='';breakdown.textContent='金額が変更されました。「合計計算」を押してください。';el.setCustomValidity('');});
    });
    const form=button.closest('form');
    if(form)form.addEventListener('submit',e=>{if(!calculate())e.preventDefault();});
  })();
  </script><script>
(async function () {
  const select = document.getElementById('commute_approver');
  const message = document.getElementById('commute_approver_message');
  const submit = document.querySelector('form[action="/apply/commute/submit"] button[type="submit"]');
  if (submit) submit.disabled = true;
  try {
    const response = await fetch('/api/approvers', {credentials:'same-origin'});
    if (!response.ok) throw new Error('HTTP ' + response.status);
    const people = await response.json();
    if (!Array.isArray(people)) throw new Error('Invalid response');
    select.replaceChildren(new Option('承認者を選択してください', ''));
    for (const person of people) {
      if (typeof person.user_id === 'string' && person.user_id && typeof person.display_name === 'string') {
        select.add(new Option(person.display_name, person.user_id));
      }
    }
    if (select.options.length < 2) throw new Error('No approvers');
    select.disabled = false;
    if (submit) submit.disabled = false;
    message.textContent = '承認者を選択してください。';
  } catch (error) {
    select.replaceChildren(new Option('承認者を取得できません', ''));
    message.textContent = '承認者一覧を取得できません。画面を開き直してください。';
  }
})();
</script></body></html>
"""
    if address_request_id is not None:
        html = html.replace('name="residence" type="text"',
                            'name="residence" type="text" value="' + escape(residence, quote=True) + '"')
        html = html.replace('name="change_date" type="date"',
                            'name="change_date" type="date" value="' + escape(inherited_date, quote=True) + '"')
        html = html.replace('name="change_reason" type="radio" value="move"',
                            'name="change_reason" type="radio" value="move" checked')
    html = html.replace('__COMMUTE_CSRF__', escape(csrf_token, quote=True))
    html = html.replace('__ADDRESS_REQUEST_ID__', str(address_request_id or ''))
    return HTMLResponse(html, headers={"Cache-Control":"no-store"})

# /apply/bank
@router.get("/apply/bank", response_class=HTMLResponse)
async def apply_bank():
    return """
<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>給与・賞与振込口座届</title><link rel="stylesheet" href="/static/style.css"></head><body><main class="page"><header class="header"><div class="eyebrow">APPLICATION FORM</div><h1>給与・賞与振込口座届</h1><p class="sub">必要事項を入力してください。</p></header><section class="card"><form class="legacy-form" action="/apply/bank/submit" method="post"><div class="field"><input name="applicant_id" type="hidden" value="USER_ID_PLACEHOLDER"/>
<input name="apply_date" type="hidden" value="{NOW}"/>
<label>承認期限：</label>
<input name="approval_deadline" type="date"/></div>
<div class="field"><label>銀行名：</label>
<input name="bank_name" type="text"/></div>
<div class="field"><label>銀行コード：</label>
<input name="bank_code" type="text"/></div>
<div class="field"><label>支店名：</label>
<input name="branch_name" type="text"/></div>
<div class="field"><label>支店コード：</label>
<input name="branch_code" type="text"/></div>
<div class="field"><label>口座番号：</label>
<input name="account_number" type="text"/></div>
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


# /apply/late
@router.get("/apply/late", response_class=HTMLResponse)
async def apply_late():
    return """
<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>遅刻早退届</title><link rel="stylesheet" href="/static/style.css"></head><body><main class="page"><header class="header"><div class="eyebrow">APPLICATION FORM</div><h1>遅刻早退届</h1><p class="sub">必要事項を入力してください。</p></header><section class="card"><form class="legacy-form" action="/apply/late/submit" method="post"><div class="field"><input name="applicant_id" type="hidden" value="USER_ID_PLACEHOLDER"/>
<input name="apply_date" type="hidden" value="{NOW}"/>
<label>承認期限：</label>
<input name="approval_deadline" type="date"/></div>
<div class="field"><label class="radio-title">内容：</label>
<div class="radio-vertical">
<label><input name="type" type="radio" value="late"/> 遅刻</label>
<label><input name="type" type="radio" value="early"/> 早退</label>
</div>
<label>日時：</label>
<input name="datetime" type="datetime-local"/></div>
<div class="field"><label>理由：</label>
<textarea name="reason" rows="4"></textarea></div>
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


# /apply/holidaywork
@router.get("/apply/holidaywork", response_class=HTMLResponse)
async def apply_holidaywork():
    return """
<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>休日出勤申請</title><link rel="stylesheet" href="/static/style.css"></head><body><main class="page"><header class="header"><div class="eyebrow">APPLICATION FORM</div><h1>休日出勤申請</h1><p class="sub">必要事項を入力してください。</p></header><section class="card"><form class="legacy-form" action="/apply/holidaywork/submit" method="post"><div class="field">申請者（非表示） 
<input name="applicant_id" type="hidden" value="USER_ID_PLACEHOLDER"/>
 申請日（非表示） 
<input name="apply_date" type="hidden" value="{NOW}"/>
<label>承認期限：</label>
<input name="approval_deadline" type="date"/></div>
<div class="field"><label>休日出勤日：</label>
<input name="holiday_work_date" type="date"/></div>
<div class="field"><label>振替休日：</label>
<input name="substitute_holiday" type="date"/></div>
<div class="field"><label>休日出勤時の業務内容：</label>
<textarea name="holiday_work_detail" rows="3"></textarea></div>
<div class="field"><label>休日出勤の理由：</label>
<textarea name="holiday_work_reason" rows="4"></textarea></div>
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


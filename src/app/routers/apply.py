import secrets
from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from fastapi.responses import HTMLResponse

router = APIRouter()

# 休暇申請画面のみ変更。その他の申請画面は従来のままです。

# /apply
@router.get("/apply", response_class=HTMLResponse)
async def apply_top():
    return """<!doctype html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>申請メニュー</title><link rel="stylesheet" href="/static/style.css?v=20261219c">
</head><body><main class="page">
<header class="header"><div class="eyebrow">APPLICATION</div><h1>申請メニュー</h1><p class="sub">申請内容を選択してください。</p></header>
<nav class="menu" aria-label="申請メニュー">
        <a class="menu-link" href="/apply/leave"><span>休暇申請</span><span class="arrow" aria-hidden="true">›</span></a>
        <a class="menu-link" href="/apply/address"><span>住所変更申請</span><span class="arrow" aria-hidden="true">›</span></a>
        <a class="menu-link" href="/apply/name"><span>氏名変更申請</span><span class="arrow" aria-hidden="true">›</span></a>
        <a class="menu-link" href="/apply/commute"><span>通勤定期代変更届</span><span class="arrow" aria-hidden="true">›</span></a>
        <a class="menu-link" href="/apply/bank"><span>給与・賞与振込口座届</span><span class="arrow" aria-hidden="true">›</span></a>
        <a class="menu-link" href="/apply/late"><span>遅刻早退届</span><span class="arrow" aria-hidden="true">›</span></a>
        <a class="menu-link" href="/apply/holidaywork"><span>休日出勤申請</span><span class="arrow" aria-hidden="true">›</span></a>
        <a class="menu-link" href="/apply/my"><span>自分の申請一覧</span><span class="arrow" aria-hidden="true">›</span></a>
        <a class="menu-link" href="/apply/approvals"><span>承認待ち一覧</span><span class="arrow" aria-hidden="true">›</span></a>
</nav><div class="actions"><button class="btn secondary" type="button" onclick="window.close()">閉じる</button></div>
<p class="note">閉じるボタンが動作しない場合はブラウザの戻る操作をご利用ください。</p>
</main></body></html>"""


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
            <input type="hidden" name="csrf_token" value="__CSRF__">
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
                <div class="field">
                    <label for="leave_days">休暇日数</label>
                    <input type="number" id="leave_days" name="leave_days" min="0.5" max="365" step="0.5" required>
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
    // スマホのLINE WORKS内部ブラウザも考慮し、認証エラー時はログインリンクを表示する。
    (async () => {
        const select = document.getElementById('approver_id');
        const button = document.getElementById('submit_button');
        const message = document.getElementById('approver_message');
        select.disabled = true;
        button.disabled = true;
        try {
            const response = await fetch('/api/approvers', {
                credentials: 'same-origin',
                cache: 'no-store'
            });
            if (response.status === 401) {
                message.replaceChildren();
                message.append('ログインが必要です。 ');
                const link = document.createElement('a');
                link.href = '/auth/login';
                link.textContent = 'LINE WORKSでログイン';
                message.append(link);
                return;
            }
            if (!response.ok) throw new Error('HTTP ' + response.status);
            const approvers = await response.json();
            if (!Array.isArray(approvers)) throw new Error('Invalid response');
            select.replaceChildren(new Option('承認者を選択してください', ''));
            for (const person of approvers) {
                if (typeof person.user_id === 'string' &&
                    typeof person.display_name === 'string' &&
                    person.user_id && person.display_name) {
                    select.add(new Option(person.display_name, person.user_id));
                }
            }
            if (select.options.length <= 1) {
                message.textContent = '選択可能な承認者が登録されていません。';
                return;
            }
            select.disabled = false;
            button.disabled = false;
            message.textContent = '';
        } catch (error) {
            message.textContent = '承認者一覧を取得できません。再度画面を開いてください。';
        }
    })();
    </script>
    <script>
(function () {
  function initDates() {
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const deadline = new Date(today.getFullYear(), today.getMonth() + 3, 1);
    const lastDay = new Date(deadline.getFullYear(), deadline.getMonth() + 1, 0).getDate();
    deadline.setDate(Math.min(today.getDate(), lastDay));
    const fmt = d => [d.getFullYear(), String(d.getMonth() + 1).padStart(2, '0'), String(d.getDate()).padStart(2, '0')].join('-');
    document.querySelectorAll('input[type="date"]').forEach(input => {
      if (!input.value) input.value = fmt(input.name === 'approval_deadline' ? deadline : today);
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initDates);
  else initDates();
})();
</script>
</body>
    </html>
    """
    return HTMLResponse(html.replace("__CSRF__", csrf_token), headers={"Cache-Control":"no-store"})


# /apply/address
@router.get("/apply/address", response_class=HTMLResponse)
async def apply_address():
    return """
    
        <html>
        <head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>住所変更申請</title><link rel="stylesheet" href="/static/style.css?v=20261219d"><style>
.legacy-form {width:100%;min-width:0;}
.legacy-form > br {display:none;}
.legacy-form > label:not(.radio-title) {display:block;font-weight:700;margin:18px 0 7px;}
.legacy-form > input:not([type="hidden"]):not([type="radio"]):not([type="checkbox"]),
.legacy-form > textarea {display:block;width:100%;min-width:0;max-width:100%;padding:12px;border:1px solid #cbd5e1;border-radius:10px;font:inherit;}
.legacy-form > input[type="checkbox"] {width:20px;height:20px;}
.legacy-form .radio-title {display:block;margin:18px 0 8px;font-weight:700;}
.legacy-form h3 {margin:24px 0 12px;padding-bottom:6px;border-bottom:1px solid #dbe5f1;}
.legacy-form button[type="submit"] {margin-top:24px;}
.card > a.btn {margin-top:14px;}
</style></head>
        <body><main class="page"><header class="header"><div class="eyebrow">APPLICATION</div><h1>住所変更申請</h1></header><section class="card">
            
            <form class="legacy-form" action="/apply/address/submit" method="post">
    
                <input type="hidden" name="applicant_id" value="USER_ID_PLACEHOLDER">
                <input type="hidden" name="apply_date" value="{NOW}">
    
                <label>承認期限：</label>
                <input type="date" name="approval_deadline"><br><br>
    
                <label>住所変更日：</label>
                <input type="date" name="change_date"><br><br>
    
                <label class="radio-title">住所形態：</label>
                <div class="radio-vertical">
                    <label><input type="radio" name="address_type" value="own"> 持ち家</label>
                    <label><input type="radio" name="address_type" value="rent"> 賃貸</label>
                    <label><input type="radio" name="address_type" value="parent"> 親元</label>
                    <label><input type="radio" name="address_type" value="company_house"> 社宅</label>
                    <label><input type="radio" name="address_type" value="company_contract"> 会社契約</label>
                </div>
    
                <label>通勤経路の変更：</label>
                <input type="checkbox" name="commute_change"><br><br>
    
                <label>最寄り駅：</label>
                <input type="text" name="nearest_station"><br><br>
    
                <label>新住所：</label><br>
                <textarea name="new_address" rows="3"></textarea><br><br>
    
                <label>旧住所：</label><br>
                <textarea name="old_address" rows="3"></textarea><br><br>
    
                <button class="btn primary" type="submit">申請する</button>
            </form>
    
            <br><br>
            <a class="btn secondary" href="/apply">申請メニューに戻る</a>
        <script>
(function () {
  function initDates() {
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const deadline = new Date(today.getFullYear(), today.getMonth() + 3, 1);
    const lastDay = new Date(deadline.getFullYear(), deadline.getMonth() + 1, 0).getDate();
    deadline.setDate(Math.min(today.getDate(), lastDay));
    const fmt = d => [d.getFullYear(), String(d.getMonth() + 1).padStart(2, '0'), String(d.getDate()).padStart(2, '0')].join('-');
    document.querySelectorAll('input[type="date"]').forEach(input => {
      if (!input.value) input.value = fmt(input.name === 'approval_deadline' ? deadline : today);
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initDates);
  else initDates();
})();
</script>
</section></main></body>
        </html>
        
    """


# /apply/name
@router.get("/apply/name", response_class=HTMLResponse)
async def apply_name():
    return """
    
        <html>
        <head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>氏名変更申請</title><link rel="stylesheet" href="/static/style.css?v=20261219d"><style>
.legacy-form {width:100%;min-width:0;}
.legacy-form > br {display:none;}
.legacy-form > label:not(.radio-title) {display:block;font-weight:700;margin:18px 0 7px;}
.legacy-form > input:not([type="hidden"]):not([type="radio"]):not([type="checkbox"]),
.legacy-form > textarea {display:block;width:100%;min-width:0;max-width:100%;padding:12px;border:1px solid #cbd5e1;border-radius:10px;font:inherit;}
.legacy-form > input[type="checkbox"] {width:20px;height:20px;}
.legacy-form .radio-title {display:block;margin:18px 0 8px;font-weight:700;}
.legacy-form h3 {margin:24px 0 12px;padding-bottom:6px;border-bottom:1px solid #dbe5f1;}
.legacy-form button[type="submit"] {margin-top:24px;}
.card > a.btn {margin-top:14px;}
</style></head>
        <body><main class="page"><header class="header"><div class="eyebrow">APPLICATION</div><h1>氏名変更申請</h1></header><section class="card">
            
            <form class="legacy-form" action="/apply/name/submit" method="post">
    
                <input type="hidden" name="applicant_id" value="USER_ID_PLACEHOLDER">
                <input type="hidden" name="apply_date" value="{NOW}">
    
                <label>承認期限：</label>
                <input type="date" name="approval_deadline"><br><br>
    
                <label>旧姓：</label>
                <input type="text" name="old_name"><br><br>
    
                <label>新姓：</label>
                <input type="text" name="new_name"><br><br>
    
                <label>変更理由：</label><br>
                <textarea name="reason" rows="4"></textarea><br><br>
    
                <label>変更日：</label>
                <input type="date" name="change_date"><br><br>
    
                <button class="btn primary" type="submit">申請する</button>
            </form>
    
            <br><br>
            <a class="btn secondary" href="/apply">申請メニューに戻る</a>
        <script>
(function () {
  function initDates() {
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const deadline = new Date(today.getFullYear(), today.getMonth() + 3, 1);
    const lastDay = new Date(deadline.getFullYear(), deadline.getMonth() + 1, 0).getDate();
    deadline.setDate(Math.min(today.getDate(), lastDay));
    const fmt = d => [d.getFullYear(), String(d.getMonth() + 1).padStart(2, '0'), String(d.getDate()).padStart(2, '0')].join('-');
    document.querySelectorAll('input[type="date"]').forEach(input => {
      if (!input.value) input.value = fmt(input.name === 'approval_deadline' ? deadline : today);
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initDates);
  else initDates();
})();
</script>
</section></main></body>
        </html>
        
    """


# /apply/commute
@router.get("/apply/commute", response_class=HTMLResponse)
async def apply_commute():
    return """
    
        <html>
        <head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>通勤定期代変更届</title><link rel="stylesheet" href="/static/style.css?v=20261219d"><style>
.legacy-form {width:100%;min-width:0;}
.legacy-form > br {display:none;}
.legacy-form > label:not(.radio-title) {display:block;font-weight:700;margin:18px 0 7px;}
.legacy-form > input:not([type="hidden"]):not([type="radio"]):not([type="checkbox"]),
.legacy-form > textarea {display:block;width:100%;min-width:0;max-width:100%;padding:12px;border:1px solid #cbd5e1;border-radius:10px;font:inherit;}
.legacy-form > input[type="checkbox"] {width:20px;height:20px;}
.legacy-form .radio-title {display:block;margin:18px 0 8px;font-weight:700;}
.legacy-form h3 {margin:24px 0 12px;padding-bottom:6px;border-bottom:1px solid #dbe5f1;}
.legacy-form button[type="submit"] {margin-top:24px;}
.card > a.btn {margin-top:14px;}
</style></head>
        <body><main class="page"><header class="header"><div class="eyebrow">APPLICATION</div><h1>通勤定期代変更届</h1></header><section class="card">
            
            <form class="legacy-form" action="/apply/commute/submit" method="post">
    
                <input type="hidden" name="applicant_id" value="USER_ID_PLACEHOLDER">
                <input type="hidden" name="apply_date" value="{NOW}">
    
                <label>承認期限：</label>
                <input type="date" name="approval_deadline"><br><br>
    
                <label>居住地：</label>
                <input type="text" name="residence"><br><br>
    
                <label>変更日：</label>
                <input type="date" name="change_date"><br><br>
    
                <label class="radio-title">変更理由：</label>
                <div class="radio-vertical">
                    <label><input type="radio" name="change_reason" value="move"> 転居</label>
                    <label><input type="radio" name="change_reason" value="transfer"> 転勤・異動</label>
                    <label><input type="radio" name="change_reason" value="office_move"> 事務所移転</label>
                    <label><input type="radio" name="change_reason" value="price_change"> 料金改定</label>
                    <label><input type="radio" name="change_reason" value="route_change"> 経路変更</label>
                    <label><input type="radio" name="change_reason" value="other"> その他</label>
                </div>
    
                <label>その他（理由詳細）：</label>
                <input type="text" name="reason_other"><br><br>
    
                <h3>新区間（電車１）</h3>
                <label>路線名：</label>
                <input type="text" name="train1_line"><br><br>
    
                <label>区間 開始：</label>
                <input type="text" name="train1_start"><br><br>
    
                <label>区間 終了：</label>
                <input type="text" name="train1_end"><br><br>
    
                <label>定期代：</label>
                <input type="number" name="train1_price"><br><br>
    
                <h3>新区間（電車２）</h3>
                <label>路線名：</label>
                <input type="text" name="train2_line"><br><br>
    
                <label>区間 開始：</label>
                <input type="text" name="train2_start"><br><br>
    
                <label>区間 終了：</label>
                <input type="text" name="train2_end"><br><br>
    
                <label>定期代：</label>
                <input type="number" name="train2_price"><br><br>
    
                <h3>新区間（電車３）</h3>
                <label>路線名：</label>
                <input type="text" name="train3_line"><br><br>
    
                <label>区間 開始：</label>
                <input type="text" name="train3_start"><br><br>
    
                <label>区間 終了：</label>
                <input type="text" name="train3_end"><br><br>
    
                <label>定期代：</label>
                <input type="number" name="train3_price"><br><br>
    
                <h3>新区間（バス１）</h3>
                <label>路線名：</label>
                <input type="text" name="bus1_line"><br><br>
    
                <label>利用区間 開始：</label>
                <input type="text" name="bus1_start"><br><br>
    
                <label>利用区間 終了：</label>
                <input type="text" name="bus1_end"><br><br>
    
                <label>定期代：</label>
                <input type="number" name="bus1_price"><br><br>
    
                <h3>交通用具利用の場合</h3>
                <label class="radio-title">交通用具：</label>
                <div class="radio-vertical">
                    <label><input type="radio" name="vehicle_type" value="bicycle"> 自転車</label>
                    <label><input type="radio" name="vehicle_type" value="bike"> バイク</label>
                    <label><input type="radio" name="vehicle_type" value="car"> 乗用車</label>
                </div>
    
                <label>利用区間 開始：</label>
                <input type="text" name="vehicle_start"><br><br>
    
                <label>利用区間 終了：</label>
                <input type="text" name="vehicle_end"><br><br>
    
                <label>利用料金：</label>
                <input type="number" name="vehicle_price"><br><br>
    
                <h3>通勤定期代合計</h3>
                <label>合計金額：</label>
                <input type="number" name="total_price"><br><br>
    
                <button class="btn primary" type="submit">申請する</button>
            </form>
    
            <br><br>
            <a class="btn secondary" href="/apply">申請メニューに戻る</a>
        <script>
(function () {
  function initDates() {
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const deadline = new Date(today.getFullYear(), today.getMonth() + 3, 1);
    const lastDay = new Date(deadline.getFullYear(), deadline.getMonth() + 1, 0).getDate();
    deadline.setDate(Math.min(today.getDate(), lastDay));
    const fmt = d => [d.getFullYear(), String(d.getMonth() + 1).padStart(2, '0'), String(d.getDate()).padStart(2, '0')].join('-');
    document.querySelectorAll('input[type="date"]').forEach(input => {
      if (!input.value) input.value = fmt(input.name === 'approval_deadline' ? deadline : today);
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initDates);
  else initDates();
})();
</script>
</section></main></body>
        </html>
        
    """


# /apply/bank
@router.get("/apply/bank", response_class=HTMLResponse)
async def apply_bank():
    return """
    
        <html>
        <head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>給与・賞与振込口座届</title><link rel="stylesheet" href="/static/style.css?v=20261219d"><style>
.legacy-form {width:100%;min-width:0;}
.legacy-form > br {display:none;}
.legacy-form > label:not(.radio-title) {display:block;font-weight:700;margin:18px 0 7px;}
.legacy-form > input:not([type="hidden"]):not([type="radio"]):not([type="checkbox"]),
.legacy-form > textarea {display:block;width:100%;min-width:0;max-width:100%;padding:12px;border:1px solid #cbd5e1;border-radius:10px;font:inherit;}
.legacy-form > input[type="checkbox"] {width:20px;height:20px;}
.legacy-form .radio-title {display:block;margin:18px 0 8px;font-weight:700;}
.legacy-form h3 {margin:24px 0 12px;padding-bottom:6px;border-bottom:1px solid #dbe5f1;}
.legacy-form button[type="submit"] {margin-top:24px;}
.card > a.btn {margin-top:14px;}
</style></head>
        <body><main class="page"><header class="header"><div class="eyebrow">APPLICATION</div><h1>給与・賞与振込口座届</h1></header><section class="card">
            
            <form class="legacy-form" action="/apply/bank/submit" method="post">
    
                <input type="hidden" name="applicant_id" value="USER_ID_PLACEHOLDER">
                <input type="hidden" name="apply_date" value="{NOW}">
    
                <label>承認期限：</label>
                <input type="date" name="approval_deadline"><br><br>
    
                <label>銀行名：</label>
                <input type="text" name="bank_name"><br><br>
    
                <label>銀行コード：</label>
                <input type="text" name="bank_code"><br><br>
    
                <label>支店名：</label>
                <input type="text" name="branch_name"><br><br>
    
                <label>支店コード：</label>
                <input type="text" name="branch_code"><br><br>
    
                <label>口座番号：</label>
                <input type="text" name="account_number"><br><br>
    
                <button class="btn primary" type="submit">申請する</button>
            </form>
    
            <br><br>
            <a class="btn secondary" href="/apply">申請メニューに戻る</a>
        <script>
(function () {
  function initDates() {
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const deadline = new Date(today.getFullYear(), today.getMonth() + 3, 1);
    const lastDay = new Date(deadline.getFullYear(), deadline.getMonth() + 1, 0).getDate();
    deadline.setDate(Math.min(today.getDate(), lastDay));
    const fmt = d => [d.getFullYear(), String(d.getMonth() + 1).padStart(2, '0'), String(d.getDate()).padStart(2, '0')].join('-');
    document.querySelectorAll('input[type="date"]').forEach(input => {
      if (!input.value) input.value = fmt(input.name === 'approval_deadline' ? deadline : today);
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initDates);
  else initDates();
})();
</script>
</section></main></body>
        </html>
        
    """


# /apply/late
@router.get("/apply/late", response_class=HTMLResponse)
async def apply_late():
    return """
    
        <html>
        <head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>遅刻早退届</title><link rel="stylesheet" href="/static/style.css?v=20261219d"><style>
.legacy-form {width:100%;min-width:0;}
.legacy-form > br {display:none;}
.legacy-form > label:not(.radio-title) {display:block;font-weight:700;margin:18px 0 7px;}
.legacy-form > input:not([type="hidden"]):not([type="radio"]):not([type="checkbox"]),
.legacy-form > textarea {display:block;width:100%;min-width:0;max-width:100%;padding:12px;border:1px solid #cbd5e1;border-radius:10px;font:inherit;}
.legacy-form > input[type="checkbox"] {width:20px;height:20px;}
.legacy-form .radio-title {display:block;margin:18px 0 8px;font-weight:700;}
.legacy-form h3 {margin:24px 0 12px;padding-bottom:6px;border-bottom:1px solid #dbe5f1;}
.legacy-form button[type="submit"] {margin-top:24px;}
.card > a.btn {margin-top:14px;}
</style></head>
        <body><main class="page"><header class="header"><div class="eyebrow">APPLICATION</div><h1>遅刻早退届</h1></header><section class="card">
            
            <form class="legacy-form" action="/apply/late/submit" method="post">
    
                <input type="hidden" name="applicant_id" value="USER_ID_PLACEHOLDER">
                <input type="hidden" name="apply_date" value="{NOW}">
    
                <label>承認期限：</label>
                <input type="date" name="approval_deadline"><br><br>
    
                <label class="radio-title">内容：</label>
                <div class="radio-vertical">
                    <label><input type="radio" name="type" value="late"> 遅刻</label>
                    <label><input type="radio" name="type" value="early"> 早退</label>
                </div>
    
                <label>日時：</label>
                <input type="datetime-local" name="datetime"><br><br>
    
                <label>理由：</label><br>
                <textarea name="reason" rows="4"></textarea><br><br>
    
                <button class="btn primary" type="submit">申請する</button>
            </form>
    
            <br><br>
            <a class="btn secondary" href="/apply">申請メニューに戻る</a>
        <script>
(function () {
  function initDates() {
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const deadline = new Date(today.getFullYear(), today.getMonth() + 3, 1);
    const lastDay = new Date(deadline.getFullYear(), deadline.getMonth() + 1, 0).getDate();
    deadline.setDate(Math.min(today.getDate(), lastDay));
    const fmt = d => [d.getFullYear(), String(d.getMonth() + 1).padStart(2, '0'), String(d.getDate()).padStart(2, '0')].join('-');
    document.querySelectorAll('input[type="date"]').forEach(input => {
      if (!input.value) input.value = fmt(input.name === 'approval_deadline' ? deadline : today);
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initDates);
  else initDates();
})();
</script>
</section></main></body>
        </html>
        
    """


# /apply/holidaywork
@router.get("/apply/holidaywork", response_class=HTMLResponse)
async def apply_holidaywork():
    return """
    
        <html>
        <head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>休日出勤申請</title><link rel="stylesheet" href="/static/style.css?v=20261219d"><style>
.legacy-form {width:100%;min-width:0;}
.legacy-form > br {display:none;}
.legacy-form > label:not(.radio-title) {display:block;font-weight:700;margin:18px 0 7px;}
.legacy-form > input:not([type="hidden"]):not([type="radio"]):not([type="checkbox"]),
.legacy-form > textarea {display:block;width:100%;min-width:0;max-width:100%;padding:12px;border:1px solid #cbd5e1;border-radius:10px;font:inherit;}
.legacy-form > input[type="checkbox"] {width:20px;height:20px;}
.legacy-form .radio-title {display:block;margin:18px 0 8px;font-weight:700;}
.legacy-form h3 {margin:24px 0 12px;padding-bottom:6px;border-bottom:1px solid #dbe5f1;}
.legacy-form button[type="submit"] {margin-top:24px;}
.card > a.btn {margin-top:14px;}
</style></head>
        <body><main class="page"><header class="header"><div class="eyebrow">APPLICATION</div><h1>休日出勤申請</h1></header><section class="card">
            
    
            <form class="legacy-form" action="/apply/holidaywork/submit" method="post">
    
                <!-- 申請者（非表示） -->
                <input type="hidden" name="applicant_id" value="USER_ID_PLACEHOLDER">
    
                <!-- 申請日（非表示） -->
                <input type="hidden" name="apply_date" value="{NOW}">
    
                <label>承認期限：</label>
                <input type="date" name="approval_deadline"><br><br>
    
                <label>休日出勤日：</label>
                <input type="date" name="holiday_work_date"><br><br>
    
                <label>振替休日：</label>
                <input type="date" name="substitute_holiday"><br><br>
    
                <label>休日出勤時の業務内容：</label><br>
                <textarea name="holiday_work_detail" rows="3"></textarea><br><br>
    
                <label>休日出勤の理由：</label><br>
                <textarea name="holiday_work_reason" rows="4"></textarea><br><br>
    
                <button class="btn primary" type="submit">申請する</button>
            </form>
    
            <br><br>
            <a class="btn secondary" href="/apply">申請メニューに戻る</a>
        <script>
(function () {
  function initDates() {
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const deadline = new Date(today.getFullYear(), today.getMonth() + 3, 1);
    const lastDay = new Date(deadline.getFullYear(), deadline.getMonth() + 1, 0).getDate();
    deadline.setDate(Math.min(today.getDate(), lastDay));
    const fmt = d => [d.getFullYear(), String(d.getMonth() + 1).padStart(2, '0'), String(d.getDate()).padStart(2, '0')].join('-');
    document.querySelectorAll('input[type="date"]').forEach(input => {
      if (!input.value) input.value = fmt(input.name === 'approval_deadline' ? deadline : today);
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initDates);
  else initDates();
})();
</script>
</section></main></body>
        </html>
        
    """


from html import escape
from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter()

MENU = [
    ('leave', '休暇申請'), ('address', '住所変更申請'),
    ('name', '氏名変更申請'), ('commute', '通勤定期代変更届'),
    ('bank', '給与・賞与振込口座届'), ('late', '遅刻早退届'),
    ('holidaywork', '休日出勤申請'),
]

# 既存のname属性とPOST先は維持します。
FIELDS = {
    'leave': [
        ('承認期限', 'approval_deadline', 'date'),
        ('休暇種類', 'leave_type', 'radio', [('paid','有給休暇'), ('summer','夏季休暇'), ('special','特別休暇'), ('absence','欠勤')]),
        ('休暇日', 'leave_date', 'date'), ('休暇日数', 'leave_days', 'number'),
        ('理由', 'reason', 'textarea'),
    ],
    'address': [
        ('承認期限','approval_deadline','date'), ('住所変更日','change_date','date'),
        ('住所形態','address_type','radio',[('own','持ち家'),('rent','賃貸'),('parent','親元'),('company_house','社宅'),('company_contract','会社契約')]),
        ('通勤経路の変更','commute_change','checkbox'), ('最寄り駅','nearest_station','text'),
        ('新住所','new_address','textarea'), ('旧住所','old_address','textarea'),
    ],
    'name': [
        ('承認期限','approval_deadline','date'),('旧姓','old_name','text'),('新姓','new_name','text'),
        ('変更理由','reason','textarea'),('変更日','change_date','date'),
    ],
    'commute': [
        ('承認期限','approval_deadline','date'),('居住地','residence','text'),('変更日','change_date','date'),
        ('変更理由','change_reason','radio',[('move','転居'),('transfer','転勤・異動'),('office_move','事務所移転'),('price_change','料金改定'),('route_change','経路変更'),('other','その他')]),
        ('その他（理由詳細）','reason_other','text'),
    ],
    'bank': [
        ('承認期限','approval_deadline','date'),('銀行名','bank_name','text'),('銀行コード','bank_code','text'),
        ('支店名','branch_name','text'),('支店コード','branch_code','text'),('口座番号','account_number','text'),
    ],
    'late': [
        ('承認期限','approval_deadline','date'),('内容','type','radio',[('late','遅刻'),('early','早退')]),
        ('日時','datetime','datetime-local'),('理由','reason','textarea'),
    ],
    'holidaywork': [
        ('承認期限','approval_deadline','date'),('休日出勤日','holiday_work_date','date'),
        ('振替休日','substitute_holiday','date'),('休日出勤時の業務内容','holiday_work_detail','textarea'),
        ('休日出勤の理由','holiday_work_reason','textarea'),
    ],
}
for prefix, title in [('train1','新区間（電車１）'),('train2','新区間（電車２）'),('train3','新区間（電車３）'),('bus1','新区間（バス１）')]:
    FIELDS['commute'].append((title,'','section'))
    FIELDS['commute'].extend([
        ('路線名',prefix+'_line','text'),('区間 開始',prefix+'_start','text'),
        ('区間 終了',prefix+'_end','text'),('定期代',prefix+'_price','number'),
    ])
FIELDS['commute'].extend([
    ('交通用具利用の場合','','section'),
    ('交通用具','vehicle_type','radio',[('bicycle','自転車'),('bike','バイク'),('car','乗用車')]),
    ('利用区間 開始','vehicle_start','text'),('利用区間 終了','vehicle_end','text'),
    ('利用料金','vehicle_price','number'),('通勤定期代合計','','section'),
    ('合計金額','total_price','number'),
])

APPROVER_SCRIPT = r"""
<script>
(async () => {
    const select = document.getElementById('approver_id');
    const submit = document.getElementById('submit_button');
    const message = document.getElementById('approver_message');
    try {
        const response = await fetch('/api/approvers', {
            credentials: 'same-origin'
        });
        if (!response.ok) throw new Error('HTTP ' + response.status);
        const approvers = await response.json();
        if (!Array.isArray(approvers)) throw new Error('不正なレスポンス');
        select.replaceChildren(new Option('承認者を選択してください', ''));
        for (const person of approvers) {
            if (typeof person.user_id === 'string' && typeof person.display_name === 'string') {
                select.add(new Option(person.display_name, person.user_id));
            }
        }
        if (select.options.length < 2) throw new Error('承認者が未登録です');
        select.disabled = false;
        submit.disabled = false;
        message.textContent = '';
    } catch (error) {
        select.replaceChildren(new Option('承認者一覧を取得できません', ''));
        message.textContent = '承認者一覧を取得できません。管理者に確認してください。';
    }
})();
</script>
"""


def render_field(item):
    label, name, kind, *other = item
    if kind == 'section':
        return f'<h2 class="section-title">{escape(label)}</h2>'
    if kind == 'radio':
        choices = ''.join(
            f'<label class="choice"><input type="radio" name="{name}" value="{value}">{escape(text)}</label>'
            for value, text in other[0]
        )
        return f'<div class="field" role="group" aria-label="{escape(label)}"><span>{escape(label)}</span><div class="choices">{choices}</div></div>'
    if kind == 'checkbox':
        return f'<div class="field"><label class="choice"><input type="checkbox" name="{name}">{escape(label)}</label></div>'
    if kind == 'textarea':
        control = f'<textarea id="{name}" name="{name}" rows="4"></textarea>'
    else:
        attrs = ' min="0.5" step="0.5"' if name == 'leave_days' else ''
        control = f'<input id="{name}" name="{name}" type="{kind}"{attrs}>'
    return f'<div class="field"><label for="{name}">{escape(label)}</label>{control}</div>'


def layout(title, body, script=''):
    return f"""<!doctype html>
<html lang="ja">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{escape(title)}</title>
    <link rel="stylesheet" href="/static/style.css">
</head>
<body>
<main class="page">
<header class="header"><div class="eyebrow">APPLICATION</div><h1>{escape(title)}</h1></header>
{body}
</main>
{script}
</body>
</html>"""


@router.get('/apply', response_class=HTMLResponse)
def apply_top():
    links = ''.join(
        f'<a class="menu-link" href="/apply/{slug}">{escape(title)}　›</a>'
        for slug, title in MENU
    )
    links += '<a class="menu-link" href="/apply/my">自分の申請一覧　›</a>'
    links += '<a class="menu-link" href="/apply/approvals">承認待ち一覧　›</a>'
    return layout('申請メニュー', f'<div class="menu">{links}</div>')


def form_page(slug, title):
    fields = ''
    if slug == 'leave':
        fields += """<div class="field">
<label for="approver_id">承認者</label>
<select id="approver_id" name="approver_id" required disabled>
<option value="">承認者を読み込み中...</option>
</select>
<p id="approver_message" class="note" aria-live="polite"></p>
</div>"""
    fields += '\n'.join(render_field(item) for item in FIELDS[slug])
    disabled = ' disabled' if slug == 'leave' else ''
    content = f"""<section class="card">
<form method="post" action="/apply/{slug}/submit">
{fields}
<div class="actions">
<button class="btn primary" type="submit" id="submit_button"{disabled}>申請する</button>
<a class="btn secondary" href="/apply">申請メニューに戻る</a>
</div>
</form>
</section>"""
    if slug == 'leave':
        content += '<p class="note">申請者IDはOAuthセッションから取得します。申請登録API・CSRF対策は別途実装が必要です。</p>'
        content += '<a class="btn secondary" href="/apply/my">自分の申請一覧</a>'
    return layout(title, content, APPROVER_SCRIPT if slug == 'leave' else '')


@router.get('/apply/leave', response_class=HTMLResponse)
def apply_leave(): return form_page('leave', '休暇申請')

@router.get('/apply/address', response_class=HTMLResponse)
def apply_address(): return form_page('address', '住所変更申請')

@router.get('/apply/name', response_class=HTMLResponse)
def apply_name(): return form_page('name', '氏名変更申請')

@router.get('/apply/commute', response_class=HTMLResponse)
def apply_commute(): return form_page('commute', '通勤定期代変更届')

@router.get('/apply/bank', response_class=HTMLResponse)
def apply_bank(): return form_page('bank', '給与・賞与振込口座届')

@router.get('/apply/late', response_class=HTMLResponse)
def apply_late(): return form_page('late', '遅刻早退届')

@router.get('/apply/holidaywork', response_class=HTMLResponse)
def apply_holidaywork(): return form_page('holidaywork', '休日出勤申請')

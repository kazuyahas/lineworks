"""申請フォームのタイトルをサーバー側で統一し、共通JSを追加する。"""
import re
from html import escape
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

FORMS = (
    (re.compile(r'^/apply/leave(?:/|$)'), '休暇申請', 'LEAVE REQUEST'),
    (re.compile(r'^/apply/address(?:/|$)'), '住所変更申請', 'ADDRESS CHANGE REQUEST'),
    (re.compile(r'^/apply/(?:name-change|name)(?:/|$)'), '氏名変更申請', 'NAME CHANGE REQUEST'),
    (re.compile(r'^/apply/commute(?:/|$)'), '通勤定期代変更届', 'COMMUTING EXPENSE CHANGE'),
    (re.compile(r'^/apply/bank(?:/|$)'), '給与・賞与振込口座届', 'BANK ACCOUNT CHANGE'),
    (re.compile(r'^/apply/late-early(?:/|$)'), '遅刻・早退届', 'LATE ARRIVAL / EARLY LEAVE'),
    (re.compile(r'^/apply/holidaywork(?:/|$)'), '休日出勤申請', 'HOLIDAY WORK REQUEST'),
)

# Edit routes may contain a request number. Do not alter completion, approvals, or list pages.
def form_title(path):
    if any(part in path for part in ('/complete','/approvals','/withdraw','/decision','/undo')):
        return None
    for pattern, japanese, english in FORMS:
        if pattern.match(path):
            edit=bool(re.search(r'/edit/?$',path))
            return (japanese + ('の編集' if edit else ''), english)
    return None

def normalize_heading(html, title, english):
    # Require a POST form; avoid changing unrelated GET/confirmation pages.
    if not re.search(r'<form\b[^>]*\bmethod=["\']post["\']',html,re.I):
        return html
    title=escape(title);english=escape(english)
    # Remove the old header, if one exists. Preserve other header content outside the form.
    header_match=re.search(r'<header\b[^>]*class=["\'][^"\']*\bheader\b[^"\']*["\'][^>]*>.*?</header>',html,re.I|re.S)
    new_header=f'<header class="header unified-form-header"><div class="eyebrow">{english}</div><h1>{title}</h1></header>'
    if header_match:
        html=html[:header_match.start()]+new_header+html[header_match.end():]
    else:
        html,n=re.subn(r'(<main\b[^>]*>)',lambda m:m.group(1)+new_header,html,count=1,flags=re.I)
        if not n:return html
    # For legacy forms with a title inside the card, remove only the first direct h1 in that card.
    html=re.sub(r'(<(?:section|div)\b[^>]*class=["\'][^"\']*\bcard\b[^"\']*["\'][^>]*>\s*)<h1\b[^>]*>.*?</h1>',r'\1',html,count=1,flags=re.I|re.S)
    css='''<style id="unified-form-title-style">.unified-form-header{margin:0 0 18px!important;padding:0!important}.unified-form-header .eyebrow{font-size:.8rem!important;letter-spacing:.12em!important;color:#47749f!important;font-weight:750!important;margin-bottom:5px!important}.unified-form-header h1{font-size:clamp(1.4rem,4vw,1.9rem)!important;line-height:1.35!important;margin:0!important}main.page,body>main{max-width:900px;margin-inline:auto}</style>'''
    html=html.replace('</head>',css+'</head>',1)
    return html

class DefaultApproverScriptMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        response=await call_next(request)
        path=request.url.path
        if (request.method!='GET' or not path.startswith('/apply/') or
            path.startswith(('/apply/my','/apply/approvals','/apply/admin/','/apply/hr/')) or
            response.status_code!=200 or 'text/html' not in response.headers.get('content-type','')):
            return response
        body=b''.join([chunk async for chunk in response.body_iterator])
        text=body.decode('utf-8')
        item=form_title(path)
        if item:text=normalize_heading(text,*item)
        tags=('<script defer src="/static/default_approver.js"></script>',
              '<script defer src="/static/form_title_ui.js?v=3"></script>')
        if '</body>' in text:
            for tag in tags:
                if tag not in text:text=text.replace('</body>',tag+'</body>',1)
        headers=dict(response.headers)
        for key in ('content-length','content-encoding','transfer-encoding'):
            headers.pop(key,None)
        return Response(content=text,status_code=response.status_code,headers=headers,media_type='text/html')

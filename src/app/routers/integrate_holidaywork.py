"""Run at repository root: python integrate_holidaywork.py. Backs up files before changes."""
from pathlib import Path
import shutil
import re
root=Path('src/app') if Path('src/app/routers').is_dir() else Path('app')
routers=root/'routers'
def patch(name, changes):
    path=routers/name
    s=path.read_text(encoding='utf-8')
    if "'holidaywork':" in s or name=='apply.py' and '@router.get("/apply/holidaywork"' not in s:
        print('SKIP already integrated:',path);return
    original=s
    for old,new in changes:
        if old not in s:raise RuntimeError(f'{path}: expected marker not found: {old[:90]}')
        s=s.replace(old,new,1)
    backup=path.with_suffix('.py.before_holidaywork')
    shutil.copy2(path,backup)
    path.write_text(s,encoding='utf-8')
    compile(s,str(path),'exec')
    print('UPDATED:',path,'backup:',backup)

patch('apply.py',[( '# /apply/holidaywork\n', '# /apply/holidaywork\n')]) if False else None
# Remove the obsolete placeholder route; keep the TOP menu link intact.
path=routers/'apply.py'
s=path.read_text(encoding='utf-8')
if '@router.get("/apply/holidaywork", response_class=HTMLResponse)' in s:
    marker='# /apply/holidaywork'
    pos=s.find(marker)
    if pos<0:raise RuntimeError('apply.py: placeholder marker missing')
    s=s[:pos].rstrip()+'\n'
    compile(s,str(path),'exec')
    shutil.copy2(path,path.with_suffix('.py.before_holidaywork'))
    path.write_text(s,encoding='utf-8')
    print('UPDATED:',path)

patch('application_list.py',[
 ("'late_early':'遅刻・早退届'", "'late_early':'遅刻・早退届','holidaywork':'休日出勤申請'"),
 ("'late_early':('late_early_requests'", "'holidaywork':('holidaywork_requests','r.holiday_work_date','NULL::text','NULL::numeric',\"CONCAT('勤務：',to_char(r.start_time,'HH24:MI'),'～',to_char(r.end_time,'HH24:MI'),' / 休憩：',r.break_minutes,'分 / 振替休日：',COALESCE(r.substitute_holiday::text,'なし'),' / 業務：',r.holiday_work_detail,' / 理由：',r.holiday_work_reason)\",'NULL::jsonb'),\n    'late_early':('late_early_requests'"),
 ("bank_csrf=request.session.get('bank_csrf')", "holiday_csrf=request.session.get('holidaywork_csrf')\n    if not holiday_csrf:\n        holiday_csrf=secrets.token_urlsafe(32);request.session['holidaywork_csrf']=holiday_csrf\n    bank_csrf=request.session.get('bank_csrf')"),
 ("elif typ=='late_early':\n            fields=", "elif typ=='holidaywork':\n            fields=f'<dt>休日出勤日</dt><dd>{h(r[\"target_date\"])}</dd><dt>申請内容</dt><dd>{h(r[\"details\"])}</dd>'\n        elif typ=='late_early':\n            fields="),
 ("elif typ=='late_early':\n                actions=", "elif typ=='holidaywork':\n                actions=(f'<a class=\"btn primary\" href=\"/apply/holidaywork/{rid}/edit\">編集する</a>'\n                    f'<form method=\"post\" action=\"/apply/holidaywork/{rid}/withdraw\" onsubmit=\"return confirm(\\\'取り下げますか？\\\')\">'\n                    f'<input type=\"hidden\" name=\"csrf_token\" value=\"{h(holiday_csrf)}\"><button class=\"btn secondary\">取り下げる</button></form>')\n            elif typ=='late_early':\n                actions=")
])
patch('application_approvals.py',[
 ("'late_early':'遅刻・早退届'", "'late_early':'遅刻・早退届','holidaywork':'休日出勤申請'"),
 ("'late_early':('late_early_requests','late_early_request_history')", "'late_early':('late_early_requests','late_early_request_history'),'holidaywork':('holidaywork_requests','holidaywork_request_history')"),
 ("'late_early':\"r.request_type::text", "'holidaywork':\"NULL::text AS subtype,r.holiday_work_date AS target_date,NULL::numeric AS leave_days,CONCAT('勤務：',to_char(r.start_time,'HH24:MI'),'～',to_char(r.end_time,'HH24:MI'),' / 休憩：',r.break_minutes,'分 / 振替休日：',COALESCE(r.substitute_holiday::text,'なし'),' / 業務：',r.holiday_work_detail,' / 理由：',r.holiday_work_reason) AS details,NULL::jsonb AS segments,NULL::numeric AS total_amount\",\n            'late_early':\"r.request_type::text"),
 ("elif typ=='late_early': detail=", "elif typ=='holidaywork': detail=f'<dt>休日出勤日</dt><dd>{target}</dd><dt>申請内容</dt><dd>{h(r[\"details\"])}</dd>'\n        elif typ=='late_early': detail=")
])
patch('hr_approved.py',[
 ("'bank':('給与・賞与振込口座届','bank_requests')", "'bank':('給与・賞与振込口座届','bank_requests'),'holidaywork':('休日出勤申請','holidaywork_requests')"),
 ("'bank_branch_code':'支店コード'", "'bank_branch_code':'支店コード','holiday_work_date':'休日出勤日','start_time':'開始時刻','end_time':'終了時刻','break_minutes':'休憩時間（分）','substitute_holiday':'振替休日','holiday_work_detail':'業務内容','holiday_work_reason':'休日出勤理由'")
])
# main.py: insert import and router registration without disturbing existing registrations.
path=root/'main.py';s=path.read_text(encoding='utf-8')
if 'holidaywork_workflow' not in s:
    s='from app.routers import holidaywork_workflow\n'+s
    marker='app.include_router(application_list.router)'
    if marker not in s:raise RuntimeError('main.py: application_list router registration missing')
    s=s.replace(marker,marker+'\napp.include_router(holidaywork_workflow.router)',1)
    compile(s,str(path),'exec')
    shutil.copy2(path,path.with_suffix('.py.before_holidaywork'))
    path.write_text(s,encoding='utf-8');print('UPDATED:',path)
print('Done. Review diffs and deploy after executing holidaywork_tables.sql.')

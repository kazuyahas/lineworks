"""申請メニュー。管理者にだけ承認者整備を表示する。"""
import os
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from app.routers.approver_maintenance import is_admin

router=APIRouter()

@router.get('/apply',response_class=HTMLResponse)
def apply_top(request:Request):
    uid=request.session.get('user_id')
    if not uid: return RedirectResponse('/auth/login',status_code=303)
    hr_ids={v.strip() for v in os.getenv('HR_USER_IDS','').split(',') if v.strip()}
    items=[('休暇申請','/apply/leave'),('住所変更申請','/apply/address'),('氏名変更申請','/apply/name-change'),('通勤定期代変更届','/apply/commute'),('給与・賞与振込口座届','/apply/bank'),('遅刻・早退届','/apply/late-early/new'),('休日出勤申請','/apply/holidaywork'),('自分の申請一覧','/apply/my'),('承認待ち一覧','/apply/approvals')]
    if str(uid) in hr_ids: items.append(('総務部 承認済み申請一覧','/apply/hr/approved'))
    if is_admin(uid): items.append(('承認者整備','/apply/admin/approvers'))
    links=''.join(f'<a class="menu-link" href="{url}"><span>{title}</span><span class="arrow" aria-hidden="true">›</span></a>' for title,url in items)
    html=f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>申請メニュー</title><link rel="stylesheet" href="/static/style.css"></head><body><main class="page"><header class="header"><div class="eyebrow">APPLICATION MENU</div><h1>申請メニュー</h1><p class="sub">申請する項目を選択してください。</p></header><section class="card"><nav class="menu" aria-label="申請メニュー">{links}</nav><div class="actions"><button class="btn secondary" type="button" onclick="window.close()">閉じる</button></div></section></main></body></html>'''
    return HTMLResponse(html,headers={'Cache-Control':'no-store'})

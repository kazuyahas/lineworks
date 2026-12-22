"""申請フォームに共通の承認者初期値JSとタイトル統一JSを追加。"""
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

class DefaultApproverScriptMiddleware(BaseHTTPMiddleware):
    async def dispatch(self,request,call_next):
        response=await call_next(request)
        path=request.url.path
        if (request.method!='GET' or not path.startswith('/apply/') or
            path.startswith(('/apply/my','/apply/approvals','/apply/admin/','/apply/hr/')) or
            response.status_code!=200 or 'text/html' not in response.headers.get('content-type','')):
            return response
        body=b''.join([chunk async for chunk in response.body_iterator])
        tags=(b'<script defer src="/static/default_approver.js"></script>',
              b'<script defer src="/static/form_title_ui.js?v=1"></script>')
        if b'</body>' in body:
            for tag in tags:
                if tag not in body:body=body.replace(b'</body>',tag+b'</body>',1)
        headers=dict(response.headers)
        for key in ('content-length','content-encoding','transfer-encoding'):
            headers.pop(key,None)
        return Response(content=body,status_code=response.status_code,headers=headers,media_type='text/html')

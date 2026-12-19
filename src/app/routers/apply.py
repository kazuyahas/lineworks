from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter()

# スマホ・PC共通の申請画面

# /apply
@router.get("/apply", response_class=HTMLResponse)
async def apply_top():
    return """
    <!DOCTYPE html>
    <html lang="ja">
     <head>
      <meta charset="utf-8"/>
      <meta content="width=device-width,initial-scale=1" name="viewport"/>
      <title>
       申請メニュー
      </title>
      <link href="/static/style.css" rel="stylesheet"/>
     </head>
     <body>
      <main class="page">
       <header class="header">
        <div class="eyebrow">
         APPLICATION
        </div>
        <h1>
         申請メニュー
        </h1>
        <p class="sub">
         申請内容を選択してください
        </p>
       </header>
       <div class="menu">
        <a class="menu-link" href="/apply/leave">
         <span>
          休暇申請
         </span>
         <span aria-hidden="true" class="arrow">
          ›
         </span>
        </a>
        <a class="menu-link" href="/apply/address">
         <span>
          住所変更申請
         </span>
         <span aria-hidden="true" class="arrow">
          ›
         </span>
        </a>
        <a class="menu-link" href="/apply/name">
         <span>
          氏名変更申請
         </span>
         <span aria-hidden="true" class="arrow">
          ›
         </span>
        </a>
        <a class="menu-link" href="/apply/commute">
         <span>
          通勤定期代変更届
         </span>
         <span aria-hidden="true" class="arrow">
          ›
         </span>
        </a>
        <a class="menu-link" href="/apply/bank">
         <span>
          給与・賞与振込口座届
         </span>
         <span aria-hidden="true" class="arrow">
          ›
         </span>
        </a>
        <a class="menu-link" href="/apply/late">
         <span>
          遅刻早退届
         </span>
         <span aria-hidden="true" class="arrow">
          ›
         </span>
        </a>
        <a class="menu-link" href="/apply/holidaywork">
         <span>
          休日出勤申請
         </span>
         <span aria-hidden="true" class="arrow">
          ›
         </span>
        </a>
       </div>
       <div class="actions">
        <button class="btn secondary" onclick="window.close()" type="button">
         閉じる
        </button>
       </div>
       <p class="note">
        ブラウザの仕様により「閉じる」が動作しない場合は、ブラウザの戻る操作をご利用ください。
       </p>
      </main>
     </body>
    </html>
    """


# /apply/leave
@router.get("/apply/leave", response_class=HTMLResponse)
async def apply_leave():
    return """
    <!DOCTYPE html>
    <html lang="ja">
     <head>
      <meta charset="utf-8"/>
      <meta content="width=device-width,initial-scale=1" name="viewport"/>
      <title>
       休暇申請
      </title>
      <link href="/static/style.css" rel="stylesheet"/>
     </head>
     <body>
      <main class="page">
       <header class="header">
        <div class="eyebrow">
         APPLICATION
        </div>
        <h1>
         休暇申請
        </h1>
        <p class="sub">
         必要事項を入力してください
        </p>
       </header>
       <div class="card">
        <form action="/apply/leave/submit" method="post">
         <input name="applicant_id" type="hidden" value="USER_ID_PLACEHOLDER"/>
         <input name="apply_date" type="hidden" value="{NOW}"/>
         <div class="field">
          <label for="approval_deadline">
           承認期限
          </label>
          <input id="approval_deadline" name="approval_deadline" type="date"/>
         </div>
         <div aria-label="休暇種類" class="field" role="group">
          <span>
           休暇種類
          </span>
          <div class="choices">
           <label class="choice">
            <input name="leave_type" type="radio" value="paid"/>
            <span>
             有給休暇
            </span>
           </label>
           <label class="choice">
            <input name="leave_type" type="radio" value="summer"/>
            <span>
             夏季休暇
            </span>
           </label>
           <label class="choice">
            <input name="leave_type" type="radio" value="special"/>
            <span>
             特別休暇
            </span>
           </label>
           <label class="choice">
            <input name="leave_type" type="radio" value="absence"/>
            <span>
             欠勤
            </span>
           </label>
          </div>
         </div>
         <div class="field">
          <label for="leave_date">
           休暇日
          </label>
          <input id="leave_date" name="leave_date" type="date"/>
         </div>
         <div class="field">
          <label for="leave_days">
           休暇日数
          </label>
          <input id="leave_days" min="1" name="leave_days" type="number"/>
         </div>
         <div class="field">
          <label for="reason">
           理由
          </label>
          <textarea id="reason" name="reason" rows="4"></textarea>
         </div>
         <div class="actions">
          <button class="btn primary" type="submit">
           申請する
          </button>
          <a class="btn secondary" href="/apply">
           申請メニューに戻る
          </a>
         </div>
        </form>
       </div>
      </main>
     </body>
    </html>
    """


# /apply/address
@router.get("/apply/address", response_class=HTMLResponse)
async def apply_address():
    return """
    <!DOCTYPE html>
    <html lang="ja">
     <head>
      <meta charset="utf-8"/>
      <meta content="width=device-width,initial-scale=1" name="viewport"/>
      <title>
       住所変更申請
      </title>
      <link href="/static/style.css" rel="stylesheet"/>
     </head>
     <body>
      <main class="page">
       <header class="header">
        <div class="eyebrow">
         APPLICATION
        </div>
        <h1>
         住所変更申請
        </h1>
        <p class="sub">
         必要事項を入力してください
        </p>
       </header>
       <div class="card">
        <form action="/apply/address/submit" method="post">
         <input name="applicant_id" type="hidden" value="USER_ID_PLACEHOLDER"/>
         <input name="apply_date" type="hidden" value="{NOW}"/>
         <div class="field">
          <label for="approval_deadline">
           承認期限
          </label>
          <input id="approval_deadline" name="approval_deadline" type="date"/>
         </div>
         <div class="field">
          <label for="change_date">
           住所変更日
          </label>
          <input id="change_date" name="change_date" type="date"/>
         </div>
         <div aria-label="住所形態" class="field" role="group">
          <span>
           住所形態
          </span>
          <div class="choices">
           <label class="choice">
            <input name="address_type" type="radio" value="own"/>
            <span>
             持ち家
            </span>
           </label>
           <label class="choice">
            <input name="address_type" type="radio" value="rent"/>
            <span>
             賃貸
            </span>
           </label>
           <label class="choice">
            <input name="address_type" type="radio" value="parent"/>
            <span>
             親元
            </span>
           </label>
           <label class="choice">
            <input name="address_type" type="radio" value="company_house"/>
            <span>
             社宅
            </span>
           </label>
           <label class="choice">
            <input name="address_type" type="radio" value="company_contract"/>
            <span>
             会社契約
            </span>
           </label>
          </div>
         </div>
         <div class="field">
          <label class="choice">
           <input name="commute_change" type="checkbox"/>
           <span>
            通勤経路の変更
           </span>
          </label>
         </div>
         <div class="field">
          <label for="nearest_station">
           最寄り駅
          </label>
          <input id="nearest_station" name="nearest_station" type="text"/>
         </div>
         <div class="field">
          <label for="new_address">
           新住所
          </label>
          <textarea id="new_address" name="new_address" rows="3"></textarea>
         </div>
         <div class="field">
          <label for="old_address">
           旧住所
          </label>
          <textarea id="old_address" name="old_address" rows="3"></textarea>
         </div>
         <div class="actions">
          <button class="btn primary" type="submit">
           申請する
          </button>
          <a class="btn secondary" href="/apply">
           申請メニューに戻る
          </a>
         </div>
        </form>
       </div>
      </main>
     </body>
    </html>
    """


# /apply/name
@router.get("/apply/name", response_class=HTMLResponse)
async def apply_name():
    return """
    <!DOCTYPE html>
    <html lang="ja">
     <head>
      <meta charset="utf-8"/>
      <meta content="width=device-width,initial-scale=1" name="viewport"/>
      <title>
       氏名変更申請
      </title>
      <link href="/static/style.css" rel="stylesheet"/>
     </head>
     <body>
      <main class="page">
       <header class="header">
        <div class="eyebrow">
         APPLICATION
        </div>
        <h1>
         氏名変更申請
        </h1>
        <p class="sub">
         必要事項を入力してください
        </p>
       </header>
       <div class="card">
        <form action="/apply/name/submit" method="post">
         <input name="applicant_id" type="hidden" value="USER_ID_PLACEHOLDER"/>
         <input name="apply_date" type="hidden" value="{NOW}"/>
         <div class="field">
          <label for="approval_deadline">
           承認期限
          </label>
          <input id="approval_deadline" name="approval_deadline" type="date"/>
         </div>
         <div class="field">
          <label for="old_name">
           旧姓
          </label>
          <input id="old_name" name="old_name" type="text"/>
         </div>
         <div class="field">
          <label for="new_name">
           新姓
          </label>
          <input id="new_name" name="new_name" type="text"/>
         </div>
         <div class="field">
          <label for="reason">
           変更理由
          </label>
          <textarea id="reason" name="reason" rows="4"></textarea>
         </div>
         <div class="field">
          <label for="change_date">
           変更日
          </label>
          <input id="change_date" name="change_date" type="date"/>
         </div>
         <div class="actions">
          <button class="btn primary" type="submit">
           申請する
          </button>
          <a class="btn secondary" href="/apply">
           申請メニューに戻る
          </a>
         </div>
        </form>
       </div>
      </main>
     </body>
    </html>
    """


# /apply/commute
@router.get("/apply/commute", response_class=HTMLResponse)
async def apply_commute():
    return """
    <!DOCTYPE html>
    <html lang="ja">
     <head>
      <meta charset="utf-8"/>
      <meta content="width=device-width,initial-scale=1" name="viewport"/>
      <title>
       通勤定期代変更届
      </title>
      <link href="/static/style.css" rel="stylesheet"/>
     </head>
     <body>
      <main class="page">
       <header class="header">
        <div class="eyebrow">
         APPLICATION
        </div>
        <h1>
         通勤定期代変更届
        </h1>
        <p class="sub">
         必要事項を入力してください
        </p>
       </header>
       <div class="card">
        <form action="/apply/commute/submit" method="post">
         <input name="applicant_id" type="hidden" value="USER_ID_PLACEHOLDER"/>
         <input name="apply_date" type="hidden" value="{NOW}"/>
         <div class="field">
          <label for="approval_deadline">
           承認期限
          </label>
          <input id="approval_deadline" name="approval_deadline" type="date"/>
         </div>
         <div class="field">
          <label for="residence">
           居住地
          </label>
          <input id="residence" name="residence" type="text"/>
         </div>
         <div class="field">
          <label for="change_date">
           変更日
          </label>
          <input id="change_date" name="change_date" type="date"/>
         </div>
         <div aria-label="変更理由" class="field" role="group">
          <span>
           変更理由
          </span>
          <div class="choices">
           <label class="choice">
            <input name="change_reason" type="radio" value="move"/>
            <span>
             転居
            </span>
           </label>
           <label class="choice">
            <input name="change_reason" type="radio" value="transfer"/>
            <span>
             転勤・異動
            </span>
           </label>
           <label class="choice">
            <input name="change_reason" type="radio" value="office_move"/>
            <span>
             事務所移転
            </span>
           </label>
           <label class="choice">
            <input name="change_reason" type="radio" value="price_change"/>
            <span>
             料金改定
            </span>
           </label>
           <label class="choice">
            <input name="change_reason" type="radio" value="route_change"/>
            <span>
             経路変更
            </span>
           </label>
           <label class="choice">
            <input name="change_reason" type="radio" value="other"/>
            <span>
             その他
            </span>
           </label>
          </div>
         </div>
         <div class="field">
          <label for="reason_other">
           その他（理由詳細）
          </label>
          <input id="reason_other" name="reason_other" type="text"/>
         </div>
         <h2 class="section-title">
          新区間（電車１）
         </h2>
         <div class="field">
          <label for="train1_line">
           路線名
          </label>
          <input id="train1_line" name="train1_line" type="text"/>
         </div>
         <div class="field">
          <label for="train1_start">
           区間 開始
          </label>
          <input id="train1_start" name="train1_start" type="text"/>
         </div>
         <div class="field">
          <label for="train1_end">
           区間 終了
          </label>
          <input id="train1_end" name="train1_end" type="text"/>
         </div>
         <div class="field">
          <label for="train1_price">
           定期代
          </label>
          <input id="train1_price" name="train1_price" type="number"/>
         </div>
         <h2 class="section-title">
          新区間（電車２）
         </h2>
         <div class="field">
          <label for="train2_line">
           路線名
          </label>
          <input id="train2_line" name="train2_line" type="text"/>
         </div>
         <div class="field">
          <label for="train2_start">
           区間 開始
          </label>
          <input id="train2_start" name="train2_start" type="text"/>
         </div>
         <div class="field">
          <label for="train2_end">
           区間 終了
          </label>
          <input id="train2_end" name="train2_end" type="text"/>
         </div>
         <div class="field">
          <label for="train2_price">
           定期代
          </label>
          <input id="train2_price" name="train2_price" type="number"/>
         </div>
         <h2 class="section-title">
          新区間（電車３）
         </h2>
         <div class="field">
          <label for="train3_line">
           路線名
          </label>
          <input id="train3_line" name="train3_line" type="text"/>
         </div>
         <div class="field">
          <label for="train3_start">
           区間 開始
          </label>
          <input id="train3_start" name="train3_start" type="text"/>
         </div>
         <div class="field">
          <label for="train3_end">
           区間 終了
          </label>
          <input id="train3_end" name="train3_end" type="text"/>
         </div>
         <div class="field">
          <label for="train3_price">
           定期代
          </label>
          <input id="train3_price" name="train3_price" type="number"/>
         </div>
         <h2 class="section-title">
          新区間（バス１）
         </h2>
         <div class="field">
          <label for="bus1_line">
           路線名
          </label>
          <input id="bus1_line" name="bus1_line" type="text"/>
         </div>
         <div class="field">
          <label for="bus1_start">
           利用区間 開始
          </label>
          <input id="bus1_start" name="bus1_start" type="text"/>
         </div>
         <div class="field">
          <label for="bus1_end">
           利用区間 終了
          </label>
          <input id="bus1_end" name="bus1_end" type="text"/>
         </div>
         <div class="field">
          <label for="bus1_price">
           定期代
          </label>
          <input id="bus1_price" name="bus1_price" type="number"/>
         </div>
         <h2 class="section-title">
          交通用具利用の場合
         </h2>
         <div aria-label="交通用具" class="field" role="group">
          <span>
           交通用具
          </span>
          <div class="choices">
           <label class="choice">
            <input name="vehicle_type" type="radio" value="bicycle"/>
            <span>
             自転車
            </span>
           </label>
           <label class="choice">
            <input name="vehicle_type" type="radio" value="bike"/>
            <span>
             バイク
            </span>
           </label>
           <label class="choice">
            <input name="vehicle_type" type="radio" value="car"/>
            <span>
             乗用車
            </span>
           </label>
          </div>
         </div>
         <div class="field">
          <label for="vehicle_start">
           利用区間 開始
          </label>
          <input id="vehicle_start" name="vehicle_start" type="text"/>
         </div>
         <div class="field">
          <label for="vehicle_end">
           利用区間 終了
          </label>
          <input id="vehicle_end" name="vehicle_end" type="text"/>
         </div>
         <div class="field">
          <label for="vehicle_price">
           利用料金
          </label>
          <input id="vehicle_price" name="vehicle_price" type="number"/>
         </div>
         <h2 class="section-title">
          通勤定期代合計
         </h2>
         <div class="field">
          <label for="total_price">
           合計金額
          </label>
          <input id="total_price" name="total_price" type="number"/>
         </div>
         <div class="actions">
          <button class="btn primary" type="submit">
           申請する
          </button>
          <a class="btn secondary" href="/apply">
           申請メニューに戻る
          </a>
         </div>
        </form>
       </div>
      </main>
     </body>
    </html>
    """


# /apply/bank
@router.get("/apply/bank", response_class=HTMLResponse)
async def apply_bank():
    return """
    <!DOCTYPE html>
    <html lang="ja">
     <head>
      <meta charset="utf-8"/>
      <meta content="width=device-width,initial-scale=1" name="viewport"/>
      <title>
       給与・賞与振込口座届
      </title>
      <link href="/static/style.css" rel="stylesheet"/>
     </head>
     <body>
      <main class="page">
       <header class="header">
        <div class="eyebrow">
         APPLICATION
        </div>
        <h1>
         給与・賞与振込口座届
        </h1>
        <p class="sub">
         必要事項を入力してください
        </p>
       </header>
       <div class="card">
        <form action="/apply/bank/submit" method="post">
         <input name="applicant_id" type="hidden" value="USER_ID_PLACEHOLDER"/>
         <input name="apply_date" type="hidden" value="{NOW}"/>
         <div class="field">
          <label for="approval_deadline">
           承認期限
          </label>
          <input id="approval_deadline" name="approval_deadline" type="date"/>
         </div>
         <div class="field">
          <label for="bank_name">
           銀行名
          </label>
          <input id="bank_name" name="bank_name" type="text"/>
         </div>
         <div class="field">
          <label for="bank_code">
           銀行コード
          </label>
          <input id="bank_code" name="bank_code" type="text"/>
         </div>
         <div class="field">
          <label for="branch_name">
           支店名
          </label>
          <input id="branch_name" name="branch_name" type="text"/>
         </div>
         <div class="field">
          <label for="branch_code">
           支店コード
          </label>
          <input id="branch_code" name="branch_code" type="text"/>
         </div>
         <div class="field">
          <label for="account_number">
           口座番号
          </label>
          <input id="account_number" name="account_number" type="text"/>
         </div>
         <div class="actions">
          <button class="btn primary" type="submit">
           申請する
          </button>
          <a class="btn secondary" href="/apply">
           申請メニューに戻る
          </a>
         </div>
        </form>
       </div>
      </main>
     </body>
    </html>
    """


# /apply/late
@router.get("/apply/late", response_class=HTMLResponse)
async def apply_late():
    return """
    <!DOCTYPE html>
    <html lang="ja">
     <head>
      <meta charset="utf-8"/>
      <meta content="width=device-width,initial-scale=1" name="viewport"/>
      <title>
       遅刻早退届
      </title>
      <link href="/static/style.css" rel="stylesheet"/>
     </head>
     <body>
      <main class="page">
       <header class="header">
        <div class="eyebrow">
         APPLICATION
        </div>
        <h1>
         遅刻早退届
        </h1>
        <p class="sub">
         必要事項を入力してください
        </p>
       </header>
       <div class="card">
        <form action="/apply/late/submit" method="post">
         <input name="applicant_id" type="hidden" value="USER_ID_PLACEHOLDER"/>
         <input name="apply_date" type="hidden" value="{NOW}"/>
         <div class="field">
          <label for="approval_deadline">
           承認期限
          </label>
          <input id="approval_deadline" name="approval_deadline" type="date"/>
         </div>
         <div aria-label="内容" class="field" role="group">
          <span>
           内容
          </span>
          <div class="choices">
           <label class="choice">
            <input name="type" type="radio" value="late"/>
            <span>
             遅刻
            </span>
           </label>
           <label class="choice">
            <input name="type" type="radio" value="early"/>
            <span>
             早退
            </span>
           </label>
          </div>
         </div>
         <div class="field">
          <label for="datetime">
           日時
          </label>
          <input id="datetime" name="datetime" type="datetime-local"/>
         </div>
         <div class="field">
          <label for="reason">
           理由
          </label>
          <textarea id="reason" name="reason" rows="4"></textarea>
         </div>
         <div class="actions">
          <button class="btn primary" type="submit">
           申請する
          </button>
          <a class="btn secondary" href="/apply">
           申請メニューに戻る
          </a>
         </div>
        </form>
       </div>
      </main>
     </body>
    </html>
    """


# /apply/holidaywork
@router.get("/apply/holidaywork", response_class=HTMLResponse)
async def apply_holidaywork():
    return """
    <!DOCTYPE html>
    <html lang="ja">
     <head>
      <meta charset="utf-8"/>
      <meta content="width=device-width,initial-scale=1" name="viewport"/>
      <title>
       休日出勤申請
      </title>
      <link href="/static/style.css" rel="stylesheet"/>
     </head>
     <body>
      <main class="page">
       <header class="header">
        <div class="eyebrow">
         APPLICATION
        </div>
        <h1>
         休日出勤申請
        </h1>
        <p class="sub">
         必要事項を入力してください
        </p>
       </header>
       <div class="card">
        <form action="/apply/holidaywork/submit" method="post">
         <input name="applicant_id" type="hidden" value="USER_ID_PLACEHOLDER"/>
         <input name="apply_date" type="hidden" value="{NOW}"/>
         <div class="field">
          <label for="approval_deadline">
           承認期限
          </label>
          <input id="approval_deadline" name="approval_deadline" type="date"/>
         </div>
         <div class="field">
          <label for="holiday_work_date">
           休日出勤日
          </label>
          <input id="holiday_work_date" name="holiday_work_date" type="date"/>
         </div>
         <div class="field">
          <label for="substitute_holiday">
           振替休日
          </label>
          <input id="substitute_holiday" name="substitute_holiday" type="date"/>
         </div>
         <div class="field">
          <label for="holiday_work_detail">
           休日出勤時の業務内容
          </label>
          <textarea id="holiday_work_detail" name="holiday_work_detail" rows="3"></textarea>
         </div>
         <div class="field">
          <label for="holiday_work_reason">
           休日出勤の理由
          </label>
          <textarea id="holiday_work_reason" name="holiday_work_reason" rows="4"></textarea>
         </div>
         <div class="actions">
          <button class="btn primary" type="submit">
           申請する
          </button>
          <a class="btn secondary" href="/apply">
           申請メニューに戻る
          </a>
         </div>
        </form>
       </div>
      </main>
     </body>
    </html>
    """


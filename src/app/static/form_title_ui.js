(function () {
  'use strict';
  const path=location.pathname;
  const forms=[
    [/^\/apply\/leave(?:\/|$)/,'休暇申請','LEAVE REQUEST'],
    [/^\/apply\/address(?:\/|$)/,'住所変更申請','ADDRESS CHANGE REQUEST'],
    [/^\/apply\/(?:name-change|name)(?:\/|$)/,'氏名変更申請','NAME CHANGE REQUEST'],
    [/^\/apply\/commute(?:\/|$)/,'通勤定期代変更届','COMMUTING EXPENSE CHANGE'],
    [/^\/apply\/bank(?:\/|$)/,'給与・賞与振込口座届','BANK ACCOUNT CHANGE'],
    [/^\/apply\/late-early(?:\/|$)/,'遅刻・早退届','LATE ARRIVAL / EARLY LEAVE'],
    [/^\/apply\/holidaywork(?:\/|$)/,'休日出勤申請','HOLIDAY WORK REQUEST']
  ];
  const match=forms.find(x=>x[0].test(path));if(!match)return;
  const form=document.querySelector('form[action*="/submit"],form[action$="/edit"]');
  if(!form)return;
  const edit=/\/edit\/?$/.test(path);
  const main=document.querySelector('main');if(!main)return;
  // Titles are now rendered server-side by DefaultApproverScriptMiddleware.
  if(path.startsWith('/apply/commute/')&&edit){
    const select=form.querySelector('select[name="reason"]');
    if(select){
      const options=[['転居','転居'],['転勤・異動','転勤・異動'],['事務所移転','事務所移転'],['料金改定','料金改定'],['経路変更','経路変更'],['その他','その他']];
      const saved=select.value;
      const box=document.createElement('fieldset');box.className='commute-reason-choices';
      const legend=document.createElement('legend');legend.textContent='変更理由';box.appendChild(legend);
      options.forEach(([value,label])=>{
        const row=document.createElement('label');row.style.cssText='display:inline-flex;align-items:center;gap:7px;margin:7px 16px 7px 0';
        const radio=document.createElement('input');radio.type='radio';radio.name='reason';radio.value=value;radio.style.width='auto';
        radio.checked=value===saved||(saved==='勤務地変更'&&value==='転勤・異動')||(saved==='運賃改定'&&value==='料金改定');
        row.append(radio,document.createTextNode(label));box.appendChild(row);
      });
      if(!box.querySelector('input:checked')){
        const other=box.querySelector('input[value="その他"]');if(other)other.checked=true;
      }
      const wrapper=select.closest('label');(wrapper||select).replaceWith(box);
    }
  }
  if(path.startsWith('/apply/late-early/')){
    const type=form.querySelectorAll('[name="request_type"]');
    const scheduled=form.querySelector('[name="scheduled_time"]');
    const actual=form.querySelector('[name="actual_time"]');
    if(scheduled&&actual){
      const initialDefaults=scheduled.value==='09:00'&&actual.value==='09:30';
      let automatic=initialDefaults;
      function sync(){
        const early=form.querySelector('[name="request_type"]:checked')?.value==='early';
        if(automatic){scheduled.value=early?'17:30':'09:00';actual.value=early?'17:00':'09:30';
          scheduled.dispatchEvent(new Event('input',{bubbles:true}));actual.dispatchEvent(new Event('input',{bubbles:true}));}
      }
      [scheduled,actual].forEach(el=>el.addEventListener('input',e=>{if(e.isTrusted)automatic=false;}));
      type.forEach(el=>el.addEventListener('change',sync));sync();
      const note=document.createElement('p');note.setAttribute('role','note');note.style.cssText='padding:12px;border-radius:9px;background:#fff7e6;color:#784b0b;font-weight:600';
      note.textContent='早退で12:00退勤の場合は午後半休申請、遅刻で13:00出勤の場合は午前半休申請に該当しないか確認してください。';
      form.querySelector('.late-note')?.insertAdjacentElement('afterend',note);
    }
  }
})();

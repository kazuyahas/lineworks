(function(){
  const form=document.querySelector('form[action^="/apply/bank/"]');
  if(!form)return;
  const field=n=>form.querySelector('[name="'+n+'"]');
  const bank=field('bank_code'),branch=field('branch_code'),bankName=field('bank_name'),branchName=field('branch_name');
  if(!bank||!branch||!bankName||!branchName)return;
  const message=document.createElement('p');message.className='note';message.setAttribute('role','status');
  branch.closest('label').insertAdjacentElement('afterend',message);
  let serial=0;
  async function query(url){
    const response=await fetch(url,{credentials:'same-origin',headers:{'Accept':'application/json'}});
    const data=await response.json();
    if(!response.ok)throw Error(data.detail||'検索に失敗しました');
    return data.name;
  }
  async function refresh(){
    const n=++serial,b=bank.value.trim(),c=branch.value.trim();
    message.textContent='';
    if(!/^\d{4}$/.test(b))return;
    message.textContent='銀行名を検索中…';
    try{
      const name=await query('/api/bank-lookup/banks/'+b);
      if(n!==serial)return;
      bankName.value=name;message.textContent='銀行名を自動設定しました。';
      if(!/^\d{3}$/.test(c))return;
      message.textContent='支店名を検索中…';
      const branchResult=await query('/api/bank-lookup/banks/'+b+'/branches/'+c);
      if(n!==serial)return;
      branchName.value=branchResult;message.textContent='銀行名・支店名を自動設定しました。';
    }catch(e){if(n===serial)message.textContent=(e.message||'検索できません')+'。名称は手入力できます。';}
  }
  for(const input of [bank,branch]){
    input.addEventListener('input',()=>{serial++;message.textContent='';});
    input.addEventListener('change',refresh);
    input.addEventListener('blur',refresh);
  }
  const button=document.createElement('button');button.type='button';button.className='btn secondary';button.textContent='銀行・支店名を検索';button.addEventListener('click',refresh);
  branch.closest('label').insertAdjacentElement('afterend',button);
})();

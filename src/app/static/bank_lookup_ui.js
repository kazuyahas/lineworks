(() => {
  'use strict';
  const get = name => document.querySelector(`input[name="${name}"]`);
  const bankCode = get('bank_code'), branchCode = get('branch_code');
  const bankName = get('bank_name'), branchName = get('branch_name');
  if (![bankCode, branchCode, bankName, branchName].every(Boolean)) return;
  const validBank = () => /^\d{4}$/.test(bankCode.value.trim());
  const validBranch = () => /^\d{3}$/.test(branchCode.value.trim());
  const status = document.createElement('p');
  status.className = 'note';
  status.setAttribute('aria-live', 'polite');
  branchName.closest('label').insertAdjacentElement('afterend', status);
  function sync() {
    const bankOK = validBank(), branchOK = validBranch();
    bankName.disabled = !bankOK;
    branchName.disabled = !(bankOK && branchOK);
    bankName.placeholder = bankOK ? '自動検索、または手入力' : '銀行コード4桁を先に入力';
    branchName.placeholder = bankOK && branchOK ? '自動検索、または手入力' : '銀行・支店コードを先に入力';
    if (!bankOK) {
      bankName.value = '';
      branchName.value = '';
    } else if (!branchOK) {
      branchName.value = '';
    }
  }
  async function lookup(type) {
    sync();
    if (!validBank() || (type === 'branch' && !validBranch())) return;
    const bc = bankCode.value.trim(), sc = branchCode.value.trim();
    const path = type === 'bank'
      ? `/api/bank-lookup/banks/${bc}`
      : `/api/bank-lookup/banks/${bc}/branches/${sc}`;
    const target = type === 'bank' ? bankName : branchName;
    try {
      status.textContent = '金融機関情報を検索中…';
      const response = await fetch(path, {credentials: 'same-origin', cache: 'no-store'});
      if (!response.ok) throw new Error('検索に失敗しました');
      const data = await response.json();
      if ((bc !== bankCode.value.trim()) || (type === 'branch' && sc !== branchCode.value.trim())) return;
      if (typeof data.name !== 'string' || !data.name.trim()) throw new Error('名称を取得できません');
      target.value = data.name.trim();
      status.textContent = '';
    } catch (error) {
      status.textContent = `${type === 'bank' ? '銀行名' : '支店名'}を自動取得できません。コードを確認し、必要なら手入力してください。`;
    }
  }
  let bankTimer, branchTimer;
  bankCode.addEventListener('input', () => {
    clearTimeout(bankTimer); clearTimeout(branchTimer);
    bankName.value = ''; branchName.value = '';
    sync();
    if (validBank()) bankTimer = setTimeout(() => lookup('bank'), 450);
  });
  branchCode.addEventListener('input', () => {
    clearTimeout(branchTimer);
    branchName.value = '';
    sync();
    if (validBank() && validBranch()) branchTimer = setTimeout(() => lookup('branch'), 450);
  });
  bankCode.addEventListener('change', () => { if (validBank() && !bankName.value) lookup('bank'); });
  branchCode.addEventListener('change', () => { if (validBank() && validBranch() && !branchName.value) lookup('branch'); });
  sync();
})();

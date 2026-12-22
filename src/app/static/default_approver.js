/* 既存の承認者選択UIを維持しつつ、候補読み込み後にデフォルトを選択する。 */
(async function () {
  if (/\/edit\/?$/.test(location.pathname)) return;
  const selectors = Array.from(document.querySelectorAll('select[name="approver_id"], select[name="approver_user_id"]'));
  if (!selectors.length) return;
  const touched = new WeakSet();
  for (const select of selectors) {
    select.addEventListener('change', () => { touched.add(select); });
  }
  let id;
  try {
    const response = await fetch('/api/default-approver', {credentials:'same-origin',cache:'no-store'});
    if (!response.ok) return;
    id = (await response.json()).approver_user_id;
  } catch (_) { return; }
  if (!id) return;
  for (const select of selectors) {
    let applied = false;
    const apply = () => {
      if (applied || touched.has(select)) return;
      const option = Array.from(select.options).find(o => o.value === id);
      if (!option || select.disabled) return;
      select.value = id;
      select.dispatchEvent(new Event('input', {bubbles:true}));
      applied = true;
    };
    const observer = new MutationObserver(apply);
    observer.observe(select, {childList:true,subtree:true,attributes:true,attributeFilter:['disabled']});
    apply();
    setTimeout(() => { apply(); observer.disconnect(); }, 10000);
  }
})();

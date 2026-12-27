(function () {
  'use strict';
  const form = document.querySelector('form.late-form');
  if (!form) return;
  const scheduled = form.querySelector('[name="scheduled_time"]');
  const actual = form.querySelector('[name="actual_time"]');
  const radios = form.querySelectorAll('[name="request_type"]');
  if (!scheduled || !actual || !radios.length) return;
  const error = document.createElement('p');
  error.id = 'late-time-error';
  error.setAttribute('role', 'alert');
  error.setAttribute('aria-live', 'polite');
  error.style.cssText = 'color:#b91c1c;font-weight:700;margin:8px 0 16px;';
  error.hidden = true;
  actual.closest('.field').insertAdjacentElement('afterend', error);
  scheduled.setAttribute('aria-describedby', error.id);
  actual.setAttribute('aria-describedby', error.id);
  function validate() {
    const type = form.querySelector('[name="request_type"]:checked')?.value;
    const s = scheduled.value;
    const a = actual.value;
    const invalid = Boolean(type && s && a &&
      ((type === 'late' && a <= s) || (type === 'early' && a >= s)));
    error.textContent = invalid
      ? (type === 'late'
        ? '遅刻の場合、実際の出勤時刻は所定の始業時刻より後にしてください。'
        : '早退の場合、実際の退勤時刻は所定の終業時刻より前にしてください。')
      : '';
    error.hidden = !invalid;
    scheduled.setAttribute('aria-invalid', String(invalid));
    actual.setAttribute('aria-invalid', String(invalid));
    return !invalid;
  }
  [scheduled, actual, ...radios].forEach(el => {
    el.addEventListener('input', validate);
    el.addEventListener('change', validate);
  });
  form.addEventListener('submit', function (event) {
    if (!validate()) {
      event.preventDefault();
      error.scrollIntoView({block:'nearest'});
      actual.focus({preventScroll:true});
    }
  });
  validate();
})();

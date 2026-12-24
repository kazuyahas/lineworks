(function (root) {
  function assert(condition, message) {
    if (!condition) throw new Error(message);
  }

  class FakeSelect {
    constructor(values, value, disabled = false) {
      this.options = values.map(option => ({value: option}));
      this.value = value;
      this.disabled = disabled;
      this.listeners = new Map();
      this.observers = new Set();
      this.inputEvents = 0;
    }

    addEventListener(type, callback) {
      const callbacks = this.listeners.get(type) || [];
      callbacks.push(callback);
      this.listeners.set(type, callbacks);
    }

    dispatchEvent(event) {
      if (event.type === 'input') this.inputEvents += 1;
      for (const callback of this.listeners.get(event.type) || []) callback(event);
    }

    notifyObservers() {
      for (const observer of this.observers) observer.callback([], observer);
    }

    setOptions(values) {
      this.options = values.map(option => ({value: option}));
      this.notifyObservers();
    }

    setDisabled(value) {
      this.disabled = value;
      this.notifyObservers();
    }
  }

  class FakeMutationObserver {
    constructor(callback) {
      this.callback = callback;
      this.targets = new Set();
      this.disconnected = false;
    }

    observe(target, options) {
      this.targets.add(target);
      target.observers.add(this);
      this.options = options;
    }

    disconnect() {
      this.disconnected = true;
      for (const target of this.targets) target.observers.delete(this);
    }
  }

  function start(source, pathname, select, fetchImpl) {
    const observers = [];
    const timers = [];
    let observedPath;
    class MutationObserver extends FakeMutationObserver {
      constructor(callback) {
        super(callback);
        observers.push(this);
      }
    }
    class FakeEvent {
      constructor(type, options) {
        this.type = type;
        Object.assign(this, options);
      }
    }
    const expression = source.trim().replace(/;$/, '');
    const execute = new Function(
      'document',
      'fetch',
      'location',
      'MutationObserver',
      'setTimeout',
      'Event',
      `return (${expression})`
    );
    const completion = execute(
      {querySelectorAll: () => [select]},
      fetchImpl,
      {get pathname() { observedPath = pathname; return pathname; }},
      MutationObserver,
      callback => {
        timers.push(callback);
        return timers.length;
      },
      FakeEvent
    );
    return {completion, observers, timers, get observedPath() { return observedPath; }};
  }

  async function runDefaultApproverTests(source) {
    const passed = [];
    const editPaths = [
      '/apply/leave/1/edit',
      '/apply/address/1/edit',
      '/apply/name-change/1/edit',
      '/apply/bank/1/edit',
      '/apply/commute/1/edit',
      '/apply/late-early/1/edit',
      '/apply/holidaywork/1/edit'
    ];

    for (const path of editPaths) {
      const select = new FakeSelect(['saved', 'default'], 'saved');
      let fetchCalls = 0;
      await start(source, path, select, async () => {
        fetchCalls += 1;
        return {ok: true, json: async () => ({approver_user_id: 'default'})};
      }).completion;
      assert(fetchCalls === 0, `${path}: edit page called the default API`);
      assert(select.value === 'saved', `${path}: saved approver was changed`);
      passed.push(`edit preserves saved value: ${path}`);
    }

    {
      const select = new FakeSelect(['', 'default'], '');
      let fetchCalls = 0;
      const run = start(source, '/apply/leave', select, async () => {
        fetchCalls += 1;
        return {
          ok: true,
          json: async () => ({approver_user_id: 'default'})
        };
      });
      await run.completion;
      assert(select.value === 'default',
        `new form did not apply the default (value=${select.value}, input=${select.inputEvents}, fetch=${fetchCalls}, path=${run.observedPath})`);
      assert(select.inputEvents === 1, 'default selection did not dispatch input');
      passed.push('new form applies default and dispatches input');
    }

    {
      const select = new FakeSelect(['saved', 'default'], 'saved');
      let resolveFetch;
      const run = start(source, '/apply/commute', select, () =>
        new Promise(resolve => { resolveFetch = resolve; }));
      assert((select.listeners.get('change') || []).length === 1,
        'change listener was not registered before the API request');
      select.value = 'manual';
      select.dispatchEvent({type: 'change'});
      resolveFetch({ok: true, json: async () => ({approver_user_id: 'default'})});
      await run.completion;
      assert(select.value === 'manual', 'user selection was overwritten');
      assert(select.inputEvents === 0, 'default input event fired after user change');
      passed.push('user change before API response is preserved');
    }

    {
      const select = new FakeSelect(['saved'], 'saved');
      await start(source, '/apply/name-change', select, async () => {
        throw new Error('network failure');
      }).completion;
      assert(select.value === 'saved', 'API failure changed the current selection');
      passed.push('network failure preserves current selection');
    }

    {
      const select = new FakeSelect(['saved'], 'saved');
      await start(source, '/apply/bank', select, async () => ({
        ok: false,
        status: 503
      })).completion;
      assert(select.value === 'saved', 'HTTP error changed the current selection');
      passed.push('HTTP error preserves current selection');
    }

    {
      const select = new FakeSelect([''], '', true);
      const run = start(source, '/apply/leave', select, async () => ({
        ok: true,
        json: async () => ({approver_user_id: 'default'})
      }));
      await run.completion;
      assert(select.value === '', 'default applied before its option existed');
      assert(run.observers.length === 1, 'MutationObserver was not registered');
      assert(run.observers[0].options.childList && run.observers[0].options.subtree,
        'MutationObserver no longer watches option additions');
      assert(run.observers[0].options.attributes &&
        run.observers[0].options.attributeFilter.includes('disabled'),
        'MutationObserver no longer watches the disabled state');
      select.setOptions(['', 'default']);
      assert(select.value === '', 'default applied while select was disabled');
      select.setDisabled(false);
      assert(select.value === 'default', 'default was not applied after options loaded');
      assert(select.inputEvents === 1, 'async default did not dispatch input');
      passed.push('MutationObserver applies default after async options load');
    }

    return passed;
  }

  root.runDefaultApproverTests = runDefaultApproverTests;
})(globalThis);

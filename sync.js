// طابور العمليات غير المرسلة ومحرك المزامنة.
// المبادئ:
//  - كل عملية تحمل مفتاح منع تكرار (Idempotency-Key) ثابتًا مدى حياتها: إعادة إرسالها بعد انقطاع لا تكرّرها في الخادم.
//  - الإرسال بالترتيب (الأقدم أولًا)، والعملية التي تعتمد على عملية فشلت تُعلَّق ولا تُرسل.
//  - انقطاع الاتصال أو خطأ الخادم المؤقت: تبقى العملية وتُعاد لاحقًا. رفض العمل (400/403/404/409/422): تُعلَّم «فشلت» لينظر فيها المستخدم.
//  - لا تُحذف عملية من الجهاز إلا بعد نجاحها في الخادم أو تخلّي المستخدم عنها صراحة.
(function () {
  'use strict';
  var items = [], changeCbs = [], doneCbs = [];
  var running = false, again = false, retryTimer = null, backoff = 5000, seqCounter = 0, needLogin = false;
  var getToken = function () { return null; };

  function emit() { changeCbs.forEach(function (f) { try { f(); } catch (e) { /* مستمع معطوب لا يوقف المزامنة */ } }); }
  function find(id) { for (var i = 0; i < items.length; i++) if (items[i].id === id) return items[i]; return null; }
  function persist(item) { return window.Vault && Vault.unlocked() ? Vault.putOp(item).catch(function () {}) : Promise.resolve(); }
  function dropFromMemory(id) { items = items.filter(function (i) { return i.id !== id; }); }
  function scheduleRetry() { clearTimeout(retryTimer); retryTimer = setTimeout(function () { Sync.run(); }, backoff); backoff = Math.min(backoff * 2, 60000); }

  function send(item, token) {
    var ctrl = new AbortController(), t = setTimeout(function () { ctrl.abort(); }, 25000);
    return fetch(item.path, {
      method: item.method,
      headers: { 'content-type': 'application/json', authorization: 'Bearer ' + token, 'idempotency-key': item.key, 'x-offline-queued': '1', 'x-client-time': item.clientTime },
      body: item.bodyText,
      signal: ctrl.signal,
    }).then(function (res) {
      return res.text().then(function (text) { var data = null; try { data = JSON.parse(text); } catch (e) { /* ردّ غير JSON */ } return { status: res.status, data: data }; });
    }).then(function (r) { clearTimeout(t); return r; }, function (e) { clearTimeout(t); throw e; });
  }

  var Sync = {
    onChange: function (fn) { changeCbs.push(fn); },
    onDone: function (fn) { doneCbs.push(fn); },
    setAuth: function (fn) { getToken = fn; },
    items: function () { return items.slice(); },
    count: function () { return items.length; },
    needLogin: function () { return needLogin; },
    load: function () {
      return Vault.allOps().then(function (ops) {
        items = ops; seqCounter = 0; emit();
      });
    },
    reset: function () { items = []; emit(); },

    // هل المعرّف لعملية إنشاء ما زالت في الطابور (أي غير موجود في الخادم بعد)؟
    isPendingId: function (id) { return items.some(function (i) { return i.creates === id; }); },
    refsPending: function (op) {
      var text = op.path + JSON.stringify(op.body || {});
      return items.some(function (i) { return i.creates && text.indexOf(i.creates) !== -1; });
    },

    enqueue: function (op) {
      var item = {
        id: op.id, key: op.key, seq: Date.now() * 1000 + (seqCounter++ % 1000), type: op.type, method: op.method, path: op.path,
        bodyText: JSON.stringify(op.body), summary: op.summary || {}, creates: op.creates || null, needs: [],
        status: 'pending', error: null, attempts: 0, clientTime: new Date().toISOString(), volatile: !(window.Vault && Vault.unlocked()),
      };
      var text = item.path + item.bodyText;
      items.forEach(function (o) { if (o.creates && text.indexOf(o.creates) !== -1) item.needs.push(o.id); });
      items.push(item);
      return persist(item).then(function () { emit(); Sync.run(); return item; });
    },

    run: async function () {
      if (running) { again = true; return; }
      var token = getToken();
      if (!token || !items.length) return;
      running = true; needLogin = false;
      var done = [], stop = false;
      try {
        for (;;) {
          var next = items.find(function (i) { return i.status === 'pending' || i.status === 'sending'; });
          if (!next) break;
          var depFailed = next.needs.some(function (id) { var d = find(id); return d && (d.status === 'failed' || d.status === 'blocked'); });
          if (depFailed) { next.status = 'blocked'; next.error = 'تعتمد على عملية فشلت أو أُلغيت'; await persist(next); emit(); continue; }
          next.status = 'sending'; next.attempts += 1; emit();
          var res;
          try { res = await send(next, token); } catch (e) { next.status = 'pending'; stop = true; break; } // انقطاع: نتوقف ونعيد لاحقًا
          var msg = res.data && res.data.error;
          if (res.status >= 200 && res.status < 300) {
            dropFromMemory(next.id); await Vault.removeOp(next.id).catch(function () {});
            done.push({ item: next, result: res.data }); backoff = 5000; continue;
          }
          if (res.status === 401) { needLogin = true; next.status = 'pending'; break; } // الجلسة انتهت: تبقى العمليات حتى يعود المستخدم ويسجّل الدخول
          if (res.status >= 500 || res.status === 429 || (res.status === 409 && /قيد التنفيذ/.test(msg || ''))) { next.status = 'pending'; stop = true; break; }
          next.status = 'failed'; next.error = msg || ('رفض الخادم العملية (' + res.status + ')'); await persist(next); emit();
        }
      } finally { running = false; }
      emit();
      if (done.length) doneCbs.forEach(function (f) { try { f(done); } catch (e) { /* مستمع معطوب */ } });
      if (stop) scheduleRetry();
      if (again) { again = false; Sync.run(); }
    },

    retry: function (id) {
      var it = find(id); if (!it) return Promise.resolve();
      it.status = 'pending'; it.error = null;
      items.forEach(function (o) { if (o.status === 'blocked' && o.needs.indexOf(id) !== -1) { o.status = 'pending'; o.error = null; persist(o); } });
      return persist(it).then(function () { emit(); backoff = 5000; return Sync.run(); });
    },
    discard: function (id) {
      var it = find(id); if (!it) return Promise.resolve();
      dropFromMemory(id);
      items.forEach(function (o) { if (o.needs.indexOf(id) !== -1 && (o.status === 'pending' || o.status === 'sending')) { o.status = 'blocked'; o.error = 'تعتمد على عملية أُلغيت'; persist(o); } });
      return Vault.removeOp(id).catch(function () {}).then(function () { emit(); });
    },
    discardAll: function () {
      var ids = items.map(function (i) { return i.id; });
      items = [];
      return Promise.all(ids.map(function (id) { return Vault.removeOp(id).catch(function () {}); })).then(function () { emit(); });
    },
  };
  window.Sync = Sync;

  // محفّزات الإرسال: عودة الاتصال، عودة التبويب للواجهة، ودورة دورية
  window.addEventListener('online', function () { backoff = 5000; Sync.run(); });
  document.addEventListener('visibilitychange', function () { if (!document.hidden) Sync.run(); });
  setInterval(function () { if (items.length) Sync.run(); }, 30000);
})();

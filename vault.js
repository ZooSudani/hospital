// الخزنة المشفّرة على الجهاز: تحفظ العمليات غير المرسلة ولقطة الجلسة (للدخول بلا إنترنت).
// التصميم:
//  - مفتاح عشوائي للبيانات (DEK، AES-GCM 256) يُغلَّف بمفتاح مشتق من كلمة مرور المستخدم (PBKDF2-SHA256، 200 ألف دورة، ملح عشوائي).
//  - كل سجل يُشفَّر بـ IV عشوائي جديد ويرتبط بمعرّفه (AAD) فلا يمكن نقل سجل إلى مكان آخر.
//  - المفتاح المفكوك يبقى في الذاكرة وفي sessionStorage (يزول بإغلاق التبويب) كالتوكن تمامًا، ولا يُحفظ على القرص.
//  - على القرص (IndexedDB): الملح والمفتاح المغلَّف والسجلات المشفّرة فقط.
(function () {
  'use strict';
  var DB_NAME = 'hms-vault', ITER = 200000;
  var enc = new TextEncoder(), dec = new TextDecoder();
  var dek = null;

  var supported = typeof indexedDB !== 'undefined' && typeof crypto !== 'undefined' && !!crypto.subtle;

  function b64(buf) { var a = new Uint8Array(buf), s = ''; for (var i = 0; i < a.length; i++) s += String.fromCharCode(a[i]); return btoa(s); }
  function unb64(str) { var s = atob(str), a = new Uint8Array(s.length); for (var i = 0; i < s.length; i++) a[i] = s.charCodeAt(i); return a; }

  function open() {
    return new Promise(function (resolve, reject) {
      var r = indexedDB.open(DB_NAME, 1);
      r.onupgradeneeded = function () { r.result.createObjectStore('meta'); r.result.createObjectStore('outbox', { keyPath: 'id' }); };
      r.onsuccess = function () { resolve(r.result); };
      r.onerror = function () { reject(r.error); };
    });
  }
  function idb(store, mode, op) {
    return open().then(function (db) {
      return new Promise(function (resolve, reject) {
        var t = db.transaction(store, mode), req = op(t.objectStore(store));
        t.oncomplete = function () { db.close(); resolve(req ? req.result : undefined); };
        t.onerror = t.onabort = function () { db.close(); reject(t.error); };
      });
    });
  }

  function kekFrom(password, salt) {
    return crypto.subtle.importKey('raw', enc.encode(password), 'PBKDF2', false, ['deriveKey']).then(function (base) {
      return crypto.subtle.deriveKey({ name: 'PBKDF2', hash: 'SHA-256', salt: salt, iterations: ITER }, base, { name: 'AES-GCM', length: 256 }, false, ['wrapKey', 'unwrapKey']);
    });
  }
  function wrap(key, password, salt) {
    var iv = crypto.getRandomValues(new Uint8Array(12));
    return kekFrom(password, salt).then(function (kek) { return crypto.subtle.wrapKey('raw', key, kek, { name: 'AES-GCM', iv: iv }); })
      .then(function (w) { return { salt: b64(salt), iv: b64(iv), wrapped: b64(w) }; });
  }
  function unwrap(meta, password) {
    return kekFrom(password, unb64(meta.salt)).then(function (kek) {
      return crypto.subtle.unwrapKey('raw', unb64(meta.wrapped), kek, { name: 'AES-GCM', iv: unb64(meta.iv) }, { name: 'AES-GCM', length: 256 }, true, ['encrypt', 'decrypt']);
    });
  }
  function seal(obj, aad) {
    var iv = crypto.getRandomValues(new Uint8Array(12));
    return crypto.subtle.encrypt({ name: 'AES-GCM', iv: iv, additionalData: enc.encode(aad) }, dek, enc.encode(JSON.stringify(obj)))
      .then(function (ct) { return { iv: b64(iv), data: b64(ct) }; });
  }
  function unseal(rec, aad) {
    return crypto.subtle.decrypt({ name: 'AES-GCM', iv: unb64(rec.iv), additionalData: enc.encode(aad) }, dek, unb64(rec.data))
      .then(function (pt) { return JSON.parse(dec.decode(pt)); });
  }

  function keepKey() { return crypto.subtle.exportKey('raw', dek).then(function (raw) { sessionStorage.setItem('vk', b64(raw)); }); }
  function setDek(key) { dek = key; return keepKey(); }

  var Vault = {
    supported: supported,
    unlocked: function () { return !!dek; },
    meta: function () { return supported ? idb('meta', 'readonly', function (s) { return s.get('vault'); }).catch(function () { return null; }) : Promise.resolve(null); },

    // يستعيد المفتاح بعد إعادة تحميل الصفحة داخل الجلسة نفسها
    restore: function () {
      var k = supported && sessionStorage.getItem('vk');
      if (!k) return Promise.resolve(false);
      return crypto.subtle.importKey('raw', unb64(k), { name: 'AES-GCM', length: 256 }, true, ['encrypt', 'decrypt'])
        .then(function (key) { dek = key; return true; }).catch(function () { sessionStorage.removeItem('vk'); return false; });
    },

    create: function (user, password) {
      var salt = crypto.getRandomValues(new Uint8Array(16));
      return crypto.subtle.generateKey({ name: 'AES-GCM', length: 256 }, true, ['encrypt', 'decrypt']).then(function (key) {
        return wrap(key, password, salt).then(function (w) {
          var meta = { userId: user.id, slug: user.slug, email: user.email, name: user.name, salt: w.salt, iv: w.iv, wrapped: w.wrapped };
          return idb('meta', 'readwrite', function (s) { return s.put(meta, 'vault'); }).then(function () { return setDek(key); });
        });
      });
    },

    // بعد دخول ناجح عبر الإنترنت: ينشئ الخزنة أو يفتحها. الحالات: created | unlocked | old-password | other-user
    openAfterLogin: function (user, password) {
      return Vault.meta().then(function (meta) {
        if (!meta) return Vault.create(user, password).then(function () { return 'created'; });
        if (meta.userId === user.id) {
          return unwrap(meta, password).then(function (key) { return setDek(key).then(function () { return 'unlocked'; }); })
            .catch(function () { return 'old-password'; });
        }
        return Vault.countOps().then(function (n) {
          if (n === 0) return Vault.wipe().then(function () { return Vault.create(user, password); }).then(function () { return 'created'; });
          return 'other-user';
        });
      });
    },

    // الدخول بلا إنترنت: كلمة المرور تفتح الخزنة (إن كانت خاطئة يفشل فك التشفير)
    unlock: function (password) {
      return Vault.meta().then(function (meta) {
        if (!meta) throw new Error('no-vault');
        return unwrap(meta, password).then(function (key) { return setDek(key).then(function () { return meta; }); })
          .catch(function () { throw new Error('wrong-password'); });
      });
    },

    // كلمة المرور تغيّرت (من المستخدم نفسه): نعيد تغليف المفتاح بالجديدة
    rewrap: function (newPassword) {
      if (!dek) return Promise.resolve();
      var salt = crypto.getRandomValues(new Uint8Array(16));
      return Promise.all([Vault.meta(), wrap(dek, newPassword, salt)]).then(function (r) {
        if (!r[0]) return;
        return idb('meta', 'readwrite', function (s) { return s.put(Object.assign({}, r[0], { salt: r[1].salt, iv: r[1].iv, wrapped: r[1].wrapped }), 'vault'); });
      });
    },

    // كلمة المرور تغيّرت من جهة أخرى: القديمة تفتح، والجديدة تُغلِّف
    recover: function (oldPassword, newPassword) {
      return Vault.unlock(oldPassword).then(function () { return Vault.rewrap(newPassword); });
    },

    lock: function () { dek = null; sessionStorage.removeItem('vk'); },
    wipe: function () {
      Vault.lock();
      return supported ? Promise.all([idb('meta', 'readwrite', function (s) { return s.clear(); }), idb('outbox', 'readwrite', function (s) { return s.clear(); })]).catch(function () {}) : Promise.resolve();
    },

    saveSession: function (snap) { return dek ? seal(snap, 'session').then(function (r) { return idb('meta', 'readwrite', function (s) { return s.put(r, 'session'); }); }) : Promise.resolve(); },
    loadSession: function () { return dek ? idb('meta', 'readonly', function (s) { return s.get('session'); }).then(function (r) { return r ? unseal(r, 'session') : null; }) : Promise.resolve(null); },

    // نسخ القوائم التي حمّلها المستخدم (مرضى، أطباء، مواعيد...) تُحفظ مشفّرة أيضًا، فيعمل التطبيق بلا إنترنت حتى بعد إغلاقه وإعادة فتحه
    saveRef: function (path, entry) {
      return dek ? seal(entry, 'ref:' + path).then(function (r) { return idb('meta', 'readwrite', function (s) { return s.put(r, 'ref:' + path); }); }) : Promise.resolve();
    },
    loadRefs: function () {
      if (!dek) return Promise.resolve([]);
      return open().then(function (db) {
        return new Promise(function (resolve, reject) {
          var out = [], t = db.transaction('meta', 'readonly'), req = t.objectStore('meta').openCursor();
          req.onsuccess = function () { var c = req.result; if (c) { if (String(c.key).indexOf('ref:') === 0) out.push({ path: String(c.key).slice(4), rec: c.value }); c.continue(); } };
          t.oncomplete = function () { db.close(); resolve(out); };
          t.onerror = t.onabort = function () { db.close(); reject(t.error); };
        });
      }).then(function (rows) {
        return Promise.all(rows.map(function (r) { return unseal(r.rec, 'ref:' + r.path).then(function (e) { return { path: r.path, entry: e }; }).catch(function () { return null; }); }));
      }).then(function (all) { return all.filter(Boolean); });
    },

    putOp: function (op) {
      if (!dek) return Promise.reject(new Error('locked'));
      return seal(op, 'op:' + op.id).then(function (r) { return idb('outbox', 'readwrite', function (s) { return s.put({ id: op.id, seq: op.seq, iv: r.iv, data: r.data }); }); });
    },
    removeOp: function (id) { return supported ? idb('outbox', 'readwrite', function (s) { return s.delete(id); }) : Promise.resolve(); },
    countOps: function () { return supported ? idb('outbox', 'readonly', function (s) { return s.count(); }).catch(function () { return 0; }) : Promise.resolve(0); },
    allOps: function () {
      if (!dek) return Promise.resolve([]);
      return idb('outbox', 'readonly', function (s) { return s.getAll(); }).then(function (rows) {
        rows.sort(function (a, b) { return a.seq - b.seq; });
        return Promise.all(rows.map(function (r) { return unseal(r, 'op:' + r.id).catch(function () { return null; }); }));
      }).then(function (ops) { return ops.filter(Boolean); });
    },
  };
  window.Vault = Vault;
})();

import { verifyToken } from '../lib/auth.js';
import { effectivePermissions, parseOverrides } from '../lib/permissions.js';
import { clientIp, fail } from '../lib/http.js';

const PUBLIC = new Set(['/api/auth/login', '/api/setup']);
const KEY_FORMAT = /^[A-Za-z0-9_-]{16,64}$/;
const STALE_IN_FLIGHT_SECONDS = 120; // عملية بقيت «قيد التنفيذ» أكثر من دقيقتين انقطعت في منتصفها، فيُسمح بإعادتها

async function sha256Hex(text) {
  const d = new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text)));
  return [...d].map((b) => b.toString(16).padStart(2, '0')).join('');
}

// منع التكرار: الجهاز يرسل مفتاحًا فريدًا لكل عملية (Idempotency-Key). إن انقطع الاتصال بعد وصول الطلب وقبل وصول الرد،
// وأعاد الجهاز الإرسال بالمفتاح نفسه، يُرجَع الرد المحفوظ ولا تُنفَّذ العملية مرتين (فلا مريض مكرر ولا دفعة مكررة).
async function withIdempotency(request, env, auth, next) {
  const key = request.headers.get('idempotency-key');
  if (!key || !auth.tid || !['POST', 'PUT', 'PATCH'].includes(request.method)) return next();
  if (!KEY_FORMAT.test(key)) return fail(400, 'مفتاح منع التكرار غير صالح');

  const url = new URL(request.url);
  const fingerprint = await sha256Hex(`${request.method} ${url.pathname}${url.search}\n${await request.clone().text()}`);
  const release = () => env.DB.prepare(`DELETE FROM idempotency WHERE tenant_id = ? AND key = ? AND status = 0`).bind(auth.tid, key).run();

  for (let attempt = 0; ; attempt++) {
    try {
      await env.DB.prepare(`INSERT INTO idempotency (tenant_id, key, user_id, fingerprint, status) VALUES (?, ?, ?, ?, 0)`).bind(auth.tid, key, auth.uid, fingerprint).run();
      break;
    } catch (e) {
      if (!String(e).includes('UNIQUE')) throw e;
      const row = await env.DB.prepare(
        `SELECT user_id, fingerprint, status, response, (strftime('%s', 'now') - strftime('%s', created_at)) AS age FROM idempotency WHERE tenant_id = ? AND key = ?`
      ).bind(auth.tid, key).first();
      if (!row) continue; // حُذف للتو: نعيد المحاولة
      if (row.user_id !== auth.uid || row.fingerprint !== fingerprint) return fail(422, 'مفتاح منع التكرار مستخدم لطلب مختلف');
      if (row.status === 0) {
        if (row.age > STALE_IN_FLIGHT_SECONDS && attempt < 2) { await env.DB.prepare(`DELETE FROM idempotency WHERE tenant_id = ? AND key = ? AND status = 0`).bind(auth.tid, key).run(); continue; }
        const busy = fail(409, 'العملية قيد التنفيذ، أعد المحاولة بعد لحظات');
        busy.headers.set('retry-after', '2');
        return busy;
      }
      return new Response(row.response, { status: row.status, headers: { 'content-type': 'application/json; charset=utf-8', 'x-idempotent-replay': '1' } });
    }
  }

  let res;
  try { res = await next(); } catch (e) { await release(); throw e; }
  if (res.status >= 500) { await release(); return res; } // الأخطاء المؤقتة لا تُحفظ، فتُعاد العملية فعلًا
  await env.DB.prepare(`UPDATE idempotency SET status = ?, response = ? WHERE tenant_id = ? AND key = ?`).bind(res.status, await res.clone().text(), auth.tid, key).run();
  if (Math.random() < 0.02) await env.DB.prepare(`DELETE FROM idempotency WHERE created_at < datetime('now', '-30 days')`).run(); // تنظيف دوري
  return res;
}
const HARDEN = { 'x-content-type-options': 'nosniff', 'referrer-policy': 'no-referrer', 'cache-control': 'no-store' };

// يتحقق من التوكن ثم من حالة المستخدم في القاعدة في كل طلب، فلا يُعتمد على ما داخل التوكن وحده.
async function authenticate(request, env) {
  if (!env.JWT_SECRET || String(env.JWT_SECRET).length < 32) return fail(500, 'المتغير JWT_SECRET غير مضبوط أو ضعيف (32 حرفًا على الأقل)');
  const header = request.headers.get('authorization') || '';
  const token = header.startsWith('Bearer ') ? header.slice(7) : '';
  const claims = token ? await verifyToken(token, env.JWT_SECRET) : null;
  if (!claims) return fail(401, 'غير مصرح. سجّل الدخول مرة أخرى');

  const ip = clientIp(request);

  if (claims.tid) {
    const row = await env.DB.prepare(
      `SELECT t.status AS tstatus, u.active AS uactive, u.role AS role, u.token_version AS tv, u.perm_overrides AS po
       FROM users u JOIN tenants t ON t.id = u.tenant_id
       WHERE u.id = ? AND u.tenant_id = ?`
    )
      .bind(claims.sub, claims.tid)
      .first();
    if (!row || row.tv !== claims.tv) return fail(401, 'انتهت الجلسة. سجّل الدخول مرة أخرى'); // تغيّرت كلمة المرور أو حُذف الحساب
    if (row.tstatus !== 'active' || !row.uactive) return fail(403, 'الحساب أو المستشفى غير فعّال');
    // الصلاحيات تُحسب في كل طلب من الدور والتخصيصات المحفوظة، فأي تعديل يسري فورًا على الجلسات الجارية
    return { uid: claims.sub, tid: claims.tid, role: row.role, ip, perms: effectivePermissions(row.role, parseOverrides(row.po)) };
  }

  // مدير المنصة يُفحص هو الآخر في القاعدة (فعّال، وما زال بدور مدير المنصة، ولم تتغير كلمة مروره)
  const row = await env.DB.prepare(
    `SELECT active, role, token_version AS tv FROM users WHERE id = ? AND tenant_id IS NULL AND role = 'platform_admin'`
  )
    .bind(claims.sub)
    .first();
  if (!row || row.tv !== claims.tv) return fail(401, 'انتهت الجلسة. سجّل الدخول مرة أخرى');
  if (!row.active) return fail(403, 'الحساب غير فعّال');
  return { uid: claims.sub, tid: null, role: row.role, ip, perms: [] }; // مدير المنصة بلا صلاحيات مستشفيات عمدًا
}

export async function onRequest({ request, env, next, data }) {
  const { pathname } = new URL(request.url);
  if (!pathname.startsWith('/api/')) return next();

  let res;
  try {
    if (PUBLIC.has(pathname)) {
      res = await next();
    } else {
      const auth = await authenticate(request, env);
      if (auth instanceof Response) res = auth;
      else { data.auth = auth; res = await withIdempotency(request, env, auth, () => next()); }
    }
  } catch (e) {
    // خطأ الحارس (IsolationError) أو أي خلل داخلي: يُسجَّل ولا تُكشف تفاصيله للمستخدم
    const msg = String(e?.message || e);
    console.error('request failed', e?.code || '', msg);
    // جدول أو عمود ناقص يعني أن ملف ترحيل لم يُشغَّل في قاعدة البيانات بعد رفع كود جديد
    res = /no such (table|column)|has no column named/i.test(msg)
      ? fail(503, 'قاعدة البيانات تحتاج تحديثًا (ترحيل ناقص). أبلغ مدير المنصة ليشغّل ملفات الترحيل.')
      : fail(500, 'خطأ داخلي في الخادم');
  }
  const out = new Response(res.body, res);
  for (const [k, v] of Object.entries(HARDEN)) out.headers.set(k, v);
  return out;
}

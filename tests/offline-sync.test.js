// اختبار أساس الكتابة بلا إنترنت في الخادم: منع التكرار، المعرّفات من الجهاز، الدفعات «للمراجعة»، وقت الجهاز للحجز.
import assert from 'node:assert/strict';
import { webcrypto } from 'node:crypto';
import { makeDb } from './d1-shim.js';
import { onRequest as middleware } from '../functions/_middleware.js';
import { onRequestPost as setup } from '../functions/api/setup.js';
import { onRequestPost as login } from '../functions/api/auth/login.js';
import { onRequestPost as createTenant } from '../functions/api/platform/tenants.js';
import { onRequestGet as listPatients, onRequestPost as addPatient } from '../functions/api/patients/index.js';
import { onRequestPost as addAppt } from '../functions/api/appointments/index.js';
import { onRequestGet as listInvoices, onRequestPost as addInvoice } from '../functions/api/invoices/index.js';
import { onRequestPatch as patchInvoice } from '../functions/api/invoices/[id].js';
import { onRequestPost as payInvoice } from '../functions/api/invoices/[id]/pay.js';
import { onRequestGet as listPayments } from '../functions/api/invoices/[id]/payments.js';
import { onRequestGet as reviewList } from '../functions/api/payments/review.js';
import { onRequestPost as resolvePayment } from '../functions/api/payments/[id]/resolve.js';
import { onRequestGet as reportSummary } from '../functions/api/reports/summary.js';
import { onRequestPost as addStaff } from '../functions/api/staff/index.js';
import { onRequestGet as listAudit } from '../functions/api/audit.js';
import { onRequestGet as health } from '../functions/api/platform/health.js';

const env = { DB: makeDb(), JWT_SECRET: 'off-test-secret-'.padEnd(48, 'x'), SETUP_KEY: 'k' };
const raw = env.DB.raw;
let n = 0;
const call = async (handler, { path = '/api/x', method = 'GET', body, token, params = {}, headers = {} } = {}) => {
  const request = new Request(`https://x.test${path}`, {
    method,
    headers: { 'content-type': 'application/json', 'cf-connecting-ip': `10.6.${Math.floor(++n / 250)}.${n % 250}`, ...(token ? { authorization: `Bearer ${token}` } : {}), ...headers },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = {};
  const res = await middleware({ request, env, data, next: async () => handler({ request, env, data, params }) });
  return { status: res.status, body: await res.json(), headers: res.headers };
};
const post = (h, path, body, o = {}) => call(h, { path, method: 'POST', body, ...o });
const loginAs = async (slug, email, pw) => (await post(login, '/api/auth/login', { slug, email, password: pw })).body.token;
const uuid = () => webcrypto.randomUUID();
const key = (c) => c.repeat(20);
const sha = async (t) => [...new Uint8Array(await webcrypto.subtle.digest('SHA-256', new TextEncoder().encode(t)))].map((b) => b.toString(16).padStart(2, '0')).join('');

// ===== تجهيز =====
await post(setup, '/api/setup', { key: 'k', email: 'root@x.com', name: 'مدير المنصة', password: 'Zebra-5521-kx' });
const platform = await loginAs('platform', 'root@x.com', 'Zebra-5521-kx');
for (const slug of ['khr', 'amal']) await post(createTenant, '/api/platform/tenants', { name: slug, slug, admin_email: `admin@${slug}.com`, admin_name: 'مدير ' + slug, admin_password: 'Hospital-8842' }, { token: platform });
const adminKhr = await loginAs('khr', 'admin@khr.com', 'Hospital-8842');
const adminAmal = await loginAs('amal', 'admin@amal.com', 'Hospital-8842');
const mk = async (admin, name, email, role) => (await post(addStaff, '/api/staff', { name, email, password: 'Staff-pass-7731', role }, { token: admin })).body.id;
const docId = await mk(adminKhr, 'د. أحمد', 'doc@khr.com', 'doctor');
await mk(adminKhr, 'استقبال', 'rec@khr.com', 'reception'); await mk(adminKhr, 'استقبال ثانٍ', 'rec2@khr.com', 'reception'); await mk(adminKhr, 'محاسب', 'acc@khr.com', 'accountant');
await mk(adminAmal, 'استقبال الأمل', 'rec@amal.com', 'reception'); await mk(adminAmal, 'محاسب الأمل', 'acc@amal.com', 'accountant');
const T = {
  rec: await loginAs('khr', 'rec@khr.com', 'Staff-pass-7731'), rec2: await loginAs('khr', 'rec2@khr.com', 'Staff-pass-7731'),
  acc: await loginAs('khr', 'acc@khr.com', 'Staff-pass-7731'), doc: await loginAs('khr', 'doc@khr.com', 'Staff-pass-7731'),
  recAmal: await loginAs('amal', 'rec@amal.com', 'Staff-pass-7731'), accAmal: await loginAs('amal', 'acc@amal.com', 'Staff-pass-7731'),
  admin: adminKhr,
};
const countPatients = () => raw.prepare('SELECT COUNT(*) AS n FROM patients').get().n;

// ===== 1) منع التكرار =====
const body1 = { full_name: 'مريض أول', phone: '0911111111' };
let r = await post(addPatient, '/api/patients', body1, { token: T.rec, headers: { 'idempotency-key': key('a') } });
assert.equal(r.status, 201); const first = r.body; assert.equal(first.file_no, '1');
let again = await post(addPatient, '/api/patients', body1, { token: T.rec, headers: { 'idempotency-key': key('a') } });
assert.equal(again.status, 201); assert.deepEqual(again.body, first, 'إعادة الإرسال بالمفتاح نفسه تُرجع الرد المحفوظ نفسه');
assert.equal(again.headers.get('x-idempotent-replay'), '1'); assert.equal(countPatients(), 1, 'لا مريض مكرر');
assert.equal((await post(addPatient, '/api/patients', { ...body1, full_name: 'اسم آخر' }, { token: T.rec, headers: { 'idempotency-key': key('a') } })).status, 422, 'المفتاح نفسه بمحتوى مختلف');
assert.equal((await post(addPatient, '/api/patients', body1, { token: T.rec2, headers: { 'idempotency-key': key('a') } })).status, 422, 'المفتاح نفسه من مستخدم آخر');
assert.equal((await post(addPatient, '/api/patients', body1, { token: T.rec, headers: { 'idempotency-key': 'short key!' } })).status, 400, 'مفتاح بصيغة غير صالحة');
assert.equal((await post(addPatient, '/api/patients', { full_name: 'مريض بلا مفتاح' }, { token: T.rec })).status, 201, 'بلا مفتاح: السلوك القديم كما هو');
assert.equal((await post(addPatient, '/api/patients', body1, { token: T.recAmal, headers: { 'idempotency-key': key('a') } })).status, 201, 'المفتاح نفسه في مستشفى آخر مستقل');
// الأخطاء المؤقتة (500) لا تُحفظ: تُعاد العملية فعلًا
const boom = await call(() => { throw new Error('boom'); }, { path: '/api/patients', method: 'POST', body: body1, token: T.rec, headers: { 'idempotency-key': key('b') } });
assert.equal(boom.status, 500);
assert.equal(raw.prepare("SELECT COUNT(*) AS n FROM idempotency WHERE key = ?").get(key('b')).n, 0, 'خطأ 500 لا يترك مفتاحًا عالقًا');
assert.equal((await post(addPatient, '/api/patients', body1, { token: T.rec, headers: { 'idempotency-key': key('b') } })).status, 201, 'وتنجح الإعادة');
// أخطاء العمل (4xx) تُحفظ وتُعاد كما هي
const pastBody = { patient_id: first.id, doctor_id: docId, starts_at: '2020-01-01 10:00' };
const p1 = await post(addAppt, '/api/appointments', pastBody, { token: T.rec, headers: { 'idempotency-key': key('c') } });
const p2 = await post(addAppt, '/api/appointments', pastBody, { token: T.rec, headers: { 'idempotency-key': key('c') } });
assert.equal(p1.status, 400); assert.equal(p2.status, 400); assert.equal(p2.headers.get('x-idempotent-replay'), '1');
// طلبان متزامنان بالمفتاح نفسه: ينفَّذ واحد فقط
const before = countPatients();
const both = await Promise.all([1, 2].map(() => post(addPatient, '/api/patients', { full_name: 'متزامن' }, { token: T.rec, headers: { 'idempotency-key': key('d') } })));
assert.ok(both.some((x) => x.status === 201), 'أحدهما ينجح'); assert.ok(both.every((x) => [201, 409].includes(x.status)), 'والآخر ينتظر أو يعيد الرد المحفوظ');
assert.equal(countPatients(), before + 1, 'مريض واحد فقط');
assert.equal((await post(addPatient, '/api/patients', { full_name: 'متزامن' }, { token: T.rec, headers: { 'idempotency-key': key('d') } })).status, 201, 'وبعد الانتهاء تُعاد النتيجة المحفوظة');
// عملية عالقة «قيد التنفيذ» منذ دقائق: تُعاد
const stuckBody = { full_name: 'عالق' };
const stuckFp = await sha(`POST /api/patients\n${JSON.stringify(stuckBody)}`);
const tid = raw.prepare("SELECT id FROM tenants WHERE slug = 'khr'").get().id; const recId = raw.prepare("SELECT id FROM users WHERE email = 'rec@khr.com'").get().id;
raw.prepare("INSERT INTO idempotency (tenant_id, key, user_id, fingerprint, status, created_at) VALUES (?, ?, ?, ?, 0, datetime('now'))").run(tid, key('e'), recId, stuckFp);
const busy = await post(addPatient, '/api/patients', stuckBody, { token: T.rec, headers: { 'idempotency-key': key('e') } });
assert.equal(busy.status, 409); assert.equal(busy.headers.get('retry-after'), '2');
raw.prepare("UPDATE idempotency SET created_at = datetime('now', '-10 minutes') WHERE key = ?").run(key('e'));
assert.equal((await post(addPatient, '/api/patients', stuckBody, { token: T.rec, headers: { 'idempotency-key': key('e') } })).status, 201, 'عملية عالقة قديمة تُعاد');

// ===== 2) معرّفات يولّدها الجهاز =====
const pid = uuid().toUpperCase();
r = await post(addPatient, '/api/patients', { id: pid, full_name: 'أُنشئ بلا إنترنت', phone: '0922222222' }, { token: T.rec });
assert.equal(r.status, 201); assert.equal(r.body.id, pid.toLowerCase(), 'المعرّف من الجهاز (يُحفظ بأحرف صغيرة)'); assert.ok(r.body.file_no, 'ورقم الملف يعطيه الخادم');
assert.equal((await post(addPatient, '/api/patients', { id: pid, full_name: 'نسخة' }, { token: T.rec2 })).status, 409, 'معرّف مكرر');
assert.equal((await post(addPatient, '/api/patients', { id: pid, full_name: 'نسخة' }, { token: T.recAmal })).status, 409, 'معرّف مستخدم في مستشفى آخر لا يُقبل ولا يكشف شيئًا');
for (const bad of ['abc', '123', uuid().replace(/-/g, ''), 'zzzzzzzz-zzzz-4zzz-8zzz-zzzzzzzzzzzz', 12345]) assert.equal((await post(addPatient, '/api/patients', { id: bad, full_name: 'سيئ' }, { token: T.rec })).status, 400, 'معرّف غير صالح: ' + bad);
// سلسلة عمليات مؤجلة: مريض ثم فاتورة له ثم دفعة، كلها بمعرّفات الجهاز
const invId = uuid();
assert.equal((await post(addInvoice, '/api/invoices', { id: invId, patient_id: pid.toLowerCase(), total: 5000 }, { token: T.acc })).status, 201, 'فاتورة لمريض أُنشئ بمعرّف الجهاز');
assert.equal((await post(addInvoice, '/api/invoices', { id: invId, patient_id: pid, total: 100 }, { token: T.acc })).status, 409, 'معرّف فاتورة مكرر');
assert.equal((await post(addInvoice, '/api/invoices', { id: 'x', patient_id: pid, total: 100 }, { token: T.acc })).status, 400);
assert.equal(raw.prepare('SELECT COUNT(*) AS n FROM patients WHERE id = ?').get(pid.toLowerCase()).n, 1);
// تزامن متسابق على رقم الملف: لا يفشل ولا يتكرر
const racers = await Promise.all(Array.from({ length: 6 }, (_, i) => post(addPatient, '/api/patients', { id: uuid(), full_name: 'متسابق ' + i }, { token: T.rec })));
assert.ok(racers.every((x) => x.status === 201), 'كل الطلبات المتزامنة تنجح');
assert.equal(new Set(racers.map((x) => x.body.file_no)).size, 6, 'أرقام الملفات فريدة');

// ===== 3) الدفعات المسجَّلة بلا إنترنت =====
const iso = (ms) => new Date(Date.now() + ms).toISOString();
const offline = (extra = {}) => ({ 'x-offline-queued': '1', 'x-client-time': iso(-5 * 60000), ...extra });
const pay = (invoice, body, headers = {}, token = T.acc) => post(payInvoice, '/api/x', body, { token, params: { id: invoice }, headers });
const paidOf = (id) => ({ ...raw.prepare('SELECT paid, status FROM invoices WHERE id = ?').get(id) });
assert.equal((await pay(invId, { amount: 4000, method: 'cash' })).status, 200, 'دفعة عادية');
r = await pay(invId, { amount: 3000, method: 'cash' }, offline());
assert.equal(r.status, 200); assert.equal(r.body.status, 'review'); assert.equal(r.body.reason, 'المبلغ يتجاوز المتبقي على الفاتورة');
assert.deepEqual(paidOf(invId), { paid: 4000, status: 'open' }, 'الدفعة للمراجعة لا تمسّ رصيد الفاتورة');
const rv = raw.prepare("SELECT status, recorded_offline, client_time, review_reason FROM payments WHERE id = ?").get(r.body.payment_id);
assert.equal(rv.status, 'review'); assert.equal(rv.recorded_offline, 1); assert.ok(rv.client_time, 'وقت الجهاز محفوظ');
assert.equal((await pay(invId, { amount: 3000, method: 'cash' })).status, 409, 'وبلا إنترنت: التجاوز يُرفض كما كان');
r = await pay(invId, { amount: 1000, method: 'cash' }, offline());
assert.equal(r.body.status, 'applied'); assert.deepEqual(paidOf(invId), { paid: 5000, status: 'paid' });
assert.equal(raw.prepare('SELECT recorded_offline AS o FROM payments WHERE id = ?').get(r.body.payment_id).o, 1, 'مطبَّقة ومعلَّمة أنها سُجّلت بلا إنترنت');
r = await pay(invId, { amount: 500, method: 'cash' }, offline());
assert.equal(r.body.status, 'review'); assert.equal(r.body.reason, 'الفاتورة مسددة بالكامل');
const voidInv = (await post(addInvoice, '/api/invoices', { patient_id: first.id, total: 300 }, { token: T.acc })).body.id;
await call(patchInvoice, { method: 'PATCH', token: T.acc, params: { id: voidInv }, body: { status: 'void' } });
r = await pay(voidInv, { amount: 100, method: 'cash' }, offline());
assert.equal(r.body.status, 'review'); assert.equal(r.body.reason, 'الفاتورة ملغاة'); assert.equal(paidOf(voidInv).status, 'void');
assert.equal((await pay('nope', { amount: 1, method: 'cash' }, offline())).status, 404, 'فاتورة غير موجودة');
// رقم عملية بنكك مكرر من جهازين: لا تُسجَّل مرتين (النقل واحد)
const bkInv = (await post(addInvoice, '/api/invoices', { patient_id: first.id, total: 9000 }, { token: T.acc })).body.id;
assert.equal((await pay(bkInv, { amount: 2000, method: 'bankak', reference: 'BK-OFF-1' }, offline())).body.status, 'applied');
const dup = await pay(bkInv, { amount: 2000, method: 'bankak', reference: 'BK-OFF-1' }, offline());
assert.equal(dup.status, 409); assert.deepEqual(paidOf(bkInv), { paid: 2000, status: 'open' });
// إعادة إرسال الدفعة نفسها بمفتاح منع التكرار: دفعة واحدة
const idemPay = { amount: 700, method: 'cash' };
const k1 = await pay(bkInv, idemPay, offline({ 'idempotency-key': key('p') })); const k2 = await pay(bkInv, idemPay, offline({ 'idempotency-key': key('p') }));
assert.equal(k1.body.payment_id, k2.body.payment_id); assert.deepEqual(paidOf(bkInv), { paid: 2700, status: 'open' }, 'لا تُحتسب مرتين');
// قائمة المراجعة والحسم
const rl = await call(reviewList, { token: T.acc });
assert.equal(rl.status, 200); assert.equal(rl.body.payments.length, 3);
assert.ok(rl.body.payments.every((p) => p.collector === 'محاسب' && p.patient_name && !('tenant_id' in p)));
assert.ok(rl.body.payments.some((p) => p.review_reason === 'الفاتورة ملغاة'));
assert.equal((await call(reviewList, { token: T.admin })).status, 200, 'المدير يرى (invoices.read)');
for (const t of [T.rec, T.doc]) assert.equal((await call(reviewList, { token: t })).status, 403);
assert.equal((await call(reviewList, { token: T.accAmal })).body.payments.length, 0, 'عزل المستشفيات');
const target = rl.body.payments[0].id;
const resolve = (id, note, token = T.acc) => post(resolvePayment, '/api/x', { note }, { token, params: { id } });
assert.equal((await resolve(target, 'ن')).status, 400, 'ملاحظة قصيرة');
assert.equal((await resolve(target, 'أُعيد المبلغ للمريض', T.admin)).status, 403, 'المدير لا يحسم (لا يحصّل)');
assert.equal((await resolve(target, 'أُعيد المبلغ للمريض', T.accAmal)).status, 404, 'مستشفى آخر');
assert.equal((await resolve(target, 'أُعيد المبلغ للمريض')).status, 200);
assert.equal((await resolve(target, 'مرة ثانية')).status, 404, 'لا تُحسم مرتين');
assert.equal((await call(reviewList, { token: T.acc })).body.payments.length, 2);
assert.equal(raw.prepare('SELECT status, resolved_note FROM payments WHERE id = ?').get(target).status, 'resolved');
// تقارير وتدقيق محاسبي
const sum = (await call(reportSummary, { path: '/api/reports/summary', token: T.acc })).body;
const stillOpen = rl.body.payments.filter((x) => x.id !== target);
assert.equal(sum.review.count, 2); assert.equal(sum.review.total, stillOpen.reduce((a, x) => a + x.amount, 0), 'مجموع ما بقي للمراجعة (الأحدث حُسم أولًا)');
assert.equal(sum.revenue.total, raw.prepare("SELECT SUM(p.amount) AS s FROM payments p WHERE p.tenant_id = ?").get(tid).s, 'الإيراد يشمل كل ما قُبض فعلًا، ومنه ما للمراجعة');
const bad = raw.prepare("SELECT i.id FROM invoices i WHERE i.tenant_id = ? AND i.paid <> COALESCE((SELECT SUM(p.amount) FROM payments p WHERE p.invoice_id = i.id AND p.tenant_id = i.tenant_id AND p.status = 'applied'), 0)").all(tid);
assert.equal(bad.length, 0, 'رصيد كل فاتورة = مجموع دفعاتها المطبَّقة فقط');
const ev = (await call(listAudit, { token: T.admin })).body.events;
assert.ok(ev.some((e) => e.action === 'invoice.pay' && e.detail === 'cash:3000:review') && ev.some((e) => e.action === 'payment.resolve'), 'تسجيل النشاط يميز الدفعات للمراجعة والحسم');
const pl = (await call(listPayments, { token: T.acc, params: { id: invId } })).body.payments;
assert.ok(pl.some((p) => p.status === 'review' && p.recorded_offline === 1) && pl.some((p) => p.status === 'applied'), 'سجل دفعات الفاتورة يُظهر الحالة');

// ===== 4) حجز سُجّل بلا إنترنت: وقت الجهاز لا وقت الوصول =====
const quarter = (ms) => { const d = new Date(ms); d.setUTCSeconds(0, 0); d.setUTCMinutes(Math.floor(d.getUTCMinutes() / 15) * 15); return d.toISOString().slice(0, 16).replace('T', ' '); };
const khr = (ms) => quarter(Date.now() + 2 * 3600000 + ms); // بتوقيت الخرطوم
const slotPast = khr(-3600000);                     // قبل ساعة
const book = (at, headers = {}, patient = first.id) => post(addAppt, '/api/appointments', { patient_id: patient, doctor_id: docId, starts_at: at }, { token: T.rec, headers });
assert.equal((await book(slotPast)).status, 400, 'بلا ترويسة: الماضي مرفوض');
assert.equal((await book(slotPast, { 'x-offline-queued': '1', 'x-client-time': iso(-2 * 3600000) })).status, 201, 'حُجز بوقت جهاز كان فيه الموعد قادمًا: يُقبل عند المزامنة');
assert.equal((await book(khr(-7200000), { 'x-offline-queued': '1', 'x-client-time': iso(-30 * 60000) })).status, 400, 'حُجز بعد أن مضى وقته فعلًا: يُرفض');
assert.equal((await book(khr(-3600000 * 3), { 'x-offline-queued': '1', 'x-client-time': iso(-10 * 86400000) })).status, 400, 'وقت جهاز أقدم من 7 أيام يُتجاهل');
assert.equal((await book(khr(-1800000), { 'x-offline-queued': '1', 'x-client-time': iso(3600000) })).status, 400, 'ساعة جهاز في المستقبل لا تفتح ثغرة');
assert.equal((await book(khr(-1800000), { 'x-client-time': iso(-3 * 3600000) })).status, 400, 'وقت الجهاز بلا ترويسة «بلا إنترنت» لا يُعتمد');

// ===== 5) ترحيل ناقص =====
raw.exec('DROP TABLE idempotency');
const hm = await call(health, { token: platform });
assert.equal(hm.body.ok, false); assert.ok(hm.body.missing.some((m) => m.migration === '006_offline.sql' && m.item === 'جدول idempotency'));
const noTable = await post(addPatient, '/api/patients', { full_name: 'x y z' }, { token: T.rec, headers: { 'idempotency-key': key('z') } });
assert.equal(noTable.status, 503); assert.ok(noTable.body.error.includes('ترحيل'));
assert.equal((await post(addPatient, '/api/patients', { full_name: 'بلا مفتاح تعمل' }, { token: T.rec })).status, 201, 'العمليات بلا مفتاح تبقى سليمة');

console.log('offline-sync: كل الاختبارات نجحت');

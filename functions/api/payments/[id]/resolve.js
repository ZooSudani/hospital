import { fail, json, readJson } from '../../../../lib/http.js';
import { has } from '../../../../lib/permissions.js';
import { repoFor } from '../../../../lib/repo.js';

// حسم دفعة «للمراجعة» بملاحظة (مثلًا: أُعيد المبلغ للمريض، أو قُيّد رصيدًا له). تحتاج صلاحية التحصيل.
export async function onRequestPost({ request, params, env, data }) {
  if (!has(data.auth, 'invoices.collect')) return fail(403, 'غير مسموح');
  const b = await readJson(request);
  const note = String(b?.note || '').trim().slice(0, 300);
  if (note.length < 3) return fail(400, 'اكتب ملاحظة الحسم (3 أحرف على الأقل)');
  const repo = repoFor(env, data.auth);
  if (!(await repo.invoices.resolvePayment(params.id, note, data.auth.uid))) return fail(404, 'الدفعة غير موجودة أو حُسمت من قبل');
  await repo.audit.log('payment.resolve', params.id.slice(0, 8), 'resolved');
  return json({ ok: true });
}

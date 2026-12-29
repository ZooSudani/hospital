import { fail, json } from '../../../lib/http.js';
import { has } from '../../../lib/permissions.js';
import { repoFor } from '../../../lib/repo.js';

// دفعات سُجّلت بلا إنترنت وتعذّر تطبيقها على الفاتورة (تجاوزت المتبقي أو أُغلقت الفاتورة): تنتظر حسم المحاسب
export async function onRequestGet({ env, data }) {
  if (!has(data.auth, 'invoices.read')) return fail(403, 'غير مسموح');
  return json({ payments: await repoFor(env, data.auth).invoices.reviewPayments() });
}

import { fail, json, readJson } from '../../../lib/http.js';
import { isUuid, normId } from '../../../lib/ids.js';
import { has } from '../../../lib/permissions.js';
import { repoFor } from '../../../lib/repo.js';

export async function onRequestGet({ request, env, data }) {
  if (!has(data.auth, 'invoices.read')) return fail(403, 'غير مسموح');
  const patientId = new URL(request.url).searchParams.get('patient_id');
  return json({ invoices: await repoFor(env, data.auth).invoices.list(patientId) });
}

export async function onRequestPost({ request, env, data }) {
  if (!has(data.auth, 'invoices.create')) return fail(403, 'غير مسموح');
  const b = await readJson(request);
  if (!b) return fail(400, 'طلب غير صالح');
  const total = Number(b.total);
  if (!Number.isInteger(total) || total < 1 || total > 1_000_000_000) return fail(400, 'المبلغ رقم صحيح موجب');

  const repo = repoFor(env, data.auth);
  const patient = await repo.patients.get(normId(b.patient_id));
  if (!patient) return fail(400, 'المريض غير موجود');
  if (b.id !== undefined && !isUuid(b.id)) return fail(400, 'معرّف غير صالح');
  let created;
  try {
    created = await repo.invoices.create({ id: b.id ? String(b.id).toLowerCase() : undefined, patient_id: patient.id, total });
  } catch (e) {
    if (String(e).includes('UNIQUE')) return fail(409, 'هذا المعرّف مستخدم من قبل');
    throw e;
  }
  await repo.audit.log('invoice.create', created.id.slice(0, 8), String(total));
  return json(created, 201);
}

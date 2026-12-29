import { fail, json, readJson } from '../../../lib/http.js';
import { clientTimeMs, normId } from '../../../lib/ids.js';
import { has } from '../../../lib/permissions.js';
import { repoFor } from '../../../lib/repo.js';

const DATE = /^\d{4}-\d{2}-\d{2}$/;
const todayKhartoum = () => new Date(Date.now() + 2 * 3600 * 1000).toISOString().slice(0, 10); // توقيت السودان UTC+2
const nowKhartoum = (ms = Date.now()) => new Date(ms + 2 * 3600 * 1000).toISOString().slice(0, 16).replace('T', ' ');
const MAX_DAYS_AHEAD = 730;

// يقبل "YYYY-MM-DD HH:MM" أو "YYYY-MM-DDTHH:MM"، ويشترط أن تكون الدقائق 00 أو 15 أو 30 أو 45
function normalizeSlot(v) {
  const s = String(v || '').trim().replace('T', ' ').slice(0, 16);
  if (!/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/.test(s)) return null;
  const d = new Date(`${s.replace(' ', 'T')}:00Z`);
  if (Number.isNaN(d.getTime()) || d.toISOString().slice(0, 16).replace('T', ' ') !== s) return null;
  return [0, 15, 30, 45].includes(d.getUTCMinutes()) ? s : null;
}

export async function onRequestGet({ request, env, data }) {
  if (!has(data.auth, 'appointments.read')) return fail(403, 'غير مسموح');
  const date = new URL(request.url).searchParams.get('date') || todayKhartoum();
  if (!DATE.test(date)) return fail(400, 'التاريخ بصيغة YYYY-MM-DD');
  // من لا يملك appointments.all يرى مواعيده هو فقط
  const doctorOnly = has(data.auth, 'appointments.all') ? null : data.auth.uid;
  return json({ date, appointments: await repoFor(env, data.auth).appointments.list(date, doctorOnly) });
}

export async function onRequestPost({ request, env, data }) {
  if (!has(data.auth, 'appointments.book')) return fail(403, 'غير مسموح');
  const b = await readJson(request);
  if (!b) return fail(400, 'طلب غير صالح');

  const starts_at = normalizeSlot(b.starts_at);
  if (!starts_at) return fail(400, 'الموعد بصيغة صحيحة، وبدقائق 00 أو 15 أو 30 أو 45');
  // لا حجز في وقت مضى، سواء في السنة أو الشهر أو اليوم أو الساعة أو الدقيقة (المقارنة على الدقيقة كاملة بتوقيت الخرطوم)
  // حجز سُجّل بلا إنترنت يُقاس بوقت جهازه عند التسجيل (إن كان معقولًا)، لا بوقت وصوله، وإلا ضاع حجز صحيح لأن وقته مرّ أثناء الانقطاع
  const ct = clientTimeMs(request);
  if (starts_at < nowKhartoum(ct ? Math.min(Date.now(), ct) : Date.now())) return fail(400, 'لا يمكن الحجز في وقت مضى. اختر وقتًا قادمًا');
  const limit = new Date(`${todayKhartoum()}T00:00:00Z`); limit.setUTCDate(limit.getUTCDate() + MAX_DAYS_AHEAD);
  if (starts_at.slice(0, 10) > limit.toISOString().slice(0, 10)) return fail(400, 'الموعد بعيد جدًا. الحد الأقصى سنتان من اليوم');
  const reason = b.reason ? String(b.reason).trim().slice(0, 200) : null;

  const repo = repoFor(env, data.auth);
  const patient = await repo.patients.get(normId(b.patient_id));
  if (!patient) return fail(400, 'المريض غير موجود');
  const doctor = await repo.staff.get(normId(b.doctor_id));
  if (!doctor || doctor.role !== 'doctor' || !doctor.active) return fail(400, 'الطبيب غير موجود أو غير فعّال');

  try {
    const created = await repo.appointments.create({ patient_id: patient.id, doctor_id: doctor.id, starts_at, reason });
    await repo.audit.log('appointment.create', created.id, starts_at);
    return json(created, 201);
  } catch (e) {
    // الفهرس الفريد (tenant_id, doctor_id, starts_at) للمواعيد المحجوزة يمنع الحجز المزدوج في القاعدة نفسها
    if (String(e).includes('UNIQUE')) return fail(409, 'هذا الوقت محجوز للطبيب. اختر وقتًا آخر');
    throw e;
  }
}

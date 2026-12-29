// معرّفات يولّدها الجهاز (للعمل بلا إنترنت) ووقت الجهاز للطلبات المسجَّلة بلا اتصال
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
export const isUuid = (v) => typeof v === 'string' && UUID.test(v);

// وقت جهاز الطلب الذي سُجِّل بلا إنترنت: يُعتمد إن كان معقولًا (ليس أقدم من 7 أيام ولا أحدث من الآن بأكثر من 5 دقائق)،
// وإلا يُتجاهل فيُعامل الطلب بوقت الخادم. ساعة جهاز خاطئة لا تفتح ثغرة لأن الأخذ بالأقدم بين الوقتين فقط.
export function clientTimeMs(request) {
  if (request.headers.get('x-offline-queued') !== '1') return null;
  const t = Date.parse(request.headers.get('x-client-time') || '');
  const now = Date.now();
  return Number.isFinite(t) && t >= now - 7 * 86400000 && t <= now + 5 * 60000 ? t : null;
}

// المراجع إلى معرّفات الجهاز تُطابَق بأحرف صغيرة (كما تُحفظ)، فلا يضيع مريض لأن جهازًا كتب المعرّف بأحرف كبيرة
export const normId = (v) => (isUuid(v) ? v.toLowerCase() : String(v ?? ''));

import http from 'k6/http';
import { check, sleep } from 'k6';
import { SharedArray } from 'k6/data';

const baseURL = (__ENV.BASE_URL || '').replace(/\/$/, '');
const host = baseURL ? new URL(baseURL).hostname.toLowerCase() : '';
const stagingHosts = (__ENV.STAGING_HOSTS || '').split(',').map((value) => value.trim().toLowerCase()).filter(Boolean);
const productionURL = (__ENV.PRODUCTION_URL || '').replace(/\/$/, '').toLowerCase();
if (__ENV.TARGET_ENV !== 'staging') throw new Error('Refusing load test: TARGET_ENV must equal staging.');
if (!baseURL || !stagingHosts.includes(host)) throw new Error('Refusing load test: BASE_URL host must exactly match STAGING_HOSTS.');
if (productionURL && baseURL.toLowerCase() === productionURL) throw new Error('Refusing load test: BASE_URL matches PRODUCTION_URL.');
if (/(^|[.-])(prod|production|live)([.-]|$)/.test(host)) throw new Error('Refusing load test: production-like hostname is prohibited.');
if (!__ENV.STAGING_KB_ID || !__ENV.STAGING_TOKEN || !__ENV.PDF_FIXTURE || !__ENV.OCR_PDF_FIXTURE) {
  throw new Error('Set STAGING_KB_ID, STAGING_TOKEN, PDF_FIXTURE and OCR_PDF_FIXTURE for staging data.');
}

const fixtures = new SharedArray('staging pdf fixtures', () => [
  { name: 'text.pdf', data: open(__ENV.PDF_FIXTURE, 'b'), contentType: 'application/pdf' },
  { name: 'scanned.pdf', data: open(__ENV.OCR_PDF_FIXTURE, 'b'), contentType: 'application/pdf' },
]);
const auth = { Authorization: `Bearer ${__ENV.STAGING_TOKEN}` };
const jsonHeaders = { ...auth, 'Content-Type': 'application/json' };

export const options = {
  scenarios: {
    concurrent_chat: {
      executor: 'ramping-vus', startVUs: 0,
      stages: [{ duration: '2m', target: 8 }, { duration: '5m', target: 20 }, { duration: '2m', target: 0 }],
      exec: 'chatScenario',
    },
    mixed_pdf_ocr_indexing: {
      executor: 'ramping-vus', startVUs: 0,
      stages: [{ duration: '2m', target: 2 }, { duration: '5m', target: 6 }, { duration: '2m', target: 0 }],
      exec: 'indexScenario',
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.05'],
    'http_req_duration{scenario:concurrent_chat}': ['p(95)<45000'],
  },
};

export function chatScenario() {
  const response = http.post(`${baseURL}/api/v1/chat`, JSON.stringify({
    scope_type: 'folder', scope_id: __ENV.STAGING_KB_ID,
    question: 'Summarize the main points in the staging test documents.',
  }), { headers: jsonHeaders, timeout: '60s' });
  check(response, { 'chat returns 200': (r) => r.status === 200 });
  sleep(1);
}

export function indexScenario() {
  const fixture = fixtures[(__VU + __ITER) % fixtures.length];
  const response = http.post(
    `${baseURL}/api/v1/knowledge-bases/${__ENV.STAGING_KB_ID}/documents`,
    { file: http.file(fixture.data, fixture.name, fixture.contentType) },
    { headers: auth, timeout: '90s' },
  );
  const accepted = check(response, {
    'index upload accepted': (r) => r.status === 202,
    'upload response contains document id': (r) => Boolean(r.json('document.id')),
  });
  if (accepted) {
    const id = response.json('document.id');
    const status = http.get(`${baseURL}/api/v1/knowledge-bases/${__ENV.STAGING_KB_ID}/documents/${id}/status`, { headers: auth, timeout: '30s' });
    check(status, { 'index status available': (r) => r.status === 200 });
  }
  sleep(2);
}

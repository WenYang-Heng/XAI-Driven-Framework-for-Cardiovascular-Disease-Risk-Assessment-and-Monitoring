import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { createServer } from 'vite';

// Use the actual Supabase client with offline HTTP responses and no local credentials.
const authOrigin = 'https://auth.example.invalid';
const vite = await createServer({
  configFile: false,
  envFile: false,
  define: {
    'import.meta.env.VITE_SUPABASE_URL': JSON.stringify(authOrigin),
    'import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY': JSON.stringify('test-public-key'),
  },
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
});
after(() => vite.close());
const { authenticate } = await vite.ssrLoadModule('/src/pages/auth/AuthPage.tsx');
const { sessionHeaders, supabase } = await vite.ssrLoadModule('/src/lib/supabase.ts');
const { applicationStatus, listApplications, reviewApplication } = await vite.ssrLoadModule('/src/lib/expertApplications.ts');
after(() => supabase.auth.stopAutoRefresh());

const form = {
  mode: 'register', fullName: 'Demo Patient', email: 'demo@example.invalid',
  password: 'test-only', confirmPassword: 'test-only',
};
const user = { id: 'demo', email: form.email, app_metadata: {}, user_metadata: { full_name: form.fullName, role: 'ADMIN' } };
const session = { user, access_token: 'test-session', refresh_token: 'test-refresh', token_type: 'bearer', expires_in: 3600 };

test('registration starts a session and opens the patient workspace without a second login', async (t) => {
  const calls = t.mock.method(globalThis, 'fetch', async (url, init) => {
    if (url === authOrigin + '/auth/v1/signup') {
      assert.equal(init.method, 'POST');
      const payload = JSON.parse(init.body);
      assert.equal(payload.email, form.email);
      assert.deepEqual(payload.data, { full_name: form.fullName });
      return Response.json(session);
    }
    assert.ok(url.endsWith('/api/profile'));
    assert.equal(init.headers.Authorization, 'Bearer test-session');
    assert.equal(init.method, 'POST');
    assert.deepEqual(JSON.parse(init.body), { user_id: user.id, email: user.email, full_name: form.fullName });
    return Response.json({ profile: { full_name: form.fullName } });
  });
  const result = await authenticate(form);
  assert.equal(calls.mock.callCount(), 2);
  assert.equal(result.status, 'authenticated');
  assert.equal(result.user.role, 'general-user');
  assert.equal(result.user.fullName, form.fullName);
  assert.deepEqual(await sessionHeaders(), { Authorization: 'Bearer test-session' });
});

test('an expert signup submits only a request and keeps patient access while pending', async (t) => {
  const calls = t.mock.method(globalThis, 'fetch', async (url, init) => {
    if (url === authOrigin + '/auth/v1/signup') {
      const metadata = JSON.parse(init.body).data;
      assert.deepEqual(metadata, { full_name: 'Demo Expert', requested_role: 'DOMAIN_EXPERT' });
      return Response.json({ ...session, user: { ...user, user_metadata: { ...metadata, role: 'DOMAIN_EXPERT' } } });
    }
    assert.ok(url.endsWith('/api/profile'));
    assert.equal(JSON.parse(init.body).role, undefined);
    return Response.json({ profile: { full_name: 'Demo Expert', role: 'ADMIN' } });
  });
  const result = await authenticate({ ...form, accountType: 'domain-expert', fullName: ' Demo Expert ' });
  assert.equal(result.user.role, 'general-user');
  assert.equal(result.user.expertRequested, true);
  assert.equal(calls.mock.callCount(), 2);
});

test('expert requests require a name and cannot request admin through the registration form', async (t) => {
  const calls = t.mock.method(globalThis, 'fetch', async (url, init) => {
    if (url === authOrigin + '/auth/v1/signup') {
      assert.deepEqual(JSON.parse(init.body).data, { full_name: form.fullName });
      return Response.json(session);
    }
    return Response.json({ profile: { full_name: form.fullName } });
  });
  await assert.rejects(authenticate({ ...form, accountType: 'domain-expert', fullName: '  ' }), /full name/i);
  assert.equal(calls.mock.callCount(), 0);
  const result = await authenticate({ ...form, accountType: 'admin' });
  assert.equal(result.user.role, 'general-user');
  assert.equal(result.user.expertRequested, false);
});

test('request reads use the active session and status changes target one pending account', async (t) => {
  const application = { user_id: 'demo', full_name: 'Applicant', status: 'pending' };
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    if (url === authOrigin + '/auth/v1/token?grant_type=password') return Response.json(session);
    const target = new URL(url);
    assert.equal(target.origin + target.pathname, authOrigin + '/rest/v1/domain_expert_applications');
    assert.equal(new Headers(init.headers).get('Authorization'), 'Bearer test-session');
    if (init.method === 'PATCH') {
      assert.equal(target.searchParams.get('user_id'), 'eq.demo');
      assert.equal(target.searchParams.get('status'), 'eq.pending');
      assert.deepEqual(JSON.parse(init.body), { status: 'approved' });
      return Response.json([{ ...application, status: 'approved' }]);
    }
    if (target.searchParams.get('select') === 'status') {
      assert.equal(target.searchParams.get('user_id'), 'eq.demo');
      return Response.json([{ status: 'pending' }]);
    }
    return Response.json([application]);
  });
  const { error } = await supabase.auth.signInWithPassword({ email: form.email, password: form.password });
  assert.equal(error, null);
  assert.equal(await applicationStatus('demo'), 'pending');
  assert.deepEqual(await listApplications(), [application]);
  assert.equal((await reviewApplication('demo', 'approved')).status, 'approved');
});

test('a stale or denied approval never displays a successful decision', async (t) => {
  t.mock.method(globalThis, 'fetch', async () => Response.json([]));
  await assert.rejects(reviewApplication('demo', 'rejected'), /no longer available/);
  await assert.rejects(applicationStatus('demo'), /couldn't confirm/);
});

test('a signup without its own session cannot create a profile or open a workspace', async (t) => {
  const calls = t.mock.method(globalThis, 'fetch', async (url) => {
    assert.equal(url, authOrigin + '/auth/v1/signup');
    return Response.json(user);
  });
  await assert.rejects(authenticate(form), /did not start a session/);
  assert.equal(calls.mock.callCount(), 1);
});

test('a failed registration never writes a profile', async (t) => {
  const calls = t.mock.method(globalThis, 'fetch', async () =>
    Response.json({ msg: 'Account already exists' }, { status: 422 }));
  await assert.rejects(authenticate(form), /Account already exists/);
  assert.equal(calls.mock.callCount(), 1);
});

test('if profile setup fails after signup, the next login finishes setup without signing up again', async (t) => {
  let writes = 0;
  const calls = t.mock.method(globalThis, 'fetch', async (url, init) => {
    if (url.startsWith(authOrigin)) return Response.json(session);
    if (url.endsWith('/api/profile/demo')) return new Response(null, { status: 404 });
    assert.ok(url.endsWith('/api/profile'));
    assert.equal(init.headers.Authorization, 'Bearer test-session');
    writes += 1;
    return writes === 1
      ? new Response(null, { status: 503 })
      : Response.json({ profile: { full_name: form.fullName } });
  });
  await assert.rejects(authenticate(form), /account was created.*Sign in again/);
  const result = await authenticate({ ...form, mode: 'login' });
  assert.equal(result.status, 'authenticated');
  assert.deepEqual(calls.mock.calls.map(({ arguments: [url] }) => new URL(url).pathname), [
    '/auth/v1/signup', '/api/profile', '/auth/v1/token', '/api/profile/demo', '/api/profile',
  ]);
});

test('a temporary profile lookup failure does not overwrite an existing profile', async (t) => {
  const calls = t.mock.method(globalThis, 'fetch', async (url) => url.startsWith(authOrigin)
    ? Response.json(session)
    : new Response(null, { status: 503 }));
  await assert.rejects(authenticate({ ...form, mode: 'login' }), /load your profile/);
  assert.equal(calls.mock.callCount(), 2);
});

test('a returning user keeps their saved profile and administrator-assigned role', async (t) => {
  const calls = t.mock.method(globalThis, 'fetch', async (url, init) => {
    if (url === authOrigin + '/auth/v1/token?grant_type=password') {
      return Response.json({ ...session, user: { ...user, app_metadata: { role: 'DOMAIN_EXPERT' } } });
    }
    assert.ok(url.endsWith('/api/profile/demo'));
    assert.equal(init.headers.Authorization, 'Bearer test-session');
    assert.equal(init.method ?? 'GET', 'GET');
    return Response.json({ profile: { full_name: 'Saved name', role: 'ADMIN' } });
  });
  const result = await authenticate({ ...form, mode: 'login' });
  assert.equal(calls.mock.callCount(), 2);
  assert.equal(result.user.role, 'domain-expert');
  assert.equal(result.user.fullName, 'Saved name');
});

test('password recovery still requests a reset email', async (t) => {
  const previous = globalThis.window;
  globalThis.window = { location: { origin: 'https://demo.example.invalid', pathname: '/login' } };
  t.after(() => { if (previous === undefined) delete globalThis.window; else globalThis.window = previous; });
  const calls = t.mock.method(globalThis, 'fetch', async (url, init) => {
    const target = new URL(url);
    assert.equal(target.origin + target.pathname, authOrigin + '/auth/v1/recover');
    assert.equal(target.searchParams.get('redirect_to'), 'https://demo.example.invalid/login');
    assert.equal(JSON.parse(init.body).email, form.email);
    return Response.json({});
  });
  assert.equal((await authenticate({ ...form, mode: 'forgot-password' })).status, 'reset_email_sent');
  assert.equal(calls.mock.callCount(), 1);
});

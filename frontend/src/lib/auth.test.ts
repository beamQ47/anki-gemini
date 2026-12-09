import test from 'node:test';
import assert from 'node:assert/strict';
import {
  AuthApiError,
  consumeAuthCallbackFromUrl,
  getStoredSession,
  isEmailNotConfirmedError,
  resetPublicConfigCacheForTests,
  saveSession,
  signUp,
  translateAuthError,
} from './api';

function setupBrowserMocks(initialHash = '') {
  const store = new Map<string, string>();
  const mockLocalStorage = {
    getItem: (k: string) => (store.has(k) ? store.get(k)! : null),
    setItem: (k: string, v: string) => {
      store.set(k, String(v));
    },
    removeItem: (k: string) => {
      store.delete(k);
    },
    clear: () => store.clear(),
  };

  let currentHash = initialHash;
  const replaceCalls: string[] = [];
  const mockWindow = {
    location: {
      origin: 'https://anki.example.com',
      pathname: '/',
      search: '',
      get hash() {
        return currentHash;
      },
      set hash(v: string) {
        currentHash = v;
      },
    },
    history: {
      replaceState: (_data: unknown, _title: string, url: string) => {
        replaceCalls.push(url);
        const hashIdx = url.indexOf('#');
        currentHash = hashIdx >= 0 ? url.slice(hashIdx) : '';
      },
    },
  };

  Object.defineProperty(globalThis, 'localStorage', {
    value: mockLocalStorage,
    configurable: true,
    writable: true,
  });
  Object.defineProperty(globalThis, 'window', {
    value: mockWindow,
    configurable: true,
    writable: true,
  });

  return { store, replaceCalls, getHash: () => currentHash };
}

test('translateAuthError maps Supabase codes and messages to Ukrainian', () => {
  assert.equal(
    translateAuthError('Invalid login credentials', 'invalid_credentials'),
    'Невірна електронна пошта або пароль.'
  );
  assert.equal(
    translateAuthError('Email not confirmed', 'email_not_confirmed'),
    'Електронну пошту ще не підтверджено. Перевірте лист або надішліть його повторно.'
  );
  assert.equal(
    translateAuthError('User already registered', 'user_already_exists'),
    'Користувач із цією поштою вже зареєстрований. Спробуйте увійти.'
  );
  assert.equal(
    translateAuthError('Password should be at least 6 characters', 'weak_password'),
    'Пароль занадто короткий (мінімум 6 символів).'
  );
  assert.equal(
    translateAuthError('Email link is invalid or has expired', 'otp_expired'),
    'Посилання недійсне або його термін дії закінчився. Запросіть новий лист.'
  );
  assert.equal(
    translateAuthError('For security purposes, you can only request this after 55 seconds'),
    'Забагато спроб. Зачекайте хвилину й спробуйте знову.'
  );
  assert.equal(
    isEmailNotConfirmedError(new AuthApiError('Електронну пошту ще не підтверджено.', 'email_not_confirmed')),
    true
  );
});

test('signUp handles immediate session, confirmation required, and already-registered identities: []', async () => {
  setupBrowserMocks();
  resetPublicConfigCacheForTests();

  let lastSignupUrl = '';
  let lastSignupBody: Record<string, unknown> = {};
  let mode: 'session' | 'confirm' | 'exists' = 'session';

  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url === '/api/config') {
      return new Response(
        JSON.stringify({
          supabaseUrl: 'https://proj.supabase.co',
          supabaseAnonKey: 'anon-key',
          authRequired: true,
        }),
        { status: 200 }
      );
    }
    if (url.startsWith('https://proj.supabase.co/auth/v1/signup')) {
      lastSignupUrl = url;
      lastSignupBody = JSON.parse(String(init?.body || '{}'));
      if (mode === 'session') {
        return new Response(
          JSON.stringify({
            access_token: 'tok-123',
            refresh_token: 'ref-123',
            expires_in: 3600,
            user: {
              id: 'u-1',
              email: 'alice@example.com',
              user_metadata: { display_name: 'Аліса' },
            },
          }),
          { status: 200 }
        );
      }
      if (mode === 'confirm') {
        return new Response(
          JSON.stringify({
            id: 'u-2',
            email: 'bob@example.com',
            identities: [{ id: 'id-1' }],
          }),
          { status: 200 }
        );
      }
      return new Response(
        JSON.stringify({
          id: 'u-3',
          email: 'existing@example.com',
          identities: [],
        }),
        { status: 200 }
      );
    }
    throw new Error(`Unexpected fetch: ${url}`);
  }) as typeof fetch;

  // 1. Immediate session (when autoconfirm enabled)
  mode = 'session';
  const r1 = await signUp('alice@example.com', 'secret123', 'Аліса');
  assert.equal(r1.needsConfirmation, false);
  assert.equal(r1.alreadyRegistered, undefined);
  assert.equal(r1.session?.accessToken, 'tok-123');
  assert.equal(r1.session?.displayName, 'Аліса');
  assert.ok(lastSignupUrl.includes('redirect_to=https%3A%2F%2Fanki.example.com%2F'));
  assert.deepEqual(lastSignupBody, {
    email: 'alice@example.com',
    password: 'secret123',
    data: { display_name: 'Аліса' },
  });
  assert.equal(getStoredSession()?.accessToken, 'tok-123');

  // 2. Email confirmation required
  saveSession(null);
  mode = 'confirm';
  const r2 = await signUp('bob@example.com', 'secret123');
  assert.equal(r2.session, null);
  assert.equal(r2.needsConfirmation, true);
  assert.equal(r2.alreadyRegistered, undefined);
  assert.equal(getStoredSession(), null);

  // 3. Existing user obfuscated response (identities: [])
  mode = 'exists';
  const r3 = await signUp('existing@example.com', 'secret123');
  assert.equal(r3.session, null);
  assert.equal(r3.needsConfirmation, false);
  assert.equal(r3.alreadyRegistered, true);
});

test('consumeAuthCallbackFromUrl handles signup confirmation, recovery, and error hashes and clears hash', async () => {
  resetPublicConfigCacheForTests();

  globalThis.fetch = (async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url === '/api/config') {
      return new Response(
        JSON.stringify({
          supabaseUrl: 'https://proj.supabase.co',
          supabaseAnonKey: 'anon-key',
          authRequired: true,
        }),
        { status: 200 }
      );
    }
    if (url === 'https://proj.supabase.co/auth/v1/user') {
      return new Response(
        JSON.stringify({
          id: 'u-99',
          email: 'user@example.com',
          user_metadata: { display_name: 'Тест' },
        }),
        { status: 200 }
      );
    }
    throw new Error(`Unexpected fetch: ${url}`);
  }) as typeof fetch;

  // 1. Signup confirmation hash
  const b1 = setupBrowserMocks('#access_token=acc-signup&refresh_token=ref-signup&expires_in=3600&type=signup');
  const res1 = await consumeAuthCallbackFromUrl();
  assert.equal(res1.kind, 'session');
  if (res1.kind === 'session') {
    assert.equal(res1.type, 'signup');
    assert.equal(res1.session.userId, 'u-99');
    assert.equal(res1.session.displayName, 'Тест');
  }
  assert.equal(b1.getHash(), '');
  assert.deepEqual(b1.replaceCalls, ['/']);
  assert.equal(getStoredSession()?.accessToken, 'acc-signup');

  // 2. Password recovery hash
  const b2 = setupBrowserMocks('#access_token=acc-rec&refresh_token=ref-rec&expires_in=3600&type=recovery');
  const res2 = await consumeAuthCallbackFromUrl();
  assert.equal(res2.kind, 'recovery');
  if (res2.kind === 'recovery') {
    assert.equal(res2.session.accessToken, 'acc-rec');
  }
  assert.equal(b2.getHash(), '');

  // 3. Error hash (expired OTP link)
  const b3 = setupBrowserMocks('#error=access_denied&error_code=otp_expired&error_description=Email+link+is+invalid+or+has+expired');
  const res3 = await consumeAuthCallbackFromUrl();
  assert.equal(res3.kind, 'error');
  if (res3.kind === 'error') {
    assert.equal(
      res3.message,
      'Посилання недійсне або його термін дії закінчився. Запросіть новий лист.'
    );
  }
  assert.equal(b3.getHash(), '');
});

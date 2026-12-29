/* eslint-disable @typescript-eslint/non-nullable-type-assertion-style */
import { type GetServerSidePropsContext } from 'next';
import {
  getServerSession,
  type NextAuthOptions,
  type DefaultSession,
  type User,
} from 'next-auth';
import { getToken } from 'next-auth/jwt';
import CredentialsProvider from 'next-auth/providers/credentials';
import { env } from '@/env.mjs';
import type { CkanResponse } from '@/schema/ckan.schema';
import AzureAdProvider from 'next-auth/providers/azure-ad';
import { randomUUID } from 'crypto';
import {
  hasRevocableSessionId,
  isSessionRevoked,
  revokeSession,
} from '@/server/sessionRevocation';
import {
  SESSION_IDLE_TIMEOUT_SECONDS,
  SESSION_UPDATE_AGE_SECONDS,
  endSession,
  isSessionExpired,
  isSessionIdle,
  readSession,
  startSession,
  touchSession,
  type StoredSession,
} from '@/server/sessionStore';
import {
  checkCkanSession,
  revokeCkanSessionToken,
  sysadminFromCkanSession,
} from '@/server/ckanSession';
import {
  clientIp,
  normalizeAccount,
  recordLoginSuccess,
} from '@/server/loginRateLimit';
import {
  ckanLoginHeaders,
  currentClientIp,
} from '@/server/loginClientIp';
import { safeAuthRedirect } from '@/server/authRedirect';

/**
 * Module augmentation for `next-auth` types. Allows us to add custom properties to the `session`
 * object and keep type safety.
 *
 * @see https://next-auth.js.org/getting-started/typescript#module-augmentation
 */
declare module 'next-auth' {
  interface Session extends DefaultSession {
    user: DefaultSession['user'] & {
      id: string;
      email: string;
      username: string;
      /** Present only on server-side sessions. Never sent to the browser. */
      apikey: string;
      sysadmin: boolean;
      //teams: { name: string; id: string }[]
      image: string;
    };
  }

  interface User {
    email: string;
    username: string;
    apikey: string;
    sysadmin: boolean;
    //teams: { name: string; id: string }[]
    image: string;
  }
}

declare module 'next-auth/jwt' {
  interface JWT {
    apikey?: string;
    sysadmin?: boolean;
    username?: string;
    image?: string;
    sid?: string;
    authTime?: number;
    lastActive?: number;
  }
}

function nowSeconds(): number {
  return Math.floor(Date.now() / 1000);
}

async function rejectSession(
  token: { sid?: string; exp?: number },
  reason: string
): Promise<never> {
  await revokeSession(token.sid, token.exp);
  await endSession(token.sid);
  throw new Error(reason);
}

function finiteTimestamp(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isFinite(value)
    ? value
    : undefined;
}

function sessionTimesFromToken(token: {
  authTime?: number;
  lastActive?: number;
  iat?: number;
}): StoredSession | null {
  const createdAt = finiteTimestamp(token.authTime);
  if (createdAt === undefined) {
    return null;
  }
  return {
    createdAt,
    lastActive:
      finiteTimestamp(token.lastActive) ??
      finiteTimestamp(token.iat) ??
      createdAt,
  };
}

async function enforceSessionLifetime(
  token: {
    sid?: string;
    exp?: number;
    authTime?: number;
    lastActive?: number;
    iat?: number;
  },
  startNewSession: boolean
): Promise<void> {
  if (!hasRevocableSessionId(token.sid)) {
    throw new Error('Session revoked');
  }

  if (startNewSession) {
    const session = await startSession(token.sid);
    token.authTime = session.createdAt;
    token.lastActive = session.lastActive;
    return;
  }

  const stored = await readSession(token.sid);
  const times = stored ?? sessionTimesFromToken(token);
  if (!times) {
    // Cookies issued before this store have no authTime. Bind them once so
    // later requests cannot recreate an expired record from a bare sid.
    const issuedAt = finiteTimestamp(token.iat);
    if (
      issuedAt === undefined ||
      nowSeconds() - issuedAt > SESSION_IDLE_TIMEOUT_SECONDS
    ) {
      await rejectSession(token, 'Session revoked');
    }
    const migrated = await startSession(token.sid);
    token.authTime = migrated.createdAt;
    token.lastActive = migrated.lastActive;
    return;
  }
  if (isSessionExpired(times) || isSessionIdle(times)) {
    await rejectSession(token, 'Session revoked');
  }

  const session = await touchSession(token.sid, times);
  token.authTime = session.createdAt;
  token.lastActive = session.lastActive;
}

async function syncSessionFromCkan(
  token: {
    sid?: string;
    apikey?: string;
    sysadmin?: boolean;
    exp?: number;
    authTime?: number;
    lastActive?: number;
    iat?: number;
  },
  startNewSession = false
): Promise<void> {
  // Pre-deployment cookies have no sid, so logout cannot record them and a
  // captured cookie would stay replayable if CKAN logout fails.
  if (!hasRevocableSessionId(token.sid)) {
    throw new Error('Session revoked');
  }
  if (await isSessionRevoked(token.sid)) {
    throw new Error('Session revoked');
  }
  // Without a CKAN token there is nothing to validate or revoke.
  if (!token.apikey) {
    throw new Error('Session has no CKAN token');
  }

  const status = await checkCkanSession(token.apikey, env.CKAN_URL);
  if (status.state === 'revoked') {
    // Remember a confirmed CKAN revocation so AUTH-04 cannot revive this
    // cookie if CKAN is later unreachable.
    await revokeSession(token.sid, token.exp);
    await endSession(token.sid);
    throw new Error('Session revoked');
  }
  // AUTH-04 keeps the login if CKAN is briefly unreachable. AUTH-05 still
  // drops sysadmin unless CKAN currently confirms it.
  token.sysadmin = sysadminFromCkanSession(status);
  await enforceSessionLifetime(token, startNewSession);
}

async function revokeCkanSession(
  apiKey: string | undefined
): Promise<void> {
  if (!apiKey) {
    return;
  }
  try {
    await revokeCkanSessionToken(apiKey, env.CKAN_URL);
  } catch (error) {
    console.error('Failed to revoke CKAN session token', error);
  }
}

/**
 * Options for NextAuth.js used to configure adapters, providers, callbacks, etc.
 *
 * @see https://next-auth.js.org/configuration/options
 */
export const authOptions: NextAuthOptions = {
  pages: {
    signIn: '/',
    signOut: '/',
    error: '/',
    verifyRequest: '/',
    newUser: '/',
  },
  session: {
    strategy: 'jwt',
    // Cookie/JWT lifetime is the idle window. Absolute expiry is enforced
    // from the server-side session record created at login.
    maxAge: SESSION_IDLE_TIMEOUT_SECONDS,
    updateAge: SESSION_UPDATE_AGE_SECONDS,
  },
  jwt: {
    maxAge: SESSION_IDLE_TIMEOUT_SECONDS,
  },
  events: {
    async signOut({ token }) {
      await revokeSession(
        typeof token?.sid === 'string' ? token.sid : undefined,
        typeof token?.exp === 'number' ? token.exp : undefined
      );
      await endSession(
        typeof token?.sid === 'string' ? token.sid : undefined
      );
      await revokeCkanSession(
        typeof token?.apikey === 'string' ? token.apikey : undefined
      );
    },
  },
  callbacks: {
    async redirect({ url, baseUrl }) {
      return safeAuthRedirect(url, baseUrl);
    },
    async jwt({ token, user, account }) {
      const startNewSession = Boolean(user);
      if (user) {
        token.apikey = user.apikey;
        token.sid = token.sid ?? randomUUID();
        // token.teams = user.teams
        token.sysadmin = user.sysadmin;
      }
      const isAzureAd = account?.provider === 'azure-ad';
      const isOkta = account?.provider === 'okta';
      if (isAzureAd || isOkta) {
        const reqBody: any = {
          email: user?.email,
          name: user?.name,
          id_token: account?.id_token,
        };
        if (isAzureAd) {
          reqBody.from_azure = true;
        }
        if (isOkta) {
          reqBody.from_okta = true;
        }
        if (account?.access_token) {
          const userRes = await fetch(
            `${process.env.CKAN_URL}/api/3/action/user_login`,
            {
              method: 'POST',
              headers: ckanLoginHeaders(currentClientIp()),
              body: JSON.stringify(reqBody),
            }
          );

          if (userRes.status === 429) {
            throw new Error('Too many login attempts. Try again later.');
          }
          const validUser: CkanResponse<
            User & { frontend_token: string }
          > = await userRes.json();

          if (!userRes.ok || (validUser.result as any)?.errors) {
            throw new Error(
              (validUser.result as any)?.error_summary?.auth ||
                'Incorrect username or password'
            );
          }

          user = {
            ...user,
            ...validUser.result,
            image:
              user?.image ??
              (validUser.result as any)?.image ??
              '',
            apikey: validUser.result.frontend_token,
          };

          const nextToken = {
            ...token,
            ...user,
            sub: validUser.result.id,
            sid: token.sid ?? randomUUID(),
          };
          await syncSessionFromCkan(nextToken, startNewSession);
          return nextToken;
        }
      }
      await syncSessionFromCkan(token, startNewSession);
      return token;
    },
    session: ({ session, token }) => {
      return {
        ...session,
        user: {
          ...session.user,
          name: token.name ? token.name : '',
          // Keep the CKAN token on the encrypted JWT only. Projecting it here
          // would expose it through GET /api/auth/session and page JavaScript.
          apikey: '',
          // teams: token.teams ? token.teams : { name: '', id: '' },
          sysadmin: token?.sysadmin ? token.sysadmin : false,
          id: token.sub,
          image:
            typeof token.image === 'string'
              ? token.image
              : JSON.stringify(token.image || {}),
        },
      };
    },
  },
  /*pages: {
  signIn: "/auth/signin",
},*/
  providers: [
    CredentialsProvider({
      // The name to display on the sign in form (e.g. "Sign in with...")
      name: 'Credentials',
      // `credentials` is used to generate a form on the sign in page.
      // You can specify which fields should be submitted, by adding keys to the `credentials` object.
      // e.g. domain, username, password, 2FA token, etc.
      // You can pass any HTML attribute to the <input> tag through the object.
      credentials: {
        username: {
          label: 'Username',
          type: 'text',
          placeholder: 'jsmith',
        },
        password: { label: 'Password', type: 'password' },
        totp: { label: 'Authentication code', type: 'text' },
      },
      async authorize(credentials, req) {
        try {
          if (!credentials) return null;
          const ip =
            currentClientIp() ||
            clientIp({
              headers: (req?.headers ?? {}) as Record<
                string,
                string | string[] | undefined
              >,
            });
          const userRes = await fetch(
            `${env.CKAN_URL}/api/3/action/user_login`,
            {
              method: 'POST',
              headers: ckanLoginHeaders(ip),
              body: JSON.stringify({
                id: credentials.username,
                password: credentials.password,
                totp: credentials.totp,
              }),
            }
          );
          if (userRes.status === 429) {
            throw new Error('Too many login attempts. Try again later.');
          }
          const user: CkanResponse<
            User & { frontend_token: string }
          > = await userRes.json();

          const loginResult = user.result as any;
          if (loginResult?.mfa_setup_required) {
            throw new Error(
              `MFA_SETUP_REQUIRED|${loginResult.mfa_secret}|${loginResult.mfa_otpauth_uri}`
            );
          }
          if (loginResult?.mfa_required) {
            throw new Error('MFA_REQUIRED');
          }
          if (!userRes.ok || loginResult?.errors) {
            throw new Error(
              loginResult?.error_summary?.auth ||
                'Incorrect username or password'
            );
          }

          if (user.result.id && user.result.frontend_token) {
            // NextAuth runs authorize only after verifying the CSRF token.
            recordLoginSuccess(normalizeAccount(credentials.username));
            return {
              ...user.result,
              image: '',
              apikey: user.result.frontend_token,
              sysadmin: user.result?.sysadmin,
            };
          } else {
            throw 'An unexpected error occurred while signing in. Please, try again.';
          }
        } catch (e) {
          console.error(e);
          throw e;
        }
      },
    }),
    AzureAdProvider({
      clientId: env.AZURE_AD_CLIENT_ID ?? '',
      clientSecret: env.AZURE_AD_CLIENT_SECRET?.toString() ?? '',
      tenantId: env.AZURE_AD_TENANT_ID ?? '',
    }),
    //OktaProvider({
    //    clientId: env.OKTA_CLIENT_ID ?? '',
    //    clientSecret: env.OKTA_CLIENT_SECRET?.toString() ?? '',
    //    issuer: env.OKTA_ISSUER ?? '',
    //}),
  ],
};

/**
 * Wrapper for `getServerSession` so that you don't need to import the `authOptions` in every file.
 * Reattaches the CKAN API token from the encrypted JWT for server-side CKAN calls.
 *
 * @see https://next-auth.js.org/configuration/nextjs
 */
export const getServerAuthSession = async (ctx: {
  req: GetServerSidePropsContext['req'];
  res: GetServerSidePropsContext['res'];
}) => {
  const session = await getServerSession(ctx.req, ctx.res, authOptions);
  if (!session?.user) {
    return session;
  }

  const token = await getToken({
    req: ctx.req,
    secret: env.NEXTAUTH_SECRET ?? process.env.NEXTAUTH_SECRET,
  });

  return {
    ...session,
    user: {
      ...session.user,
      apikey: typeof token?.apikey === 'string' ? token.apikey : '',
    },
  };
};

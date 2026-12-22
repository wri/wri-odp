import { TRPCError } from '@trpc/server';
import { env } from '@/env.mjs';
import { type User } from '@/interfaces/user.interface';
import {
    RequestResetPasswordSchema,
    ResetPasswordSchema,
} from '@/schema/auth.schema';
import { type CkanResponse } from '@/schema/ckan.schema';
import {
    createTRPCRouter,
    protectedProcedure,
    publicProcedure,
} from '@/server/api/trpc';
import { normalizeAccount } from '@/server/loginRateLimit';
import {
    recordResetRequest,
    RESET_LOCKOUT_MESSAGE,
    resetRetryAfter,
} from '@/server/resetRateLimit';
import { getTokenList } from '@/utils/apiUtils';
import { z } from 'zod';

export const authRouter = createTRPCRouter({
    requestPasswordReset: publicProcedure
        .input(RequestResetPasswordSchema)
        .mutation(async ({ input, ctx }) => {
            const ip = ctx.ip || 'unknown';
            const email = normalizeAccount(input.email);
            const retryAfter = resetRetryAfter(ip, email);
            if (retryAfter) {
                throw new TRPCError({
                    code: 'TOO_MANY_REQUESTS',
                    message: RESET_LOCKOUT_MESSAGE,
                });
            }
            recordResetRequest(ip, email);

            try {
                const headers: Record<string, string> = {
                    'Content-Type': 'application/json',
                };
                if (ctx.ip) {
                    headers['X-Forwarded-For'] = ctx.ip;
                }
                const response = await fetch(
                    `${env.CKAN_URL}/api/3/action/password_reset`,
                    {
                        method: 'POST',
                        headers,
                        body: JSON.stringify({
                            email: input.email,
                        }),
                    }
                );
                if (response.status === 429) {
                    throw new TRPCError({
                        code: 'TOO_MANY_REQUESTS',
                        message: RESET_LOCKOUT_MESSAGE,
                    });
                }
                const userUpdate: CkanResponse<string> = await response.json();
                return userUpdate;
            } catch (e) {
                if (e instanceof TRPCError) {
                    throw e;
                }
                console.error(e);
                throw new Error(
                    'Failed to request password reset. Try again in a few seconds. If the error persists, please contact the system administrator.'
                );
            }
        }),
    resetPassword: publicProcedure
        .input(ResetPasswordSchema)
        .mutation(async ({ input }) => {
            try {
                const userShow: CkanResponse<User> = await (
                    await fetch(
                        `${env.CKAN_URL}/api/action/user_show?id=${input.id}`,
                        {
                            method: 'GET',
                            headers: {
                                'Content-Type': 'application/json',
                                Authorization: `${env.SYS_ADMIN_API_KEY}`,
                            },
                        }
                    )
                ).json();

                if (userShow.error) {
                    throw userShow.error;
                }

                const userUpdate: CkanResponse<User> = await (
                    await fetch(`${env.CKAN_URL}/api/3/action/user_update`, {
                        method: 'POST',
                        headers: {
                            'Content-Type': 'application/json',
                        },
                        body: JSON.stringify({
                            ...userShow.result,
                            password: input.password,
                            reset_key: input.reset_key,
                        }),
                    })
                ).json();

                if (userUpdate.error) {
                    throw userUpdate.error;
                }

                return userUpdate;
            } catch (e) {
                console.error(e);
                throw new Error(
                    'Failed to reset password. Try again in a few seconds. If the error persists, please contact the system administrator.'
                );
            }
        }),
    getApiTokensList: protectedProcedure
        .input(z.object({}))
        .query(async ({ input, ctx }) => {
            return getTokenList(ctx?.session);
        }),
});

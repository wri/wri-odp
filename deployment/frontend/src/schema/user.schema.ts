import { z } from 'zod';
import { PasswordSchema } from '@/schema/password.schema';

export const UserFormSchema = z.object({
    id: z.string().optional(),
    name: z.string(),
    fullname: z.string().optional(),
    image_url: z.string().optional(),
    email: z.string().email('Email is invalid'),
    oldpassword: z.string().min(1).max(128).nullable().optional(),
    password: z.union([PasswordSchema, z.literal('')]).nullable().optional(),
    confirm: z.union([PasswordSchema, z.literal('')]).nullable().optional(),
    orgId: z
        .object({
            value: z.string(),
            label: z.string(),
            id: z.string(),
        })
        .optional(),
    role: z
        .object({
            value: z.string(),
            label: z.string(),
            id: z.string(),
        })
        .optional(),
});

export const UserFormInviteSchema = z.object({
    email: z.string().email('Email is invalid'),
    team: z
        .object({
            value: z.string(),
            label: z.string(),
            id: z.string(),
        })
        .optional(),
    role: z
        .object({
            value: z.string(),
            label: z.string(),
            id: z.string(),
        })
        .optional(),
});

export interface UserSchema {
    id?: string;
    name: string;
    fullname?: string;
    image_url?: string;
    email: string;
    password?: string;
    orgId?: string;
}

export type UserFormInput = z.infer<typeof UserFormSchema>;
export type UserFormInviteInput = z.infer<typeof UserFormInviteSchema>;

import { z } from 'zod';

export const PASSWORD_MIN_LENGTH = 12;
export const PASSWORD_MAX_LENGTH = 128;

const COMMON_PASSWORDS = new Set([
    '123456789012',
    'password1234',
    'password123!',
    'qwertyuiopas',
    'letmein12345',
    'welcome12345',
    'adminadmin12',
    'changeme1234',
    'iloveyou1234',
]);

export function passwordPolicyError(password: string): string | null {
    if (password.length < PASSWORD_MIN_LENGTH) {
        return 'Password must be at least 12 characters';
    }
    if (password.length > PASSWORD_MAX_LENGTH) {
        return 'Password must be 128 characters or fewer';
    }
    if (/^\d+$/.test(password)) {
        return 'Password cannot be only numbers';
    }
    if (COMMON_PASSWORDS.has(password.toLowerCase())) {
        return 'That password is too common';
    }
    return null;
}

export const PasswordSchema = z
    .string()
    .min(PASSWORD_MIN_LENGTH, 'Password must be at least 12 characters')
    .max(PASSWORD_MAX_LENGTH, 'Password must be 128 characters or fewer')
    .refine((value) => passwordPolicyError(value) === null, {
        message: 'Password does not meet the password policy',
    });
